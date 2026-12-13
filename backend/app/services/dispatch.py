from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.brokers import (
    BrokerAdapter,
    BrokerOrder,
    BrokerRejected,
    BrokerUnavailable,
    DuplicateOrder,
)
from app.adapters.brokers import OrderRequest as BrokerRequest
from app.config import settings
from app.models import Account, Agent, Order, now
from app.services import broker_access
from app.services.alerts import notify, notify_mode
from app.services.audit import audit
from app.services.broker_book import EXTERNAL, sync_baseline
from app.services.ledger import apply_fill, fill_cost
from app.services.order_guards import book_guards
from app.services.order_sync import close, overdue, settle
from app.services.risk_gate import lock_account, owned_agent, risk_check


def reject(
    db: Session, order: Order, reasons: list[str], detail: str = "", sent: bool = False
) -> bool:
    """Close the order as REJECTED and keep why on the row itself."""
    order.state = "REJECTED"
    order.reasons = list(reasons)
    order.reason_detail = detail[:300] or None
    if not sent:
        order.submitted_at = None
    payload: dict = {"order_id": order.id, "reasons": reasons}
    if detail:
        payload["detail"] = detail
    audit(db, order.tenant_id, "worker", "order.rejected", payload)
    notify_mode(order.mode, f"Order {order.id} rejected: {','.join(reasons)}")
    return True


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


def _take_testnet_price(db: Session, order: Order, broker: BrokerAdapter) -> bool:
    """Point a market paper order at the testnet ticker before risk and send.

    False leaves it queued. An owner limit is kept. No ticker — the broker is down, or the
    price is missing — clears the send attempt and waits for the next pass, the same way an
    unanchored book does. Nothing goes out at the candle price."""
    if order.priced_by != "market":
        return True
    reader = getattr(broker, "last_price", None)
    if reader is None:
        order.submitted_at = None
        return False
    try:
        fresh = reader(order.symbol)
    except BrokerUnavailable:
        order.submitted_at = None
        return False
    except BrokerRejected as error:
        reject(db, order, [error.reason], error.detail, error.sent)
        return False
    if fresh is None or fresh <= 0:
        order.submitted_at = None
        return False
    previous = order.price
    order.price = fresh
    audit(
        db,
        order.tenant_id,
        "worker",
        "order.repriced",
        {"order_id": order.id, "previous": str(previous), "price": str(fresh)},
    )
    return True


def _post(db: Session, account: Account, agent: Agent, order: Order, broker: BrokerAdapter) -> bool:
    """The one place an order leaves for a broker."""
    request = BrokerRequest(
        order.client_order_id,
        order.symbol,
        order.side,
        order.quantity,
        order.price,
        order.mode,
        "market" if order.purpose in ("FLATTEN", "EXIT") and order.side == "SELL" else "limit",
    )
    remote: BrokerOrder | None
    try:
        remote = broker.submit(request)
    except DuplicateOrder:
        remote = broker.fetch_order(order.client_order_id, order.symbol)
    except BrokerRejected as error:
        return reject(db, order, [error.reason], error.detail, error.sent)
    if remote is None:
        return False
    return _adopt(db, account, agent, order, remote)


def _submit_paper(db: Session, account: Account, agent: Agent, order: Order, verify: bool) -> bool:
    broker, missing = broker_access.route(db, order.tenant_id, "PAPER")
    if broker is None:
        return reject(db, order, [missing])
    if verify:
        remote = broker.fetch_order(order.client_order_id, order.symbol)
        if remote is not None:
            return _adopt(db, account, agent, order, remote)
    try:
        anchored = sync_baseline(db, account, broker, order.id)
    except BrokerRejected as error:
        return reject(db, order, [error.reason], error.detail)
    if not anchored:
        order.submitted_at = None
        return False
    if not _take_testnet_price(db, order, broker):
        return order.state != "QUEUED"
    reasons = risk_check(
        db,
        account,
        agent,
        order.quantity,
        "DISPATCH",
        order.id,
        order.side,
        order.mode,
        order.price,
    )
    reasons = reasons or book_guards(db, account, order)
    if reasons:
        return reject(db, order, reasons)
    return _post(db, account, agent, order, broker)


