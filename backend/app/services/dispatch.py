from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.brokers import (
    AlpacaBroker,
    BrokerAdapter,
    BrokerOrder,
    BrokerRejected,
    CcxtBroker,
    DuplicateOrder,
    IbkrBroker,
    OrderRequest,
)
from app.models import Account, Agent, BrokerCredential, Instrument, Order, Position, now
from app.services.alerts import notify
from app.services.audit import audit
from app.services.ledger import apply_fill, fill_cost
from app.services.order_sync import settle
from app.services.paper_book import WORKING, pair, sync_baseline
from app.services.risk_gate import lock_account, owned_agent, risk_check
from app.services.security import cipher

BROKER_FACTORY = None
_brokers: dict[tuple[str, str], tuple[tuple[str, str, str], BrokerAdapter]] = {}


def resolve_broker(
    db: Session, tenant: str, mode: str, venue: str = "binance"
) -> BrokerAdapter | None:
    if BROKER_FACTORY is not None:
        return BROKER_FACTORY(db, tenant, mode)
    credential = db.scalar(
        select(BrokerCredential).where(
            BrokerCredential.tenant_id == tenant,
            BrokerCredential.mode == mode,
            BrokerCredential.venue == venue,
        )
    )
    if credential is None:
        credential = db.scalar(
            select(BrokerCredential).where(
                BrokerCredential.tenant_id == tenant, BrokerCredential.mode == mode
            )
        )
    if credential is None:
        return None
    stamp = (credential.venue, credential.key_cipher, credential.secret_cipher)
    cached = _brokers.get((tenant, mode))
    if cached is not None and cached[0] == stamp:
        return cached[1]
    box = cipher()
    key = box.decrypt(credential.key_cipher.encode()).decode()
    secret = box.decrypt(credential.secret_cipher.encode()).decode()
    broker: BrokerAdapter
    if credential.venue == "alpaca":
        broker = AlpacaBroker(key)
    elif credential.venue == "ibkr":
        broker = IbkrBroker(key)
    else:
        broker = CcxtBroker(key, secret, testnet=mode != "LIVE")
    _brokers[(tenant, mode)] = (stamp, broker)
    return broker


def _reject(
    db: Session, order: Order, reasons: list[str], detail: str = "", sent: bool = False
) -> bool:
    order.state = "REJECTED"
    if not sent:
        order.submitted_at = None
    payload: dict = {"order_id": order.id, "reasons": reasons}
    if detail:
        payload["detail"] = detail
    audit(db, order.tenant_id, "worker", "order.rejected", payload)
    notify(f"Order {order.id} rejected: {','.join(reasons)}")
    return True


def _paper_guards(db: Session, account: Account, order: Order) -> list[str]:
    reasons = []
    instrument = db.scalar(select(Instrument).where(Instrument.symbol == order.symbol))
    if instrument is not None and instrument.kind == "future":
        reasons.append("PAPER_SPOT_ONLY")
    if pair(db, order.symbol)[1] != account.paper_currency:
        reasons.append("QUOTE_CURRENCY")
    if order.side == "SELL":
        held = db.scalar(
            select(Position.quantity).where(
                Position.tenant_id == order.tenant_id,
                Position.agent_id == order.agent_id,
                Position.symbol == order.symbol,
            )
        ) or Decimal(0)
        selling = db.execute(
            select(Order.quantity, Order.filled_quantity).where(
                Order.tenant_id == order.tenant_id,
                Order.agent_id == order.agent_id,
                Order.symbol == order.symbol,
                Order.mode == "PAPER",
                Order.side == "SELL",
                Order.state.in_(WORKING),
            )
        )
        reserved = sum((quantity - filled for quantity, filled in selling), Decimal(0))
        if held - reserved < order.quantity:
            reasons.append("NO_POSITION")
    return reasons


def _adopt(db: Session, account: Account, agent: Agent, order: Order, remote: BrokerOrder) -> bool:
    order.state = "SUBMITTED"
    order.submitted_at = order.submitted_at or now()
    audit(
        db,
        order.tenant_id,
        "worker",
        "order.submitted",
        {"order_id": order.id, "client_order_id": order.client_order_id, "state": remote.state},
    )
    settle(db, account, agent, order, remote)
    return True


