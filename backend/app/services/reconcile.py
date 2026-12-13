from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.base import BrokerAdapter, BrokerError
from app.models import Account, Agent, Order, now
from app.services.alerts import notify
from app.services.audit import audit
from app.services.broker_book import (
    WORKING,
    book_currency,
    book_field,
    book_symbols,
    movement,
    pair,
    set_book,
)
from app.services.order_sync import sync_working

UNREACHABLE = "BROKER_UNREACHABLE"
CASH_FLOOR = Decimal("0.01")
POSITION_FLOOR = Decimal("0.000001")
RELATIVE_TOLERANCE = Decimal("0.0001")


def tolerance(expected: Decimal, floor: Decimal) -> Decimal:
    """Residue allowed between the two books: a fixed floor or 0.01% of the expected amount."""
    return max(floor, abs(expected) * RELATIVE_TOLERANCE)


def compare(
    ledger_cash: Decimal,
    broker_cash: Decimal,
    local_ids: set[str],
    remote_ids: set[str],
    cash_tolerance: Decimal = Decimal(0),
    uncertain_ids: frozenset[str] = frozenset(),
) -> list[str]:
    reasons = []
    if abs(ledger_cash - broker_cash) > cash_tolerance:
        reasons.append("BALANCE")
    if local_ids - remote_ids or remote_ids - local_ids - uncertain_ids:
        reasons.append("ORDERS")
    return reasons


def _check(db: Session, account: Account, broker: BrokerAdapter, mode: str) -> list[str]:
    tenant = account.tenant_id
    quote = book_field(account, mode, "currency") or book_currency(db, tenant, mode)
    symbols = book_symbols(db, tenant, mode)
    balances = broker.balances()
    remote_ids = {item.client_order_id for item in broker.open_orders(symbols)}
    local = list(
        db.execute(
            select(Order.client_order_id, Order.state, Order.submitted_at).where(
                Order.tenant_id == tenant,
                Order.mode == mode,
                Order.state.in_((*WORKING, "QUEUED")),
            )
        )
    )
    working = {client_id for client_id, state, _sent in local if state in WORKING}
    uncertain = frozenset(
        client_id for client_id, state, sent in local if state == "QUEUED" and sent is not None
    )
    moved = movement(db, tenant, quote, mode)
    baseline = book_field(account, mode, "baseline") or {}
    charged = moved.charged.get(quote, Decimal(0))
    if mode == "PAPER":
        expected = account.paper_cash + moved.booked - charged
    else:
        # LIVE compares by difference: what the account held at the anchor plus what the
        # Atlas orders moved since. `live_cash` is the capital of the step, not this balance.
        expected = Decimal(str(baseline.get(quote, "0"))) + moved.traded - charged
    reasons = compare(
        expected,
        balances.get(quote, Decimal(0)),
        working,
        remote_ids,
        tolerance(expected, CASH_FLOOR),
        uncertain,
    )
    for asset in sorted(({pair(db, symbol)[0] for symbol in symbols} | set(moved.net)) - {quote}):
        held = Decimal(str(baseline.get(asset, "0"))) + moved.net.get(asset, Decimal(0))
        if abs(held - balances.get(asset, Decimal(0))) > tolerance(held, POSITION_FLOOR):
            reasons.append("POSITIONS")
            break
    return reasons


def _record(account: Account, mode: str, status: str, reasons: list[str]) -> bool:
    previous = (
        book_field(account, mode, "reconcile_status"),
        book_field(account, mode, "reconcile_reasons"),
    )
    set_book(
        account,
        mode,
        reconcile_status=status,
        reconcile_reasons=list(reasons),
        reconciled_at=now(),
    )
    return previous != (status, reasons)


def mark_unreachable(db: Session, tenant: str, mode: str = "PAPER") -> None:
    account = db.scalar(select(Account).where(Account.tenant_id == tenant).with_for_update())
    if account is not None:
        _record(account, mode, "pending", [UNREACHABLE])


def reconcile(db: Session, tenant: str, broker: BrokerAdapter, mode: str = "PAPER") -> list[str]:
    """Compare the book of `mode` with the broker. A mismatch is confirmed after booking the
    fills that landed since the last poll, and only then suspends the tenant's agents of that
    mode."""
    account = db.scalar(select(Account).where(Account.tenant_id == tenant).with_for_update())
    if account is None:
        return ["ACCOUNT"]
    try:
        reasons = _check(db, account, broker, mode)
        if reasons:
            sync_working(db, tenant, broker, mode=mode)
            reasons = _check(db, account, broker, mode)
    except BrokerError:
        _record(account, mode, "pending", [UNREACHABLE])
        return [UNREACHABLE]
    changed = _record(account, mode, "diverged" if reasons else "ok", reasons)
    if not reasons:
        return reasons
    for agent in db.scalars(
        select(Agent).where(
            Agent.tenant_id == tenant, Agent.mode == mode, Agent.state == "MONITORING"
        )
    ):
        agent.state = "SUSPENDED"
    if changed:
        payload: dict = {"reasons": reasons}
        if mode != "PAPER":
            payload["mode"] = mode
        audit(db, tenant, "worker", "broker.diverged", payload)
        label = "" if mode == "PAPER" else f"[{mode}] "
        notify(f"{label}Divergence: {','.join(reasons)}")
    return reasons
