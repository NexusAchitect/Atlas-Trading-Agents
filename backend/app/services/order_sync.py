from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.base import UNKNOWN_FEE, BrokerAdapter, BrokerOrder
from app.config import settings
from app.models import Account, Agent, Execution, Order, now
from app.services.alerts import notify
from app.services.audit import audit
from app.services.ledger import apply_fill
from app.services.paper_book import WORKING
from app.services.review import slippage_bps
from app.services.risk_gate import lock_account, owned_agent

FINAL = {"FILLED", "CANCELLED", "EXPIRED", "REJECTED"}


def _booked_cost(db: Session, order: Order) -> Decimal:
    rows = db.execute(
        select(Execution.quantity, Execution.price).where(Execution.order_id == order.id)
    )
    return sum((quantity * price for quantity, price in rows), Decimal(0))


def _close(db: Session, order: Order, state: str, reason: str = "") -> None:
    order.state = state
    payload = {"order_id": order.id, "filled_quantity": str(order.filled_quantity)}
    if reason:
        payload["reason"] = reason
    audit(db, order.tenant_id, "worker", f"order.{state.lower()}", payload)


def book(db: Session, account: Account, agent: Agent, order: Order, remote: BrokerOrder) -> Decimal:
    """Apply only what the broker filled beyond what the ledger already holds."""
    delta = remote.filled - order.filled_quantity
    if delta <= 0:
        return Decimal(0)
    paid = remote.cost - _booked_cost(db, order)
    price = paid / delta if paid > 0 else remote.price
    fee = max(remote.fee - order.fee, Decimal(0))
    payload: dict = {
        "order_id": order.id,
        "quantity": str(delta),
        "price": str(price),
        "fee": str(fee),
    }
    if not apply_fill(db, account, order, agent, delta, price, fee):
        audit(db, order.tenant_id, "worker", "order.fill_unbooked", payload)
        notify(f"Order {order.id} filled at the broker but could not be booked")
        return Decimal(0)
    order.slippage_bps = slippage_bps(order.price, remote.price)
    if UNKNOWN_FEE not in remote.unpriced:
        order.broker_fees = {asset: str(amount) for asset, amount in remote.fees.items()}
    if remote.unpriced:
        payload["unpriced_fees"] = list(remote.unpriced)
    kind = "order.filled" if order.state == "FILLED" else "order.partial"
    audit(db, order.tenant_id, "worker", kind, payload)
    return delta


def settle(
    db: Session,
    account: Account,
    agent: Agent,
    order: Order,
    remote: BrokerOrder,
    cancelled_as: str = "CANCELLED",
) -> None:
    """Bring the order to what the broker reports: new fills first, then the final state."""
    book(db, account, agent, order, remote)
    if remote.state == "FILLED":
        order.state = "FILLED"
    elif remote.state == "CANCELLED":
        _close(db, order, cancelled_as)
    elif remote.state in ("EXPIRED", "REJECTED"):
        _close(db, order, remote.state)


def overdue(order: Order, moment: datetime) -> bool:
    if order.submitted_at is None:
        return False
    return (moment - order.submitted_at).total_seconds() > settings().order_ttl_seconds


def withdraw(
    db: Session,
    account: Account,
    agent: Agent,
    order: Order,
    broker: BrokerAdapter,
    cancelled_as: str,
) -> bool:
    """Cancel at the broker and close locally only once the broker confirms it."""
    broker.cancel(order.client_order_id, order.symbol)
    remote = broker.fetch_order(order.client_order_id, order.symbol, order.filled_quantity)
    if remote is None:
        _close(db, order, cancelled_as, "NOT_AT_BROKER")
        return True
    settle(db, account, agent, order, remote, cancelled_as)
    return order.state in FINAL


def sync_order(
    db: Session,
    order_id: str,
    tenant: str,
    broker: BrokerAdapter,
    moment: datetime | None = None,
) -> bool:
    """Follow one working paper order. True when its fills or state changed."""
    account = lock_account(db, tenant)
    order = db.scalar(
        select(Order)
        .where(
            Order.id == order_id,
            Order.tenant_id == tenant,
            Order.mode == "PAPER",
            Order.state.in_(WORKING),
        )
        .with_for_update()
    )
    if order is None:
        return False
    agent = owned_agent(db, tenant, order.agent_id)
    moment = moment or now()
    before = (order.state, order.filled_quantity)
    late = overdue(order, moment)
    remote = broker.fetch_order(order.client_order_id, order.symbol, order.filled_quantity)
    if remote is None:
        if late:
            _close(db, order, "EXPIRED", "NOT_AT_BROKER")
        return before != (order.state, order.filled_quantity)
    settle(db, account, agent, order, remote)
    if order.state not in FINAL and late:
        withdraw(db, account, agent, order, broker, "EXPIRED")
    elif order.state not in FINAL and agent.state != "MONITORING":
        withdraw(db, account, agent, order, broker, "CANCELLED")
    return before != (order.state, order.filled_quantity)


def sync_working(
    db: Session, tenant: str, broker: BrokerAdapter, moment: datetime | None = None
) -> int:
    ids = list(
        db.scalars(
            select(Order.id)
            .where(Order.tenant_id == tenant, Order.mode == "PAPER", Order.state.in_(WORKING))
            .order_by(Order.created_at)
        )
    )
    return sum(int(sync_order(db, order_id, tenant, broker, moment)) for order_id in ids)
