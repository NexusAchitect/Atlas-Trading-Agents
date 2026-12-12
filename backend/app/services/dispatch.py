from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.brokers import (
    AlpacaBroker,
    BrokerAdapter,
    CcxtBroker,
    IbkrBroker,
    OrderRequest,
)
from app.models import BrokerCredential, Order
from app.services.alerts import notify
from app.services.audit import audit
from app.services.ledger import apply_fill, fill_cost
from app.services.risk_gate import lock_account, owned_agent, risk_check
from app.services.security import cipher

BROKER_FACTORY = None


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
    box = cipher()
    key = box.decrypt(credential.key_cipher.encode()).decode()
    secret = box.decrypt(credential.secret_cipher.encode()).decode()
    if credential.venue == "alpaca":
        return AlpacaBroker(key)
    if credential.venue == "ibkr":
        return IbkrBroker(key)
    return CcxtBroker(key, secret, testnet=mode != "LIVE")


def submit_external(db: Session, order: Order) -> bool:
    account = lock_account(db, order.tenant_id)
    agent = owned_agent(db, order.tenant_id, order.agent_id)
    remaining = order.quantity - order.filled_quantity
    reasons = risk_check(db, account, agent, remaining, "DISPATCH", order.id, order.side)
    if reasons:
        order.state = "REJECTED"
        audit(
            db,
            order.tenant_id,
            "worker",
            "order.rejected",
            {"order_id": order.id, "reasons": reasons},
        )
        notify(f"Order {order.id} rejected: {','.join(reasons)}")
        return True
    broker = resolve_broker(db, order.tenant_id, order.mode)
    if broker is None:
        order.state = "REJECTED"
        audit(
            db,
            order.tenant_id,
            "worker",
            "order.rejected",
            {"order_id": order.id, "reasons": ["NO_BROKER"]},
        )
        notify(f"Order {order.id} rejected: NO_BROKER")
        return True
    remote = broker.submit(
        OrderRequest(
            order.idempotency_key, order.symbol, order.side, remaining, order.price, order.mode
        )
    )
    order.state = "SUBMITTED"
    if remote.filled > 0:
        apply_fill(db, account, order, agent, remote.filled, remote.price, Decimal(0))
    audit(
        db,
        order.tenant_id,
        "worker",
        "order.submitted",
        {"order_id": order.id, "client_order_id": order.idempotency_key, "state": order.state},
    )
    return True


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


def dispatch_paper(db: Session) -> int:
    pending = list(
        db.scalars(
            select(Order)
            .where(Order.mode == "PAPER", Order.state.in_(("QUEUED", "PARTIAL")))
            .limit(50)
        )
    )
    count = 0
    for order in pending:
        count += int(submit_external(db, order))
    return count
