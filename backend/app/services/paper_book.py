from decimal import Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.adapters.base import BrokerAdapter
from app.models import Account, Agent, Execution, Instrument, Order, now
from app.services.audit import audit

DEFAULT_QUOTE = "USDT"
WORKING = ("SUBMITTED", "PARTIAL")


def pair(db: Session, symbol: str) -> tuple[str, str]:
    """Base asset and quote currency of a symbol; the instrument row wins over the name."""
    base, _, quote = symbol.split(":")[0].partition("/")
    instrument = db.scalar(select(Instrument).where(Instrument.symbol == symbol))
    if instrument is not None:
        quote = instrument.quote_currency
    return base, quote or DEFAULT_QUOTE


def paper_symbols(db: Session, tenant: str) -> list[str]:
    agents = db.scalars(
        select(Agent.symbol)
        .where(Agent.tenant_id == tenant, Agent.mode == "PAPER", Agent.state != "ARCHIVED")
        .order_by(Agent.created_at)
    )
    orders = db.scalars(
        select(Order.symbol).where(Order.tenant_id == tenant, Order.mode == "PAPER").distinct()
    )
    return list(dict.fromkeys([*agents, *sorted(orders)]))


def book_currency(db: Session, tenant: str) -> str:
    symbols = paper_symbols(db, tenant)
    return pair(db, symbols[0])[1] if symbols else DEFAULT_QUOTE


def flows(db: Session, tenant: str, quote: str) -> tuple[Decimal, dict[str, Decimal]]:
    """What paper trading moved at the broker: the quote amount `paper_cash` does not carry
    (fees booked in quote but charged in another asset) and the net quantity per other asset."""
    net: dict[str, Decimal] = {}
    traded = db.execute(
        select(Order.symbol, Order.side, func.sum(Execution.quantity))
        .join(Execution, Execution.order_id == Order.id)
        .where(Order.tenant_id == tenant, Order.mode == "PAPER")
        .group_by(Order.symbol, Order.side)
    )
    for symbol, side, quantity in traded:
        base = pair(db, symbol)[0]
        net[base] = net.get(base, Decimal(0)) + (quantity if side == "BUY" else -quantity)
    booked = db.scalar(
        select(func.coalesce(func.sum(Order.fee), 0)).where(
            Order.tenant_id == tenant, Order.mode == "PAPER"
        )
    )
    charged: dict[str, Decimal] = {}
    for fees in db.scalars(
        select(Order.broker_fees).where(
            Order.tenant_id == tenant, Order.mode == "PAPER", Order.filled_quantity > 0
        )
    ):
        for asset, amount in (fees or {}).items():
            charged[asset] = charged.get(asset, Decimal(0)) + Decimal(str(amount))
    for asset, amount in charged.items():
        if asset != quote:
            net[asset] = net.get(asset, Decimal(0)) - amount
    return Decimal(booked or 0) - charged.get(quote, Decimal(0)), net


def sync_baseline(
    db: Session, account: Account, broker: BrokerAdapter, skip_order: str = ""
) -> bool:
    """Anchor the paper book to the broker balance. Waits while an order may be working there."""
    if account.paper_synced_at is not None:
        return True
    tenant = account.tenant_id
    busy = db.scalar(
        select(func.count())
        .select_from(Order)
        .where(
            Order.tenant_id == tenant,
            Order.mode == "PAPER",
            Order.id != skip_order,
            or_(
                Order.state.in_(WORKING),
                and_(Order.state == "QUEUED", Order.submitted_at.is_not(None)),
            ),
        )
    )
    if busy:
        return False
    quote = book_currency(db, tenant)
    remote = broker.balances()
    offset, net = flows(db, tenant, quote)
    previous = account.paper_cash
    account.paper_cash = remote.get(quote, Decimal(0)) - offset
    account.paper_currency = quote
    account.paper_baseline = {
        asset: str(remote.get(asset, Decimal(0)) - net.get(asset, Decimal(0)))
        for asset in sorted(set(remote) | set(net))
        if asset != quote
    }
    account.paper_synced_at = now()
    audit(
        db,
        tenant,
        "worker",
        "broker.balance_synced",
        {"currency": quote, "previous": str(previous), "paper_cash": str(account.paper_cash)},
    )
    return True
