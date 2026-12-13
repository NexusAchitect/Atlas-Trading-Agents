"""The local book of one external mode (PAPER or LIVE) and its anchor at the broker."""

from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.adapters.base import BrokerAdapter
from app.models import Account, Agent, Execution, Instrument, Order, now
from app.services.audit import audit

DEFAULT_QUOTE = "USDT"
WORKING = ("SUBMITTED", "PARTIAL")
EXTERNAL = ("PAPER", "LIVE")


def book_field(account: Account, mode: str, name: str):
    """One of the per-mode account columns, e.g. `paper_synced_at` or `live_synced_at`."""
    return getattr(account, f"{mode.lower()}_{name}")


def set_book(account: Account, mode: str, **values) -> None:
    for name, value in values.items():
        setattr(account, f"{mode.lower()}_{name}", value)


def pair(db: Session, symbol: str) -> tuple[str, str]:
    """Base asset and quote currency of a symbol; the instrument row wins over the name."""
    base, _, quote = symbol.split(":")[0].partition("/")
    instrument = db.scalar(select(Instrument).where(Instrument.symbol == symbol))
    if instrument is not None:
        quote = instrument.quote_currency
    return base, quote or DEFAULT_QUOTE


def book_symbols(db: Session, tenant: str, mode: str = "PAPER") -> list[str]:
    agents = db.scalars(
        select(Agent.symbol)
        .where(Agent.tenant_id == tenant, Agent.mode == mode, Agent.state != "ARCHIVED")
        .order_by(Agent.created_at)
    )
    orders = db.scalars(
        select(Order.symbol).where(Order.tenant_id == tenant, Order.mode == mode).distinct()
    )
    return list(dict.fromkeys([*agents, *sorted(orders)]))


def book_currency(db: Session, tenant: str, mode: str = "PAPER") -> str:
    symbols = book_symbols(db, tenant, mode)
    return pair(db, symbols[0])[1] if symbols else DEFAULT_QUOTE


@dataclass
class Movement:
    """What one mode's trading moved at the broker. `traded` is the quote received minus the
    quote paid, `booked` the fees the ledger carries in quote, `charged` the fees as the broker
    took them, `net` the quantity of each other asset after its fees."""

    traded: Decimal = Decimal(0)
    booked: Decimal = Decimal(0)
    charged: dict[str, Decimal] = field(default_factory=dict)
    net: dict[str, Decimal] = field(default_factory=dict)


def movement(db: Session, tenant: str, quote: str, mode: str = "PAPER") -> Movement:
    moved = Movement()
    traded = db.execute(
        select(
            Order.symbol,
            Order.side,
            func.sum(Execution.quantity),
            func.sum(Execution.quantity * Execution.price),
        )
        .join(Execution, Execution.order_id == Order.id)
        .where(Order.tenant_id == tenant, Order.mode == mode)
        .group_by(Order.symbol, Order.side)
    )
    for symbol, side, quantity, value in traded:
        sign = 1 if side == "BUY" else -1
        base = pair(db, symbol)[0]
        moved.net[base] = moved.net.get(base, Decimal(0)) + sign * quantity
        moved.traded -= sign * Decimal(value)
    booked = db.scalar(
        select(func.coalesce(func.sum(Order.fee), 0)).where(
            Order.tenant_id == tenant, Order.mode == mode
        )
    )
    moved.booked = Decimal(booked or 0)
    for fees in db.scalars(
        select(Order.broker_fees).where(
            Order.tenant_id == tenant, Order.mode == mode, Order.filled_quantity > 0
        )
    ):
        for asset, amount in (fees or {}).items():
            moved.charged[asset] = moved.charged.get(asset, Decimal(0)) + Decimal(str(amount))
    for asset, amount in moved.charged.items():
        if asset != quote:
            moved.net[asset] = moved.net.get(asset, Decimal(0)) - amount
    return moved


def flows(
    db: Session, tenant: str, quote: str, mode: str = "PAPER"
) -> tuple[Decimal, dict[str, Decimal]]:
    """The quote amount the cash of the book does not carry (fees booked in quote but charged
    in another asset) and the net quantity per other asset."""
    moved = movement(db, tenant, quote, mode)
    return moved.booked - moved.charged.get(quote, Decimal(0)), moved.net


def busy(db: Session, tenant: str, mode: str, skip_order: str = "") -> bool:
    """True while an order of this mode is, or may be, working at the broker."""
    count = db.scalar(
        select(func.count())
        .select_from(Order)
        .where(
            Order.tenant_id == tenant,
            Order.mode == mode,
            Order.id != skip_order,
            or_(
                Order.state.in_(WORKING),
                and_(Order.state == "QUEUED", Order.submitted_at.is_not(None)),
            ),
        )
    )
    return bool(count)


def sync_baseline(
    db: Session,
    account: Account,
    broker: BrokerAdapter,
    skip_order: str = "",
    mode: str = "PAPER",
) -> bool:
    """Anchor the book to the broker balance. Waits while an order may be working there.

    PAPER takes the quote balance as its cash. LIVE never does: `live_cash` is the capital of
    the step, so the quote balance is only kept as the baseline the reconciliation starts from."""
    if book_field(account, mode, "synced_at") is not None:
        return True
    tenant = account.tenant_id
    if busy(db, tenant, mode, skip_order):
        return False
    quote = book_currency(db, tenant, mode)
    remote = broker.balances()
    moved = movement(db, tenant, quote, mode)
    baseline = {
        asset: str(remote.get(asset, Decimal(0)) - moved.net.get(asset, Decimal(0)))
        for asset in sorted(set(remote) | set(moved.net))
        if asset != quote
    }
    payload = {"currency": quote}
    if mode == "PAPER":
        previous = account.paper_cash
        account.paper_cash = remote.get(quote, Decimal(0)) - (
            moved.booked - moved.charged.get(quote, Decimal(0))
        )
        payload.update(previous=str(previous), paper_cash=str(account.paper_cash))
    else:
        settled = moved.traded - moved.charged.get(quote, Decimal(0))
        baseline[quote] = str(remote.get(quote, Decimal(0)) - settled)
        payload["mode"] = mode
    set_book(account, mode, currency=quote, baseline=baseline, synced_at=now())
    audit(db, tenant, "worker", "broker.balance_synced", payload)
    return True
