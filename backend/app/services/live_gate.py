"""Every lock a LIVE order has to pass, read from the database only. It runs when the order is
accepted and again, from scratch, right before the order would leave. Any doubt refuses."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Account, Agent, BrokerCredential, Order, Position, StrategyVersion
from app.services import alerts
from app.services.baseline import backtest_returns
from app.services.broker_book import pair
from app.services.capital_steps import cap
from app.services.lifecycle import LIVE_STATES, live_blockers

OPEN = ("QUEUED", "SUBMITTED", "PARTIAL")


def baseline_missing(db: Session, strategy_id: str) -> bool:
    """True when the strategy has no backtest returns of its own. Without them the drift that
    takes real money back cannot be measured, so real money never starts."""
    return not backtest_returns(db, strategy_id)


def live_open(db: Session, account: Account, strategy_id: str) -> list[str]:
    """Why real money is closed for this strategy right now, regardless of any one order.
    Empty only when the flag is on, the account is not paused, the strategy holds an approval
    in force and nothing about the real book is in doubt."""
    tenant = account.tenant_id
    reasons = []
    if not settings().live_trading_enabled:
        reasons.append("LIVE_DISABLED")
    if account.killed:
        reasons.append("KILL_SWITCH")
    reasons += [item for item in live_blockers(db, tenant, strategy_id) if item not in reasons]
    version = db.get(StrategyVersion, strategy_id)
    if version is None or version.status not in LIVE_STATES:
        reasons.append("STRATEGY_NOT_LIVE")
    if baseline_missing(db, strategy_id):
        reasons.append("NO_BASELINE")
    if account.live_step_started_at is None:
        reasons.append("STEP_NOT_OPEN")
    if not alerts.configured():
        reasons.append("ALERTS_OFF")
    credentials = list(
        db.scalars(
            select(BrokerCredential).where(
                BrokerCredential.tenant_id == tenant, BrokerCredential.mode == "LIVE"
            )
        )
    )
    if any(item.withdraw_enabled for item in credentials):
        reasons.append("WITHDRAW_ENABLED")
    if account.live_reconcile_status == "diverged":
        reasons.append("RECONCILIATION")
    return reasons


def fee_in_base(db: Session, account: Account) -> bool:
    """True when the broker took the fee of a real buy out of the asset bought. The account
    then holds less than the book says, so a later sale of the whole position would fail."""
    rows = db.execute(
        select(Order.symbol, Order.broker_fees, Order.created_at).where(
            Order.tenant_id == account.tenant_id,
            Order.mode == "LIVE",
            Order.side == "BUY",
            Order.filled_quantity > 0,
        )
    )
    for symbol, fees, created in rows:
        if account.live_synced_at is not None and created < account.live_synced_at:
            continue
        if Decimal(str((fees or {}).get(pair(db, symbol)[0], "0"))) > 0:
            return True
    return False


def step_room(db: Session, account: Account, skip_order: str | None = None) -> Decimal:
    """Step capital not yet committed: the cap minus what real positions cost and what open
    real buys may still spend."""
    tenant = account.tenant_id
    held = sum(
        db.scalars(
            select(Position.cost).where(
                Position.tenant_id == tenant, Position.mode == "LIVE", Position.quantity > 0
            )
        ),
        Decimal(0),
    )
    buying = db.execute(
        select(Order.id, Order.quantity, Order.filled_quantity, Order.price).where(
            Order.tenant_id == tenant,
            Order.mode == "LIVE",
            Order.side == "BUY",
            Order.state.in_(OPEN),
        )
    )
    reserved = sum(
        (
            (quantity - filled) * price
            for order_id, quantity, filled, price in buying
            if order_id != skip_order
        ),
        Decimal(0),
    )
    return cap(account.live_step) - held - reserved


def live_reasons(
    db: Session,
    account: Account,
    agent: Agent,
    side: str,
    quantity: Decimal,
    price: Decimal,
    skip_order: str | None = None,
) -> list[str]:
    """Why this LIVE order must not leave. Empty means every lock holds right now."""
    reasons = live_open(db, account, agent.strategy_id)
    if agent.mode != "LIVE":
        reasons.append("AGENT_NOT_LIVE")
    if side == "BUY":
        notional = quantity * price
        if notional <= 0 or notional > cap(account.live_step):
            reasons.append("STEP_CAP")
        elif notional > step_room(db, account, skip_order):
            reasons.append("STEP_EXPOSURE")
        if fee_in_base(db, account):
            reasons.append("FEE_IN_BASE")
    return reasons
