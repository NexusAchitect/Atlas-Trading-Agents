from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.domain.portfolio import allocation_ok
from app.models import Candle, Instrument, Position, User
from app.routes.serialize import record
from app.schemas import AllocationInput
from app.schemas.views import PortfolioView, PositionRow
from app.services.security import current_user

router = APIRouter(tags=["Portfolio"])


@router.post("/portfolio/check", response_model=PortfolioView)
def check_portfolio(
    body: AllocationInput, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    series: dict[str, list] = {}
    for symbol in body.weights:
        rows = db.scalars(
            select(Candle.close)
            .join(Instrument, Instrument.id == Candle.instrument_id)
            .where(Instrument.symbol == symbol, Candle.complete.is_(True))
            .order_by(Candle.open_time)
        )
        series[symbol] = list(rows)
    reasons = allocation_ok(body.weights, series, body.max_correlation)
    return {"accepted": not reasons, "reasons": reasons}


@router.get(
    "/positions/realized", response_model=list[PositionRow], response_model_exclude_unset=True
)
def realized(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Position).where(Position.tenant_id == user.tenant_id))
    return [record(row, "id symbol quantity cost realized mode") for row in rows]
