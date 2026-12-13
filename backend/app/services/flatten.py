"""Closing the real positions: asked by the owner, typed out, and separate from the pause."""

from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.base import BrokerError
from app.config import settings
from app.models import Order, Position, uid
from app.services import broker_access
from app.services.alerts import notify_mode
from app.services.audit import audit
from app.services.market_data import quote
from app.services.risk_gate import lock_account

OPEN = ("QUEUED", "SUBMITTED", "PARTIAL")


def flatten_live(db: Session, tenant: str, actor: str) -> tuple[list[Order], list[str]]:
    """Queue one market sell per real position. The orders leave through the execution worker
    like any other LIVE order, but skip the strategy locks: this is the way out when those are
    closed. Returns the orders and the symbols that had nothing sellable at the broker."""
    if not settings().live_trading_enabled:
        raise HTTPException(409, "Live trading is disabled")
    account = lock_account(db, tenant)
    broker, _missing = broker_access.route(db, tenant, "LIVE")
    if broker is None:
        raise HTTPException(409, "Live credentials are required")
    closing = set(
        db.execute(
            select(Order.agent_id, Order.symbol).where(
                Order.tenant_id == tenant,
                Order.mode == "LIVE",
                Order.purpose == "FLATTEN",
                Order.state.in_(OPEN),
            )
        ).tuples()
    )
    orders, skipped = [], []
    for position in db.scalars(
        select(Position)
        .where(Position.tenant_id == tenant, Position.mode == "LIVE", Position.quantity > 0)
        .order_by(Position.symbol, Position.id)
    ):
        if (position.agent_id, position.symbol) in closing:
            continue
        try:
            quantity = broker.sellable(position.symbol, position.quantity)
        except BrokerError as error:
            raise HTTPException(502, "Broker request failed") from error
        if quantity <= 0:
            skipped.append(position.symbol)
            continue
        price, _moment, _age = quote(db, position.symbol)
        if price <= 0:
            entry = (position.cost / position.quantity).quantize(Decimal("0.00000001"))
            price = max(entry, Decimal("0.00000001"))
        order = Order(
            tenant_id=tenant,
            account_id=account.id,
            agent_id=position.agent_id,
            idempotency_key=f"flatten-{uid()}",
            request_hash="flatten",
            symbol=position.symbol,
            side="SELL",
            quantity=quantity,
            price=price,
            mode="LIVE",
            purpose="FLATTEN",
        )
        db.add(order)
        orders.append(order)
    db.flush()
    audit(
        db,
        tenant,
        actor,
        "risk.flatten",
        {"orders": [order.id for order in orders], "skipped": skipped},
    )
    notify_mode("LIVE", f"Owner asked to close real positions: {len(orders)} market sell(s)")
    return orders, skipped
