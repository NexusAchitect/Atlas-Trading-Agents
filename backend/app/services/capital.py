"""Real capital in steps: opened by a human approval, raised only by a confirmed proposal,
taken back automatically."""

from datetime import timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Account, Approval, Order, Position, StrategyVersion, now
from app.services import capital_steps
from app.services.alerts import notify_mode
from app.services.audit import audit
from app.services.capital_retreat import retreat
from app.services.capital_steps import (
    MAX_DRAWDOWN,
    MIN_DAYS,
    MIN_TRADES,
    StepMetrics,
    cap,
    last_step,
    step_metrics,
)
from app.services.drift import measure
from app.services.lifecycle import LIVE_STATES, live_approval, live_strategies, step_advances
from app.services.live_gate import live_open

OPEN_ORDERS = ("QUEUED", "SUBMITTED", "PARTIAL")


def slot_blockers(db: Session, tenant: str, strategy_id: str) -> list[str]:
    """Why a new live approval cannot be given now, beyond the strategy's own evidence. The
    step and its capital belong to the account, so one strategy holds them at a time and the
    real book has to be empty before another cycle starts."""
    holders = live_strategies(db, tenant)
    if strategy_id in holders:
        return ["ALREADY_LIVE"]
    if holders:
        return ["LIVE_SLOT_TAKEN"]
    held = db.scalar(
        select(func.count())
        .select_from(Position)
        .where(Position.tenant_id == tenant, Position.mode == "LIVE", Position.quantity > 0)
    )
    working = db.scalar(
        select(func.count())
        .select_from(Order)
        .where(Order.tenant_id == tenant, Order.mode == "LIVE", Order.state.in_(OPEN_ORDERS))
    )
    return ["LIVE_BOOK_NOT_FLAT"] if held or working else []


def open_first_step(db: Session, account: Account, strategy_id: str, actor: str) -> None:
    """Start the ladder at the bottom for a strategy that was just approved by a person."""
    account.live_step = 0
    account.live_step_started_at = now()
    account.live_cash = cap(0)
    audit(
        db,
        account.tenant_id,
        actor,
        "capital.step_opened",
        {"strategy_id": strategy_id, "step": 0, "cap": str(cap(0))},
    )
    notify_mode("LIVE", f"Strategy {strategy_id} approved for real capital: step 0, cap {cap(0)}")


def earned(metrics: StepMetrics) -> list[str]:
    """What is still missing for the step to be allowed to rise."""
    missing = []
    if metrics.started_at is None:
        missing.append("STEP_NOT_OPEN")
    if metrics.step >= last_step():
        missing.append("TOP_STEP")
    if metrics.closed_trades < MIN_TRADES:
        missing.append("STEP_TRADES")
    if metrics.days < MIN_DAYS:
        missing.append("STEP_DAYS")
    result = metrics.pnl + min(metrics.unrealized, Decimal(0))
    if not step_advances(result, metrics.drawdown):
        missing.append("STEP_RESULT")
    return missing


def evidence(metrics: StepMetrics) -> dict:
    return {
        "from_step": metrics.step,
        "to_step": metrics.step + 1,
        "from_cap": str(metrics.cap),
        "to_cap": str(cap(metrics.step + 1)),
        "closed_trades": metrics.closed_trades,
        "min_trades": MIN_TRADES,
        "days": metrics.days,
        "min_days": MIN_DAYS,
        "pnl": str(metrics.pnl),
        "unrealized": str(metrics.unrealized),
        "drawdown": str(metrics.drawdown),
        "max_drawdown": str(MAX_DRAWDOWN),
    }


def pending_proposal(db: Session, tenant: str) -> Approval | None:
    return db.scalar(
        select(Approval)
        .where(
            Approval.tenant_id == tenant,
            Approval.decision == "APPROVE_STEP",
            Approval.status == "PENDING",
        )
        .order_by(Approval.created_at.desc())
    )


