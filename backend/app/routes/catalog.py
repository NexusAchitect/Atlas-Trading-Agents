from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import StrategyVersion, User
from app.routes.serialize import record
from app.schemas.views import BrokerRow, CatalogItem
from app.services.security import current_user

router = APIRouter(tags=["Catalog"])


@router.get("/catalog", response_model=list[CatalogItem])
def catalog(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [
        record(s, "id name version code_hash status simulation_only description")
        for s in db.scalars(select(StrategyVersion))
    ]


@router.get("/brokers", response_model=list[BrokerRow])
def brokers(user: User = Depends(current_user)):
    return [
        {
            "id": "atlas-simulator",
            "status": "SIMULATED",
            "modes": ["SIMULATION"],
            "capabilities": ["accounts", "balances", "positions", "orders", "atomic_fill"],
        },
        *[
            {"id": name, "status": "EXTERNAL_DEPENDENCY", "modes": [], "capabilities": []}
            for name in [
                "Brazilian partner (not supplied)",
                "Interactive Brokers",
                "Alpaca",
                "cTrader",
                "MetaTrader 5",
            ]
        ],
    ]
