"""Checks an order of an external book (PAPER or LIVE) has to pass against that same book."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account, Instrument, Order, Position
from app.services.broker_book import WORKING, book_field, pair


def held_quantity(db: Session, order: Order) -> Decimal:
    """What the agent holds of the symbol in the order's own book."""
    return db.scalar(
        select(Position.quantity).where(
            Position.tenant_id == order.tenant_id,
            Position.agent_id == order.agent_id,
            Position.symbol == order.symbol,
            Position.mode == order.mode,
        )
    ) or Decimal(0)


def book_guards(db: Session, account: Account, order: Order) -> list[str]:
    """Spot only, the currency the book was anchored in, and never selling more than the
    agent holds in this book once its sells already at the broker are set aside."""
    reasons = []
    instrument = db.scalar(select(Instrument).where(Instrument.symbol == order.symbol))
    if instrument is not None and instrument.kind == "future":
        reasons.append(f"{order.mode}_SPOT_ONLY")
    if pair(db, order.symbol)[1] != book_field(account, order.mode, "currency"):
        reasons.append("QUOTE_CURRENCY")
    if order.side == "SELL":
        selling = db.execute(
            select(Order.quantity, Order.filled_quantity).where(
                Order.tenant_id == order.tenant_id,
                Order.agent_id == order.agent_id,
                Order.symbol == order.symbol,
                Order.mode == order.mode,
                Order.side == "SELL",
                Order.state.in_(WORKING),
                Order.id != order.id,
            )
        )
        reserved = sum((quantity - filled for quantity, filled in selling), Decimal(0))
        if held_quantity(db, order) - reserved < order.quantity:
            reasons.append("NO_POSITION")
    return reasons
