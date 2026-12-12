import hashlib
import inspect
from decimal import Decimal

from sqlalchemy.orm import Session

from app.domain import strategy
from app.models import StrategySource, StrategyVersion
from app.services.dispatch import dispatch_paper, process_order, resolve_broker, submit_external
from app.services.ledger import apply_fill
from app.services.risk_gate import EXECUTABLE, lock_account, owned_agent, risk_check

SYNTHETIC_PRICE = Decimal("100.00000000")


def strategy_source() -> str:
    return inspect.getsource(strategy.on_bar)


def seed(db: Session) -> None:
    source = strategy_source()
    digest = hashlib.sha256(source.encode()).hexdigest()
    if db.get(StrategyVersion, strategy.STRATEGY_ID) is None:
        db.add(
            StrategyVersion(
                id=strategy.STRATEGY_ID,
                name="Synthetic trend research fixture",
                version="1.0.0",
                code_hash=digest,
                status="SIMULATION_ONLY",
                simulation_only=True,
                description="Synthetic demo only. No backtest, audit or live approval claimed.",
            )
        )
        db.commit()
    if db.get(StrategySource, strategy.STRATEGY_ID) is None:
        db.add(StrategySource(strategy_id=strategy.STRATEGY_ID, source=source))
        db.commit()


__all__ = [
    "EXECUTABLE",
    "SYNTHETIC_PRICE",
    "apply_fill",
    "dispatch_paper",
    "lock_account",
    "owned_agent",
    "process_order",
    "resolve_broker",
    "risk_check",
    "seed",
    "strategy_source",
    "submit_external",
]
