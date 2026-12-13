from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import Account, Order, Position, User
from app.routes.serialize import record
from app.schemas.views import DashboardView
from app.services.security import current_user
from app.services.trading import SYNTHETIC_PRICE

router = APIRouter(tags=["Dashboard"])


@router.get("/dashboard", response_model=DashboardView)
def dashboard(user: User = Depends(current_user), db: Session = Depends(get_db)):
    account = db.execute(select(Account).where(Account.tenant_id == user.tenant_id)).scalar_one()
    positions = list(db.scalars(select(Position).where(Position.tenant_id == user.tenant_id)))
    orders = list(
        db.scalars(
            select(Order)
            .where(Order.tenant_id == user.tenant_id)
            .order_by(Order.created_at.desc())
            .limit(100)
        )
    )
    exposure = sum((p.cost for p in positions), Decimal(0))
    return {
        "account": record(account, "id broker mode cash currency killed max_order max_exposure"),
        "exposure": exposure,
        "equity": account.cash + exposure,
        "live_enabled": settings().live_trading_enabled,
        "market_data": {
            "source": "SYNTHETIC_CONSTANT",
            "symbol": "SYNTH-ETF",
            "price": SYNTHETIC_PRICE,
        },
        "positions": [record(p, "id agent_id symbol quantity cost mode") for p in positions],
        "orders": [
            record(o, "id agent_id symbol side quantity price state mode correlation_id created_at")
            for o in orders
        ],
    }
