from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.base import UNKNOWN_FEE, BrokerAdapter, BrokerOrder
from app.config import settings
from app.models import Account, Agent, Execution, Instrument, Order, now
from app.services.alerts import notify_mode
from app.services.audit import audit
from app.services.broker_book import WORKING
from app.services.ledger import apply_fill
from app.services.live_gate import live_open
from app.services.review import slippage_bps
from app.services.risk_gate import lock_account, owned_agent

FINAL = {"FILLED", "CANCELLED", "EXPIRED", "REJECTED"}
DEFAULT_TAKER_FEE = Decimal("0.001")


def _booked_cost(db: Session, order: Order) -> Decimal:
    rows = db.execute(
        select(Execution.quantity, Execution.price).where(Execution.order_id == order.id)
    )
    return sum((quantity * price for quantity, price in rows), Decimal(0))


def close(db: Session, order: Order, state: str, reason: str = "") -> None:
    """Close an order locally and say so; anything LIVE also goes to the alert channel."""
    order.state = state
    payload = {"order_id": order.id, "filled_quantity": str(order.filled_quantity)}
    if reason:
        payload["reason"] = reason
        order.reasons = [reason]
    audit(db, order.tenant_id, "worker", f"order.{state.lower()}", payload)
    if order.mode == "LIVE":
        suffix = f": {reason}" if reason else ""
        notify_mode("LIVE", f"Order {order.id} {order.side} {order.symbol} {state}{suffix}")


def fee_floor(db: Session, order: Order, remote: BrokerOrder) -> Decimal:
    """Fee to book when part of it was charged in an asset with no price here (BNB, or not
    known at all): never less than the instrument's taker fee over what was traded, so the
    result that decides a step is not flattered by a fee the ledger cannot see."""
    rate = db.scalar(select(Instrument.taker_fee).where(Instrument.symbol == order.symbol))
    return max(remote.fee, remote.cost * (rate if rate is not None else DEFAULT_TAKER_FEE))


def book(db: Session, account: Account, agent: Agent, order: Order, remote: BrokerOrder) -> Decimal:
    """Apply only what the broker filled beyond what the ledger already holds."""
    delta = remote.filled - order.filled_quantity
    if delta <= 0:
        return Decimal(0)
    paid = remote.cost - _booked_cost(db, order)
    price = paid / delta if paid > 0 else remote.price
    # The testnet often charges nothing. A paper fill then books the instrument taker on the
    # traded value, once. A reported fee above zero is kept as reported. Live always books
    # what the broker charged. `broker_fees` stays the broker's own report either way.
    synthetic = order.mode == "PAPER" and remote.fee == 0 and not remote.unpriced
    charged = fee_floor(db, order, remote) if remote.unpriced or synthetic else remote.fee
    fee = max(charged - order.fee, Decimal(0))
    payload: dict = {
        "order_id": order.id,
        "quantity": str(delta),
        "price": str(price),
        "fee": str(fee),
    }
    if synthetic:
        payload["simulated_fee"] = str(fee)
    if not apply_fill(db, account, order, agent, delta, price, fee):
        audit(db, order.tenant_id, "worker", "order.fill_unbooked", payload)
        notify_mode(order.mode, f"Order {order.id} filled at the broker but could not be booked")
        return Decimal(0)
    order.slippage_bps = slippage_bps(order.price, remote.price, order.side)
    if UNKNOWN_FEE not in remote.unpriced:
        order.broker_fees = {asset: str(amount) for asset, amount in remote.fees.items()}
    if remote.unpriced:
        payload["unpriced_fees"] = list(remote.unpriced)
    kind = "order.filled" if order.state == "FILLED" else "order.partial"
    audit(db, order.tenant_id, "worker", kind, payload)
    if order.mode == "LIVE":
        notify_mode(
            "LIVE",
            f"Order {order.id} {order.side} {order.symbol} filled {delta} at {price} "
            f"({order.filled_quantity}/{order.quantity})",
        )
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
        close(db, order, cancelled_as)
    elif remote.state in ("EXPIRED", "REJECTED"):
        close(db, order, remote.state)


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
        close(db, order, cancelled_as, "NOT_AT_BROKER")
        return True
    settle(db, account, agent, order, remote, cancelled_as)
    return order.state in FINAL


def unwanted(db: Session, account: Account, agent: Agent, order: Order) -> bool:
    """True when a working order should no longer rest at the broker: its agent stopped
    monitoring or, for real money, any live lock closed. A position close — asked by the
    owner, or required by stop, target or holding time — stays until it fills or expires."""
    if order.purpose in ("FLATTEN", "EXIT"):
        return False
    if agent.state != "MONITORING":
        return True
    if order.mode != "LIVE":
        return False
    return agent.mode != "LIVE" or bool(live_open(db, account, agent.strategy_id))


def sync_order(
    db: Session,
    order_id: str,
    tenant: str,
    broker: BrokerAdapter,
    moment: datetime | None = None,
    mode: str = "PAPER",
) -> bool:
    """Follow one working order of `mode`. True when its fills or state changed."""
    account = lock_account(db, tenant)
    order = db.scalar(
        select(Order)
        .where(
            Order.id == order_id,
            Order.tenant_id == tenant,
            Order.mode == mode,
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
            close(db, order, "EXPIRED", "NOT_AT_BROKER")
        return before != (order.state, order.filled_quantity)
    settle(db, account, agent, order, remote)
    if order.state not in FINAL and late:
        withdraw(db, account, agent, order, broker, "EXPIRED")
    elif order.state not in FINAL and unwanted(db, account, agent, order):
        withdraw(db, account, agent, order, broker, "CANCELLED")
    return before != (order.state, order.filled_quantity)


def sync_working(
    db: Session,
    tenant: str,
    broker: BrokerAdapter,
    moment: datetime | None = None,
    mode: str = "PAPER",
) -> int:
    ids = list(
        db.scalars(
            select(Order.id)
            .where(Order.tenant_id == tenant, Order.mode == mode, Order.state.in_(WORKING))
            .order_by(Order.created_at)
        )
    )
    return sum(int(sync_order(db, order_id, tenant, broker, moment, mode)) for order_id in ids)
