from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.base import BrokerAdapter, BrokerError
from app.models import Account, Agent, Order, now
from app.services.alerts import notify
from app.services.audit import audit
from app.services.order_sync import sync_working
from app.services.paper_book import WORKING, book_currency, flows, pair, paper_symbols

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


def _check(db: Session, account: Account, broker: BrokerAdapter) -> list[str]:
    tenant = account.tenant_id
    quote = account.paper_currency or book_currency(db, tenant)
    symbols = paper_symbols(db, tenant)
    balances = broker.balances()
    remote_ids = {item.client_order_id for item in broker.open_orders(symbols)}
    local = list(
        db.execute(
            select(Order.client_order_id, Order.state, Order.submitted_at).where(
                Order.tenant_id == tenant,
                Order.mode == "PAPER",
                Order.state.in_((*WORKING, "QUEUED")),
            )
        )
    )
    working = {client_id for client_id, state, _sent in local if state in WORKING}
    uncertain = frozenset(
        client_id for client_id, state, sent in local if state == "QUEUED" and sent is not None
    )
    offset, net = flows(db, tenant, quote)
    expected = account.paper_cash + offset
    reasons = compare(
        expected,
        balances.get(quote, Decimal(0)),
        working,
        remote_ids,
        tolerance(expected, CASH_FLOOR),
        uncertain,
    )
    baseline = account.paper_baseline or {}
    for asset in sorted(({pair(db, symbol)[0] for symbol in symbols} | set(net)) - {quote}):
        held = Decimal(str(baseline.get(asset, "0"))) + net.get(asset, Decimal(0))
        if abs(held - balances.get(asset, Decimal(0))) > tolerance(held, POSITION_FLOOR):
            reasons.append("POSITIONS")
            break
    return reasons


def _record(account: Account, status: str, reasons: list[str]) -> bool:
    changed = (account.paper_reconcile_status, account.paper_reconcile_reasons) != (
        status,
        reasons,
    )
    account.paper_reconcile_status = status
    account.paper_reconcile_reasons = list(reasons)
    account.paper_reconciled_at = now()
    return changed


def mark_unreachable(db: Session, tenant: str) -> None:
    account = db.scalar(select(Account).where(Account.tenant_id == tenant).with_for_update())
    if account is not None:
        _record(account, "pending", [UNREACHABLE])


def reconcile(db: Session, tenant: str, broker: BrokerAdapter) -> list[str]:
    """Compare the paper book with the broker. A mismatch is confirmed after booking the fills
    that landed since the last poll, and only then suspends the tenant's PAPER agents."""
    account = db.scalar(select(Account).where(Account.tenant_id == tenant).with_for_update())
    if account is None:
        return ["ACCOUNT"]
    try:
        reasons = _check(db, account, broker)
        if reasons:
            sync_working(db, tenant, broker)
            reasons = _check(db, account, broker)
    except BrokerError:
        _record(account, "pending", [UNREACHABLE])
        return [UNREACHABLE]
    changed = _record(account, "diverged" if reasons else "ok", reasons)
    if not reasons:
        return reasons
    for agent in db.scalars(
        select(Agent).where(
            Agent.tenant_id == tenant, Agent.mode == "PAPER", Agent.state == "MONITORING"
        )
    ):
        agent.state = "SUSPENDED"
    if changed:
        audit(db, tenant, "worker", "broker.diverged", {"reasons": reasons})
        notify(f"Divergence: {','.join(reasons)}")
    return reasons