def propose(
    db: Session, account: Account, strategy_id: str, metrics: StepMetrics
) -> Approval | None:
    """Ask the owner for the next step once the current one earned it. Nothing rises here."""
    tenant = account.tenant_id
    if earned(metrics) or live_open(db, account, strategy_id):
        return None
    if pending_proposal(db, tenant) is not None:
        return None
    target = account.live_step + 1
    refused = db.scalar(
        select(func.max(Approval.decided_at)).where(
            Approval.tenant_id == tenant,
            Approval.strategy_id == strategy_id,
            Approval.decision == "APPROVE_STEP",
            Approval.status == "DECLINED",
            Approval.step == target,
        )
    )
    if refused is not None and capital_steps.clock() - refused < timedelta(days=MIN_DAYS):
        return None
    proposal = Approval(
        tenant_id=tenant,
        strategy_id=strategy_id,
        actor_id="worker",
        decision="APPROVE_STEP",
        status="PENDING",
        step=target,
        evidence=evidence(metrics),
    )
    db.add(proposal)
    db.flush()
    audit(
        db,
        tenant,
        "worker",
        "capital.step_proposed",
        {"approval_id": proposal.id, "strategy_id": strategy_id, **evidence(metrics)},
    )
    notify_mode(
        "LIVE",
        f"Step proposal for {strategy_id}: cap {metrics.cap} to {cap(target)}. "
        "Waiting for the owner's confirmation",
    )
    return proposal


def supervise(db: Session, account: Account) -> list[str]:
    """One look at the real book of the account. Retreats when it must; otherwise proposes
    the next step when it was earned. Returns the strategies that retreated."""
    tenant = account.tenant_id
    retreated = []
    for strategy_id in live_strategies(db, tenant):
        approval = live_approval(db, tenant, strategy_id)
        version = db.get(StrategyVersion, strategy_id)
        metrics = step_metrics(db, account)
        cause = ""
        facts: dict[str, object] = {}
        if version is None or version.status not in LIVE_STATES:
            cause = "STRATEGY_STATUS"
            facts = {"status": version.status if version is not None else "missing"}
        elif metrics.drawdown > MAX_DRAWDOWN:
            cause = "DRAWDOWN"
            facts = {"drawdown": metrics.drawdown, "limit": MAX_DRAWDOWN, "step": metrics.step}
        else:
            since = approval.created_at if approval is not None else None
            report = measure(db, tenant, strategy_id, "LIVE", since)
            if report.drifted:
                cause = "DRIFT"
                facts = {
                    "realized": report.realized,
                    "low": report.low,
                    "high": report.high,
                    "closed_trades": report.closed_trades,
                }
        if cause:
            retreat(db, account, strategy_id, cause, facts)
            retreated.append(strategy_id)
        else:
            propose(db, account, strategy_id, metrics)
    return retreated


def decide_step(
    db: Session, account: Account, approval_id: str, confirm: str, actor: str
) -> Approval:
    """The owner's answer to a step proposal. Confirming checks everything again: the step
    only rises if the proposal is still the next one and the step still earns it."""
    tenant = account.tenant_id
    proposal = db.scalar(
        select(Approval)
        .where(
            Approval.id == approval_id,
            Approval.tenant_id == tenant,
            Approval.decision == "APPROVE_STEP",
        )
        .with_for_update()
    )
    if proposal is None:
        raise HTTPException(404, "Proposal not found")
    if proposal.status != "PENDING":
        raise HTTPException(409, "Proposal is not pending")
    if confirm == "REJECT_STEP":
        proposal.status = "DECLINED"
        proposal.decided_at = now()
        proposal.decided_by = actor
        audit(
            db,
            tenant,
            actor,
            "capital.step_declined",
            {"approval_id": proposal.id, "strategy_id": proposal.strategy_id},
        )
        notify_mode("LIVE", f"Step proposal for {proposal.strategy_id} declined by the owner")
        return proposal
    metrics = step_metrics(db, account)
    reasons = live_open(db, account, proposal.strategy_id)
    if proposal.step != account.live_step + 1:
        reasons.append("STEP_CHANGED")
    reasons += [item for item in earned(metrics) if item not in reasons]
    if reasons:
        raise HTTPException(409, ",".join(reasons))
    previous = account.live_step
    account.live_step = previous + 1
    account.live_cash += cap(account.live_step) - cap(previous)
    account.live_step_started_at = now()
    version = db.get(StrategyVersion, proposal.strategy_id)
    if version is not None:
        version.status = "live_scaled"
    proposal.status = "CONFIRMED"
    proposal.decided_at = now()
    proposal.decided_by = actor
    audit(
        db,
        tenant,
        actor,
        "capital.step_up",
        {
            "approval_id": proposal.id,
            "strategy_id": proposal.strategy_id,
            "from_step": previous,
            "to_step": account.live_step,
            "cap": str(cap(account.live_step)),
        },
    )
    notify_mode(
        "LIVE",
        f"Step raised for {proposal.strategy_id}: cap {cap(previous)} to {cap(account.live_step)}",
    )
    return proposal
