from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account, Agent, StrategyVersion, User
from app.schemas.operation import PaperOperationView
from app.services.drift import MIN_CLOSED_TRADES, measure
from app.services.security import current_user

router = APIRouter(tags=["Operation"])


def _text(value) -> str | None:
    return None if value is None else str(value)


@router.get("/operation/paper", response_model=PaperOperationView)
def paper_operation(user: User = Depends(current_user), db: Session = Depends(get_db)):
    account = db.scalar(select(Account).where(Account.tenant_id == user.tenant_id))
    status = account.paper_reconcile_status if account is not None else None
    reconciliation = {
        "status": status or "pending",
        "reasons": list(account.paper_reconcile_reasons or []) if account is not None else [],
        "checked_at": account.paper_reconciled_at if account is not None else None,
    }
    rows = db.execute(
        select(StrategyVersion, func.count(Agent.id))
        .join(Agent, Agent.strategy_id == StrategyVersion.id)
        .where(Agent.tenant_id == user.tenant_id, Agent.mode == "PAPER")
        .group_by(StrategyVersion.id)
        .order_by(StrategyVersion.name, StrategyVersion.id)
    )
    strategies = []
    for version, agents in rows:
        report = measure(db, user.tenant_id, version.id)
        strategies.append(
            {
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
        )
    return {"reconciliation": reconciliation, "strategies": strategies}
