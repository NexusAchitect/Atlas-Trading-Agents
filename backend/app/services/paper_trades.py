from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Execution, Order


@dataclass(frozen=True)
class ClosedTrade:
    """One paper round trip, from a flat position back to flat. `id` is its last execution."""

    id: str
    agent_id: str
    symbol: str
    entry: Decimal
    pnl: Decimal
    slippage_bps: Decimal
    closed_at: datetime

    @property
    def ret(self) -> Decimal:
        return self.pnl / self.entry if self.entry else Decimal(0)


@dataclass
class _Trip:
    quantity: Decimal = Decimal(0)
    entry: Decimal = Decimal(0)
    proceeds: Decimal = Decimal(0)
    fees: Decimal = Decimal(0)
    slippage: Decimal = Decimal(0)


def closed_trades(db: Session, tenant: str, agent_ids: list[str]) -> list[ClosedTrade]:
    if not agent_ids:
        return []
    rows = db.execute(
        select(Execution, Order)
        .join(Order, Order.id == Execution.order_id)
        .where(Order.tenant_id == tenant, Order.mode == "PAPER", Order.agent_id.in_(agent_ids))
        .order_by(Execution.created_at, Execution.id)
    )
    trips: dict[tuple[str, str], _Trip] = {}
    found = []
    for execution, order in rows:
        key = (order.agent_id, order.symbol)
        trip = trips.setdefault(key, _Trip())
        quantity = execution.quantity
        fee = order.fee * quantity / order.filled_quantity if order.filled_quantity else Decimal(0)
        if order.side == "BUY":
            trip.quantity += quantity
            trip.entry += quantity * execution.price
        else:
            sold = min(quantity, trip.quantity)
            if sold <= 0:
                continue
            fee = fee * sold / quantity
            trip.quantity -= sold
            trip.proceeds += sold * execution.price
        trip.fees += fee
        trip.slippage = max(trip.slippage, order.slippage_bps)
        if order.side == "SELL" and trip.quantity == 0:
            found.append(
                ClosedTrade(
                    execution.id,
                    order.agent_id,
                    order.symbol,
                    trip.entry,
                    trip.proceeds - trip.entry - trip.fees,
                    trip.slippage,
                    execution.created_at,
                )
            )
            del trips[key]
    return found
