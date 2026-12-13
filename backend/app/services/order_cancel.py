from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.base import BrokerError
from app.models import Order
from app.services import broker_access
from app.services.audit import audit
from app.services.broker_book import EXTERNAL, WORKING
from app.services.order_sync import FINAL, withdraw
from app.services.risk_gate import lock_account, owned_agent

NO_CREDENTIAL = "Broker credentials are missing"
BROKER_FAILED = "Broker request failed"


def cancel_order(db: Session, tenant: str, order_id: str, actor: str) -> Order:
    """Cancel an open order. A PAPER or LIVE order that is, or may be, at the broker is only
    closed here once the broker confirms it; one that never left is closed locally."""
    account = lock_account(db, tenant)
    order = db.scalar(
        select(Order).where(Order.id == order_id, Order.tenant_id == tenant).with_for_update()
    )
    if order is None:
        raise HTTPException(404, "Order not found")
    if order.state in FINAL:
        raise HTTPException(409, "Order is not open")
    at_broker = order.mode in EXTERNAL and (
        order.state in WORKING or order.submitted_at is not None
    )
    if at_broker:
        broker, _missing = broker_access.route(db, tenant, order.mode)
        if broker is None:
            raise HTTPException(409, NO_CREDENTIAL)
        agent = owned_agent(db, tenant, order.agent_id)
        try:
            closed = withdraw(db, account, agent, order, broker, "CANCELLED")
        except BrokerError as error:
            raise HTTPException(502, BROKER_FAILED) from error
        if not closed:
            raise HTTPException(502, BROKER_FAILED)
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
