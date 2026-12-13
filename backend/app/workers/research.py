import hashlib
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.domain.approval import DEFAULT_POLICY
from app.domain.backtest import required_bars
from app.models import Experiment, Organization, now, uid
from app.services.bars import MIN_BARS, covered_markets, load_bars
from app.services.generator import ProposalError, propose
from app.services.llm import LlmError, SpendCap, affordable
from app.services.memory import fingerprint, is_repeat
from app.services.research import cycle
from app.services.sandbox import available

log = logging.getLogger("atlas.research")
NO_PROPOSAL = "Gerador não devolveu uma proposta utilizável"
_isolation_warned = False


def _isolated() -> bool:
    global _isolation_warned
    usable = available()
    if not usable and not _isolation_warned:
        log.warning("Research paused: strategy sandbox isolation is unavailable")
    _isolation_warned = not usable
    return usable


def _due(db: Session) -> list[str]:
    rows = db.execute(
        select(Experiment.tenant_id, func.max(Experiment.created_at))
        .where(Experiment.origin == "generator")
        .group_by(Experiment.tenant_id)
    )
    latest = {tenant: stamp for tenant, stamp in rows}
    edge = now() - timedelta(minutes=settings().research_interval_minutes)
    tenants = db.scalars(select(Organization.id).order_by(Organization.id))
    return [tenant for tenant in tenants if tenant not in latest or latest[tenant] <= edge]


def _market(db: Session, tenant: str, markets: list[tuple[str, str]]) -> tuple[str, str]:
    """Rotate: the symbol this tenant's generator has gone longest without."""
    rows = db.execute(
        select(Experiment.params, Experiment.created_at)
        .where(Experiment.tenant_id == tenant, Experiment.origin == "generator")
        .order_by(Experiment.created_at.desc())
        .limit(200)
    )
    seen: dict[str, datetime] = {}
    for params, created in rows:
        seen.setdefault(str((params or {}).get("symbol", "")), created)
    never = datetime.min.replace(tzinfo=UTC)
    return min(markets, key=lambda market: (seen.get(market[0], never), market[0]))


def _record(
    db: Session,
    tenant: str,
    hypothesis: str,
    digest: str,
    code: str,
    params: dict,
    status: str,
    reasons: list[str],
) -> Experiment:
    experiment = Experiment(
        tenant_id=tenant,
        hypothesis=hypothesis,
        hypothesis_fp=digest,
        code=code,
        code_hash=hashlib.sha256(code.encode()).hexdigest(),
        params=params,
        result={"reasons": reasons} if reasons else {},
        status=status,
        origin="generator",
    )
    db.add(experiment)
    db.flush()
    return experiment


def _unique(seed: str) -> str:
    return hashlib.sha256(f"{seed}:{uid()}".encode()).hexdigest()


def _propose(db: Session, tenant: str, context: dict, transport) -> Experiment | None:
    try:
        proposal = propose(db, tenant, context, transport)
    except SpendCap:
        log.info("Research paused: daily LLM spend cap reached")
        return None
    except (ProposalError, LlmError) as error:
        reason = "GENERATOR_INVALID" if isinstance(error, ProposalError) else "GENERATOR_ERROR"
        log.warning("Research proposal discarded: %s", reason)
        return _record(db, tenant, NO_PROPOSAL, _unique(reason), "", context, "rejected", [reason])
    params = {**context, **proposal.exits()}
    digest = fingerprint(proposal.hypothesis)
    known = db.scalar(
        select(Experiment.id).where(
            Experiment.tenant_id == tenant, Experiment.hypothesis_fp == digest
        )
    )
    if known is not None or is_repeat(db, tenant, proposal.hypothesis, ""):
        return _record(
            db,
            tenant,
            proposal.hypothesis,
            _unique(digest),
            proposal.code,
            params,
            "rejected",
            ["REPEATED_HYPOTHESIS"],
        )
    return _record(db, tenant, proposal.hypothesis, digest, proposal.code, params, "queued", [])


def produce(db: Session, transport=None) -> Experiment | None:
    """At most one proposal per call, for the first due tenant that can still pay for it."""
    if transport is None and not settings().llm_api_key:
        return None
    tenants = [tenant for tenant in _due(db) if affordable(db, tenant)]
    if not tenants:
        return None
    markets = covered_markets(db, required_bars(DEFAULT_POLICY))
    if not markets or not _isolated():
        return None
    symbol, timeframe = _market(db, tenants[0], markets)
    return _propose(db, tenants[0], {"symbol": symbol, "timeframe": timeframe}, transport)


def _reject(row: Experiment, reason: str) -> None:
    row.status = "rejected"
    row.result = {"reasons": [reason]}


def run_queued(db: Session, transport=None, limit: int = 1) -> int:
    rows = list(
        db.scalars(
            select(Experiment).where(Experiment.status == "queued").order_by(Experiment.created_at)
        )
    )
    audited = transport is not None or bool(settings().llm_api_key)
    done = 0
    for row in rows:
        if done >= limit:
            break
        if audited and not affordable(db, row.tenant_id):
            continue
        params = row.params or {}
        bars = load_bars(db, str(params.get("symbol", "")), params.get("timeframe"))
        if len(bars) < MIN_BARS:
            _reject(row, "NOT_ENOUGH_BARS")
            done += 1
            continue
        try:
            with db.begin_nested():
                cycle(
                    db,
                    row.tenant_id,
                    row.hypothesis,
                    row.code,
                    bars,
                    params,
                    row.change_note,
                    DEFAULT_POLICY,
                    transport,
                    row.origin,
                )
        except SpendCap:
            continue
        except LlmError:
            _reject(row, "AUDIT_UNAVAILABLE")
        except Exception:
            log.exception("Queued experiment %s failed", row.id)
            _reject(row, "WORKER_ERROR")
        done += 1
    return done
