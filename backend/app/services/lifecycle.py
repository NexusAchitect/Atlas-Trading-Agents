from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Agent, Approval, Execution, Order, StrategyVersion, now


def paper_facts(db: Session, tenant: str, strategy_id: str) -> dict:
    _agent_ids, filled, window_met = _paper_scope(db, tenant, strategy_id)
    return {"filled_trades": filled, "window_met": window_met}


def _paper_scope(db: Session, tenant: str, strategy_id: str) -> tuple[list[str], int, bool]:
    agent_ids = list(
        db.scalars(
            select(Agent.id).where(Agent.strategy_id == strategy_id, Agent.tenant_id == tenant)
        )
    )
    count = (
        int(
            db.scalar(
                select(func.count())
                .select_from(Order)
                .where(
                    Order.tenant_id == tenant,
                    Order.mode == "PAPER",
                    Order.state == "FILLED",
                    Order.agent_id.in_(agent_ids),
                )
            )
            or 0
        )
        if agent_ids
        else 0
    )
    first = db.scalar(
        select(func.min(Execution.created_at))
        .join(Order, Order.id == Execution.order_id)
        .where(
            Order.tenant_id == tenant,
            Order.mode == "PAPER",
            Order.agent_id.in_(agent_ids) if agent_ids else Order.tenant_id == tenant,
        )
    )
    window_met = first is not None and first <= now() - timedelta(days=30)
    return agent_ids, count, window_met


def live_blockers(db: Session, tenant: str, strategy_id: str) -> list[str]:
    reasons = []
    if not settings().live_trading_enabled:
        reasons.append("LIVE_DISABLED")
    version = db.get(StrategyVersion, strategy_id)
    if version is None or version.status not in {"robust", "paper", "candidate", "live_min"}:
        reasons.append("STRATEGY_NOT_READY")
    agent_ids, count, window_met = _paper_scope(db, tenant, strategy_id)
    if count < 30:
        reasons.append("PAPER_TRADES")
    slipped = (
        db.scalar(
            select(func.max(Order.slippage_bps)).where(
                Order.tenant_id == tenant,
                Order.mode == "PAPER",
                Order.state == "FILLED",
                Order.agent_id.in_(agent_ids),
            )
        )
        if agent_ids
        else None
    )
    if slipped is not None and slipped > Decimal(25):
        reasons.append("SLIPPAGE")
    if not window_met:
        reasons.append("PAPER_WINDOW")
    approved = db.scalar(
        select(Approval).where(
            Approval.tenant_id == tenant,
            Approval.strategy_id == strategy_id,
            Approval.decision == "APPROVE_LIVE",
        )
    )
    if approved is None:
        reasons.append("HUMAN_APPROVAL")
    return reasons


def drift_band(backtest_pnl: Decimal) -> tuple[Decimal, Decimal]:
    width = max(abs(backtest_pnl) * Decimal("0.5"), Decimal("1"))
    return backtest_pnl - width, backtest_pnl + width


def drifted(live_pnl: Decimal, low: Decimal, high: Decimal) -> bool:
    return live_pnl < low or live_pnl > high


def step_advances(pnl: Decimal, drawdown: Decimal) -> bool:
    return pnl > 0 and drawdown <= Decimal("0.10")


def promote_candidate(db: Session, tenant: str, strategy_id: str) -> str | None:
    version = db.get(StrategyVersion, strategy_id)
    if version is None or version.status not in {"robust", "paper"}:
        return None
    blockers = [
        item
        for item in live_blockers(db, tenant, strategy_id)
        if item not in {"HUMAN_APPROVAL", "LIVE_DISABLED"}
    ]
    if version.status == "robust" and "PAPER_TRADES" not in blockers:
        version.status = "paper"
    if not blockers:
        version.status = "candidate"
    return version.status
