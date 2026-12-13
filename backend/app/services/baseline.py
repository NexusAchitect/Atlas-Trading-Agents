from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Experiment


def backtest_returns(db: Session, strategy_id: str) -> list[Decimal]:
    """Return per closed trade (fraction of entry notional) of the experiment that published
    this strategy. Empty when no experiment published it or it predates that record."""
    experiment = db.scalar(
        select(Experiment)
        .where(Experiment.strategy_id == strategy_id)
        .order_by(Experiment.created_at.desc())
    )
    raw = (experiment.result or {}).get("returns") if experiment is not None else None
    if not isinstance(raw, list):
        return []
    return [Decimal(str(item)) for item in raw]