def _live_locks(db: Session, account: Account, agent: Agent, order: Order) -> list[str]:
    """Every lock, read again right before the order would leave. A position close — the
    owner's flatten, or a stop, target or holding-time exit — skips the strategy locks and
    can only sell. The exit still stops for the emergency pause. The flag is read first, for
    every order. What a sell may send is bounded by the real position, in `book_guards`."""
    if not settings().live_trading_enabled:
        return ["LIVE_DISABLED"]
    if order.purpose == "FLATTEN":
        return [] if order.side == "SELL" else ["FLATTEN_SELL_ONLY"]
    if order.purpose == "EXIT":
        if order.side != "SELL":
            return ["EXIT_SELL_ONLY"]
        return ["KILL_SWITCH"] if account.killed else []
    return risk_check(
        db,
        account,
        agent,
        order.quantity,
        "DISPATCH",
        order.id,
        order.side,
        "LIVE",
        order.price,
    )


def _unconfirmed(
    db: Session, account: Account, agent: Agent, order: Order, broker: BrokerAdapter | None
) -> bool:
    """A LIVE order whose earlier send has an unknown outcome is never sent again. It is
    adopted if the broker knows it; otherwise it waits and, past the time limit, is closed."""
    remote = None
    if broker is not None:
        remote = broker.fetch_order(order.client_order_id, order.symbol)
    if remote is not None:
        return _adopt(db, account, agent, order, remote)
    if not overdue(order, now()):
        return False
    close(db, order, "EXPIRED", "SEND_UNCONFIRMED")
    return True


def _submit_live(db: Session, account: Account, agent: Agent, order: Order, verify: bool) -> bool:
    if order.submitted_at is None:
        # Only an attempt recorded beforehand, in its own transaction, may reach the broker.
        return False
    if verify:
        broker, _missing = broker_access.route(db, order.tenant_id, "LIVE")
        return _unconfirmed(db, account, agent, order, broker)
    if not settings().live_trading_enabled:
        return reject(db, order, ["LIVE_DISABLED"])
    if (now() - order.created_at).total_seconds() > settings().order_ttl_seconds:
        order.submitted_at = None
        close(db, order, "EXPIRED", "QUEUE_TIMEOUT")
        return True
    broker, missing = broker_access.route(db, order.tenant_id, "LIVE")
    if broker is None:
        return reject(db, order, [missing])
    if account.live_synced_at is None:
        # The real book is anchored by the reconciliation pass, never on the way out.
        order.submitted_at = None
        return False
    reasons = _live_locks(db, account, agent, order)
    reasons = reasons or book_guards(db, account, order)
    if reasons:
        return reject(db, order, reasons)
    return _post(db, account, agent, order, broker)


def submit_external(db: Session, order: Order, verify: bool = False) -> bool:
    """Send one queued PAPER or LIVE order. With `verify`, an earlier attempt may have reached
    the broker, so it is looked up by client id first: PAPER sends again only when the broker
    does not know it, LIVE never sends again. A broker that cannot be reached raises
    BrokerUnavailable and leaves the order queued."""
    if order.mode not in EXTERNAL or order.state != "QUEUED":
        return False
    account = lock_account(db, order.tenant_id)
    agent = owned_agent(db, order.tenant_id, order.agent_id)
    if order.mode == "LIVE":
        return _submit_live(db, account, agent, order, verify)
    return _submit_paper(db, account, agent, order, verify)


def claim(db: Session, order_id: str, tenant: str) -> bool | None:
    """Record the send attempt before the broker is contacted, in its own transaction.
    True when an earlier attempt exists, None when the order is no longer queued."""
    order = db.scalar(
        select(Order)
        .where(
            Order.id == order_id,
            Order.tenant_id == tenant,
            Order.mode.in_(EXTERNAL),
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
    if order.mode == "LIVE":
        # Real orders only leave through the execution worker, which records each attempt.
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
            order.reasons = list(reasons)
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
        order.reasons = ["NO_POSITION"]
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
