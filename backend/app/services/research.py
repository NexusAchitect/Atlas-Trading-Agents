import hashlib
import inspect
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.domain.approval import DEFAULT_POLICY, Policy
from app.domain.backtest import walk_forward
from app.domain.strategy import on_bar
from app.models import Experiment, StrategySource, StrategyVersion, uid
from app.services.memory import add_lesson, fingerprint, relevant, violated_locks
from app.services.roles import audit_code, propose


def _stops(context: dict) -> dict:
    parsed: dict = {}
    for key in ("stop_pct", "target_pct"):
        if context.get(key) not in (None, ""):
            parsed[key] = Decimal(str(context[key]))
    if context.get("max_hold_bars") not in (None, ""):
        parsed["max_hold_bars"] = int(context["max_hold_bars"])
    if context.get("kind") == "future":
        parsed["kind"] = "future"
        if context.get("margin_rate") not in (None, ""):
            parsed["margin_rate"] = Decimal(str(context["margin_rate"]))
    return parsed


def _negative(verdict: str) -> bool:
    text = verdict.casefold()
    return any(word in text for word in ("reject", "fail", "defect"))


def _attempts(db: Session, tenant: str, digest: str) -> int:
    hypotheses = db.scalars(select(Experiment.hypothesis).where(Experiment.tenant_id == tenant))
    return 1 + sum(1 for item in hypotheses if fingerprint(item) == digest)


def _result(report: dict, attempts: int) -> dict:
    reasons = list(report["reasons"])
    if attempts >= 4 and "ATTEMPT_PENALTY" not in reasons:
        reasons.append("ATTEMPT_PENALTY")
    test = report["test"]
    return {
        "reasons": reasons,
        "passed": not reasons,
        "equity": str(test["equity"]),
        "pnls": [str(item) for item in test["pnls"]],
        "drawdown": str(test["drawdown"]),
        "attempts": attempts,
        "windows": report.get("windows", 1),
        "regime": report.get("regime", "range"),
        "monte_carlo": report.get("monte_carlo", "0"),
        "perturbation": report.get("perturbation", []),
    }


def _store(
    db: Session,
    tenant: str,
    hypothesis: str,
    digest: str,
    change_note: str,
    code: str,
    context: dict,
    result: dict,
    status: str,
) -> Experiment:
    stored_fp = (
        digest
        if not change_note.strip()
        else hashlib.sha256(f"{digest}:{change_note}".encode()).hexdigest()
    )
    experiment = Experiment(
        tenant_id=tenant,
        hypothesis=hypothesis,
        hypothesis_fp=stored_fp,
        change_note=change_note,
        code=code,
        code_hash=hashlib.sha256(code.encode()).hexdigest(),
        params=context,
        result=result,
        status=status,
    )
    db.add(experiment)
    return experiment


def _publish(db: Session, hypothesis: str, code: str) -> str:
    version_id = uid()
    db.add(
        StrategyVersion(
            id=version_id,
            name=hypothesis[:70],
            version=version_id[:8],
            code_hash=hashlib.sha256(code.encode()).hexdigest(),
            status="robust",
            simulation_only=True,
            description=hypothesis[:500],
        )
    )
    db.flush()
    db.add(StrategySource(strategy_id=version_id, source=code))
    return version_id


def cycle(
    db: Session,
    tenant: str,
    hypothesis: str,
    code: str,
    bars: list[dict],
    context: dict | None = None,
    change_note: str = "",
    policy: Policy = DEFAULT_POLICY,
    transport=None,
) -> Experiment:
    context = context or {}
    digest = fingerprint(hypothesis)
    stored = db.scalar(
        select(Experiment).where(Experiment.tenant_id == tenant, Experiment.hypothesis_fp == digest)
    )
    if stored is not None and stored.status != "queued" and not change_note.strip():
        return stored
    if stored is not None and stored.status == "queued":
        db.delete(stored)
        db.flush()
    lessons = relevant(db, tenant, context, hypothesis)
    locks = violated_locks(code, lessons)
    prior = next((item for item in lessons if item.evidence_id == digest), None)
    if prior and not change_note.strip():
        locks.append("REPEATED_HYPOTHESIS")
    if locks:
        add_lesson(
            db,
            tenant,
            "guidance",
            context,
            "Hipótese recusada antes do backtest",
            ", ".join(locks),
            digest,
            "backtest",
            digest,
        )
        return _store(
            db,
            tenant,
            hypothesis,
            digest,
            change_note,
            code,
            context,
            {"reasons": locks},
            "rejected",
        )
    if transport is not None or settings().llm_api_key:
        propose(db, tenant, context, transport)
        verdict = audit_code(db, tenant, code, transport)
        if _negative(verdict):
            return _store(
                db,
                tenant,
                hypothesis,
                digest,
                change_note,
                code,
                context,
                {"reasons": ["AUDIT"], "auditor": verdict},
                "rejected",
            )
    builtin = code.strip() == inspect.getsource(on_bar).strip()
    report = walk_forward(
        bars,
        policy,
        on_bar if builtin else None,
        source=None if builtin else code,
        **_stops(context),
    )
    attempts = _attempts(db, tenant, digest)
    result = _result(report, attempts)
    status = "robust" if result["passed"] else "rejected"
    experiment = _store(db, tenant, hypothesis, digest, change_note, code, context, result, status)
    db.flush()
    if result["passed"]:
        published = dict(result)
        published["strategy_id"] = _publish(db, hypothesis, code)
        experiment.result = published
    else:
        add_lesson(
            db,
            tenant,
            "guidance",
            context,
            "Backtest reprovado",
            ", ".join(result["reasons"]),
            digest,
            "backtest",
            experiment.id,
        )
    return experiment
