"""The capital ladder and what the real book did inside the current step."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account, Agent, Position, now
from app.services.market_data import quote
from app.services.round_trips import closed_trades
from app.services.signals import notional_cap

LADDER = tuple(notional_cap(step) for step in range(4))
MIN_TRADES = 20
MIN_DAYS = 14
MAX_DRAWDOWN = Decimal("0.10")
PLACES = Decimal("0.00000001")

# Elapsed time is read through this name so a test can move the clock. What is stored in the
# database is always the real moment.
clock = now


def cap(step: int) -> Decimal:
    return notional_cap(max(step, 0))


def last_step() -> int:
    return len(LADDER) - 1


@dataclass(frozen=True)
class StepMetrics:
    """Real trading since the step began. `pnl` is realized, `unrealized` marks the open real
    positions to the last quote, `drawdown` is the worst fall of step capital plus result from
    its own peak, as a fraction (0.10 = 10%)."""

    step: int
    cap: Decimal
    started_at: datetime | None
    days: int
    closed_trades: int
    pnl: Decimal
    unrealized: Decimal
    drawdown: Decimal


def unrealized(db: Session, tenant: str) -> Decimal:
    """Open real positions marked to the last known price. A symbol without a price counts
    at cost, so it neither hides a loss it cannot measure nor invents one."""
    total = Decimal(0)
    for position in db.scalars(
        select(Position).where(
            Position.tenant_id == tenant, Position.mode == "LIVE", Position.quantity > 0
        )
    ):
        price, _moment, _age = quote(db, position.symbol)
        if price > 0:
            total += position.quantity * price - position.cost
    return total


def drawdown(base: Decimal, results: list[Decimal], open_result: Decimal) -> Decimal:
    """Largest fall from a peak of `base` plus the running sum of `results`, ending with the
    open result on top of the last point."""
    if base <= 0:
        return Decimal(0)
    equity = peak = base
    worst = Decimal(0)
    for index, result in enumerate([*results, open_result]):
        point = equity + result
        if index < len(results):
            equity = point
        peak = max(peak, point)
        worst = max(worst, (peak - point) / peak)
    return worst.quantize(PLACES)


def step_metrics(db: Session, account: Account) -> StepMetrics:
    started = account.live_step_started_at
    agent_ids = list(db.scalars(select(Agent.id).where(Agent.tenant_id == account.tenant_id)))
    trades = (
        closed_trades(db, account.tenant_id, agent_ids, "LIVE", started)
        if started is not None
        else []
    )
    results = [trade.pnl for trade in trades]
    open_result = unrealized(db, account.tenant_id) if started is not None else Decimal(0)
    limit = cap(account.live_step)
    return StepMetrics(
        step=account.live_step,
        cap=limit,
        started_at=started,
        days=(clock() - started).days if started is not None else 0,
        closed_trades=len(trades),
        pnl=sum(results, Decimal(0)),
        unrealized=open_result,
        drawdown=drawdown(limit, results, open_result),
    )
