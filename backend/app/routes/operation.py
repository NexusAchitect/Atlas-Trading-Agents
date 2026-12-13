from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account, Agent, Order, StrategyVersion, User
from app.schemas.capital import LiveOperationView
from app.schemas.operation import PaperOperationView
from app.services.broker_book import book_field
from app.services.drift import MIN_CLOSED_TRADES, DriftReport, measure
from app.services.lifecycle import live_approval
from app.services.security import current_user

router = APIRouter(tags=["Operation"])


def _text(value) -> str | None:
    return None if value is None else str(value)


def _reconciliation(account: Account | None, mode: str) -> dict:
    status = book_field(account, mode, "reconcile_status") if account is not None else None
    reasons = book_field(account, mode, "reconcile_reasons") if account is not None else None
    return {
        "status": status or "pending",
        "reasons": list(reasons or []),
        "checked_at": book_field(account, mode, "reconciled_at") if account is not None else None,
    }


def _drift_row(version: StrategyVersion, agents: int, report: DriftReport) -> dict:
    return {
        "strategy_id": version.id,
        "name": version.name,
        "status": version.status,
        "agents": agents,
        "closed_trades": report.closed_trades,
        "min_trades": MIN_CLOSED_TRADES,
        "baseline": _text(report.baseline),
        "low": _text(report.low),
        "high": _text(report.high),
        "realized": _text(report.realized),
        "drifted": report.drifted,
    }


@router.get("/operation/paper", response_model=PaperOperationView)
def paper_operation(user: User = Depends(current_user), db: Session = Depends(get_db)):
    account = db.scalar(select(Account).where(Account.tenant_id == user.tenant_id))
    rows = db.execute(
        select(StrategyVersion, func.count(Agent.id))
        .join(Agent, Agent.strategy_id == StrategyVersion.id)
        .where(Agent.tenant_id == user.tenant_id, Agent.mode == "PAPER")
        .group_by(StrategyVersion.id)
        .order_by(StrategyVersion.name, StrategyVersion.id)
    )
    strategies = [
        _drift_row(version, agents, measure(db, user.tenant_id, version.id))
        for version, agents in rows
    ]
    return {"reconciliation": _reconciliation(account, "PAPER"), "strategies": strategies}


@router.get("/operation/live", response_model=LiveOperationView)
def live_operation(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Reconciliation of the real book and the drift of each strategy that traded real money,
    measured over the trades closed since its approval in force (all of them when it has
    none)."""
    tenant = user.tenant_id
    account = db.scalar(select(Account).where(Account.tenant_id == tenant))
    traded = set(
        db.scalars(
            select(Agent.strategy_id)
            .join(Order, Order.agent_id == Agent.id)
            .where(Agent.tenant_id == tenant, Order.mode == "LIVE")
            .distinct()
        )
    )
    live_agents: dict[str, int] = {
        strategy_id: count
        for strategy_id, count in db.execute(
            select(Agent.strategy_id, func.count(Agent.id))
            .where(Agent.tenant_id == tenant, Agent.mode == "LIVE")
            .group_by(Agent.strategy_id)
        )
    }
    strategies = []
    for strategy_id in sorted(traded | set(live_agents)):
        version = db.get(StrategyVersion, strategy_id)
        if version is None:
            continue
        approval = live_approval(db, tenant, strategy_id)
        since = approval.created_at if approval is not None else None
        report = measure(db, tenant, strategy_id, "LIVE", since)
        strategies.append(_drift_row(version, live_agents.get(strategy_id, 0), report))
    return {
        "reconciliation": _reconciliation(account, "LIVE"),
        "anchored": account is not None and account.live_synced_at is not None,
        "strategies": strategies,
    }
