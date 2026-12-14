import hashlib
import inspect
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.domain.approval import DEFAULT_POLICY, Policy
from app.domain.backtest import final_run, walk_forward
from app.domain.strategy import on_bar
from app.models import Experiment, StrategySource, StrategyVersion, uid
from app.services.auditor import audit
from app.services.memory import (
    REPEAT_RULE,
    add_lesson,
    fingerprint,
    is_repeat,
    relevant,
    violated_locks,
)
from app.services.sandbox import available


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
        "returns": [
            str(Decimal(str(item)).quantize(Decimal("0.00000001")))
            for item in test.get("returns", [])
        ],
        "drawdown": str(test["drawdown"]),
        "attempts": attempts,
        "windows": report.get("windows", 1),
        "regime": report.get("regime", "range"),
        "monte_carlo": report.get("monte_carlo", "0"),
        "perturbation": report.get("perturbation", []),
    }


def _screen(bars: list[dict], code: str, stops: dict, policy: Policy) -> dict | None:
    """Count the last window's trades before the auditor is paid. It is the replay walk_forward
    judges, so a count below the minimum is the MIN_TRADES the full run would return. A crash
    is left to walk_forward, which reports it after the audit as before."""
    try:
        test = final_run(bars, code, **stops)
    except (RuntimeError, ValueError):
        return None
    if len(test["pnls"]) >= policy.min_trades:
        return None
    return {
        "reasons": ["MIN_TRADES"],
        "screen": "final_window",
        "equity": str(test["equity"]),
        "pnls": [str(item) for item in test["pnls"]],
        "drawdown": str(test["drawdown"]),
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
    origin: str,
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
        origin=origin,
    )
    db.add(experiment)
    return experiment


def _publish(db: Session, experiment: Experiment, hypothesis: str, code: str) -> str:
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
    experiment.strategy_id = version_id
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
    origin: str = "human",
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

    def rejected(result: dict) -> Experiment:
        return _store(
            db, tenant, hypothesis, digest, change_note, code, context, result, "rejected", origin
        )

    def lesson(summary_text: str, cause: str) -> None:
        add_lesson(
            db,
            tenant,
            "guidance",
            context,
            summary_text,
            cause,
            REPEAT_RULE,
            "backtest",
            digest,
            hypothesis_hash=digest,
        )

    def failed(experiment: Experiment) -> Experiment:
        add_lesson(
            db,
            tenant,
            "guidance",
            context,
            "Backtest reprovado",
            ", ".join(experiment.result["reasons"]),
            REPEAT_RULE,
            "backtest",
            experiment.id,
            hypothesis_hash=digest,
        )
        return experiment

    lessons = relevant(db, tenant, context, hypothesis)
    locks = violated_locks(code, lessons)
    if is_repeat(db, tenant, hypothesis, change_note):
        locks.append("REPEATED_HYPOTHESIS")
    if locks:
        lesson("Hipótese recusada antes do backtest", ", ".join(locks))
        return rejected({"reasons": locks})
    builtin = code.strip() == inspect.getsource(on_bar).strip()
    if not builtin and not available():
        return rejected({"reasons": ["ISOLATION_UNAVAILABLE"]})
    stops = _stops(context)
    screened = None if builtin else _screen(bars, code, stops, policy)
    if screened is not None:
        experiment = rejected(screened)
        db.flush()
        return failed(experiment)
    audited: dict = {}
    if transport is not None or settings().llm_api_key:
        verdict = audit(db, tenant, code, transport)
        if verdict is None:
            return rejected({"reasons": ["AUDIT_INVALID"]})
        audited = {"auditor": verdict.model_dump()}
        if verdict.verdict == "reject":
            lesson("Auditoria reprovou o código", "; ".join(verdict.defects)[:500] or "AUDIT")
            return rejected({"reasons": ["AUDIT"], **audited})
    try:
        report = walk_forward(
            bars,
            policy,
            on_bar if builtin else None,
            source=None if builtin else code,
            **stops,
        )
    except (RuntimeError, ValueError) as error:
        if builtin:
            raise
        detail = str(error)[:300]
        if detail == "isolation unavailable":
            return rejected({"reasons": ["ISOLATION_UNAVAILABLE"], **audited})
        lesson("Código falhou no sandbox", detail)
        return rejected({"reasons": ["SANDBOX_ERROR"], "detail": detail, **audited})
    attempts = _attempts(db, tenant, digest)
    result = {**_result(report, attempts), **audited}
    status = "robust" if result["passed"] else "rejected"
    experiment = _store(
        db, tenant, hypothesis, digest, change_note, code, context, result, status, origin
    )
    db.flush()
    if result["passed"]:
        published = dict(result)
        published["strategy_id"] = _publish(db, experiment, hypothesis, code)
        experiment.result = published
        return experiment
    return failed(experiment)
