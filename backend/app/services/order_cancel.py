from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.base import BrokerError
from app.models import Order
from app.services.audit import audit
from app.services.dispatch import resolve_broker
from app.services.order_sync import FINAL, withdraw
from app.services.paper_book import WORKING
from app.services.risk_gate import lock_account, owned_agent


def cancel_order(db: Session, tenant: str, order_id: str, actor: str) -> Order:
    """Cancel an open order. Only a PAPER order that may be at the broker contacts it; a LIVE
    order is never sent in this version, so it is only ever cancelled while still queued."""
    account = lock_account(db, tenant)
    order = db.scalar(
        select(Order).where(Order.id == order_id, Order.tenant_id == tenant).with_for_update()
    )
    if order is None:
        raise HTTPException(404, "Order not found")
    if order.state in FINAL:
        raise HTTPException(409, "Order is not open")
    at_broker = order.mode == "PAPER" and (order.state in WORKING or order.submitted_at is not None)
    if at_broker:
        broker = resolve_broker(db, tenant, "PAPER")
        agent = owned_agent(db, tenant, order.agent_id)
        try:
            closed = broker is not None and withdraw(db, account, agent, order, broker, "CANCELLED")
        except BrokerError as error:
            raise HTTPException(502, "Broker request failed") from error
        if not closed:
            raise HTTPException(502, "Broker request failed")
    elif order.state == "QUEUED" or order.mode == "SIMULATION":
        order.state = "CANCELLED"
    else:
        raise HTTPException(409, "Order is not open")
    audit(
        db,
        tenant,
        actor,
        "order.cancel",
        {
            "order_id": order.id,
            "state": order.state,
            "filled_quantity": str(order.filled_quantity),
        },
    )
    return order