def submit_external(db: Session, order: Order, verify: bool = False) -> bool:
    """Send one queued paper order. With `verify`, an earlier attempt may have reached the
    broker, so it is looked up by client id before anything is sent again. A broker that cannot
    be reached raises BrokerUnavailable and leaves the order queued."""
    if order.mode != "PAPER" or order.state != "QUEUED":
        return False
    account = lock_account(db, order.tenant_id)
    agent = owned_agent(db, order.tenant_id, order.agent_id)
    broker = resolve_broker(db, order.tenant_id, "PAPER")
    if broker is None:
        return _reject(db, order, ["NO_BROKER"])
    if verify:
        remote = broker.fetch_order(order.client_order_id, order.symbol)
        if remote is not None:
            return _adopt(db, account, agent, order, remote)
    try:
        anchored = sync_baseline(db, account, broker, order.id)
    except BrokerRejected as error:
        return _reject(db, order, [error.reason], error.detail)
    if not anchored:
        order.submitted_at = None
        return False
    reasons = risk_check(db, account, agent, order.quantity, "DISPATCH", order.id, order.side)
    reasons = reasons or _paper_guards(db, account, order)
    if reasons:
        return _reject(db, order, reasons)
    request = OrderRequest(
        order.client_order_id, order.symbol, order.side, order.quantity, order.price, order.mode
    )
    try:
        remote = broker.submit(request)
    except DuplicateOrder:
        remote = broker.fetch_order(order.client_order_id, order.symbol)
        if remote is None:
            return False
    except BrokerRejected as error:
        return _reject(db, order, [error.reason], error.detail, error.sent)
    return _adopt(db, account, agent, order, remote)


def claim(db: Session, order_id: str, tenant: str) -> bool | None:
    """Record the send attempt before the broker is contacted, in its own transaction.
    True when an earlier attempt exists, None when the order is no longer queued."""
    order = db.scalar(
        select(Order)
        .where(
            Order.id == order_id,
            Order.tenant_id == tenant,
            Order.mode == "PAPER",
            Order.state == "QUEUED",
        )
        .with_for_update()
    )
    if order is None:
        return None
    earlier = order.submitted_at is not None
    if not earlier:
        order.submitted_at = now()
    return earlier


def submit_claimed(db: Session, order_id: str, tenant: str, verify: bool) -> bool:
    lock_account(db, tenant)
    order = db.scalar(
        select(Order).where(Order.id == order_id, Order.tenant_id == tenant).with_for_update()
    )
    return order is not None and submit_external(db, order, verify)


def process_order(db: Session, order_id: str, tenant: str, fill_qty: Decimal | None = None) -> bool:
    account = lock_account(db, tenant)
    order = db.scalar(
        select(Order).where(Order.id == order_id, Order.tenant_id == tenant).with_for_update()
    )
    if order is None or order.state not in {"QUEUED", "PARTIAL"}:
        return False
    if order.mode != "SIMULATION":
        return submit_external(db, order)
    agent = owned_agent(db, tenant, order.agent_id)
    remaining = order.quantity - order.filled_quantity
    requested = remaining if fill_qty is None else min(fill_qty, remaining)
    if requested <= 0:
        return False
    reasons = risk_check(db, account, agent, requested, "DISPATCH", order.id, order.side)
    if reasons:
        if order.filled_quantity == 0:
            order.state = "REJECTED"
            audit(
                db, tenant, "worker", "order.rejected", {"order_id": order.id, "reasons": reasons}
            )
            notify(f"Order {order.id} rejected: {','.join(reasons)}")
        return True
    fill_price, fee, bps = fill_cost(db, order, order.price, requested)
    order.slippage_bps = bps
    filled = apply_fill(db, account, order, agent, requested, fill_price, fee)
    if not filled:
        order.state = "REJECTED"
        audit(
            db,
            tenant,
            "worker",
            "order.rejected",
            {"order_id": order.id, "reasons": ["NO_POSITION"]},
        )
        notify(f"Order {order.id} rejected: NO_POSITION")
        return True
    audit(
        db,
        tenant,
        "worker",
        "order.filled" if order.state == "FILLED" else "order.partial",
        {"order_id": order.id, "quantity": str(requested), "synthetic": True},
    )
    return True
