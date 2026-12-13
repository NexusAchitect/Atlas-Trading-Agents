from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Agent, Order, StrategyVersion
from app.services.alerts import notify
from app.services.audit import audit
from app.services.baseline import backtest_returns
from app.services.memory import add_lesson
from app.services.round_trips import closed_trades

MIN_CLOSED_TRADES = 10
BAND_SHARE = Decimal("0.5")
BAND_FLOOR = Decimal("0.001")
PLACES = Decimal("0.00000001")


@dataclass(frozen=True)
class DriftReport:
    """Mean return per closed trade, as a fraction of entry notional (0.01 = 1%)."""

    strategy_id: str
    closed_trades: int
    baseline: Decimal | None
    low: Decimal | None
    high: Decimal | None
    realized: Decimal | None
    drifted: bool
    symbols: tuple[str, ...] = ()


def band(baseline: Decimal) -> tuple[Decimal, Decimal]:
    """Baseline plus or minus half its size, never narrower than 0.1% of entry notional."""
    width = max(abs(baseline) * BAND_SHARE, BAND_FLOOR)
    return (baseline - width).quantize(PLACES), (baseline + width).quantize(PLACES)


def _mean(values: list[Decimal]) -> Decimal | None:
    if not values:
        return None
    return (sum(values, Decimal(0)) / Decimal(len(values))).quantize(PLACES)


def measure(
    db: Session,
    tenant: str,
    strategy_id: str,
    mode: str = "PAPER",
    since: datetime | None = None,
) -> DriftReport:
    """Closed trades of the strategy in the book of `mode` against its backtest band. With
    `since`, only the trades closed from that moment on."""
    agent_ids = list(
        db.scalars(
            select(Agent.id).where(Agent.tenant_id == tenant, Agent.strategy_id == strategy_id)
        )
    )
    trades = closed_trades(db, tenant, agent_ids, mode, since)
    realized = _mean([trade.ret for trade in trades])
    baseline = _mean(backtest_returns(db, strategy_id))
    low, high = band(baseline) if baseline is not None else (None, None)
    drifted = (
        len(trades) >= MIN_CLOSED_TRADES
        and realized is not None
        and low is not None
        and high is not None
        and not low <= realized <= high
    )
    symbols = tuple(sorted({trade.symbol for trade in trades}))
    return DriftReport(strategy_id, len(trades), baseline, low, high, realized, drifted, symbols)


def enforce(db: Session, tenant: str, strategy_id: str, actor: str = "worker") -> DriftReport:
    """Demote the strategy once its paper trades left the backtest band. Its PAPER agents of
    this tenant stop monitoring and their unsent orders are cancelled; orders already at the
    broker are withdrawn by the order follow-up because the agent no longer monitors."""
    report = measure(db, tenant, strategy_id)
    version = db.get(StrategyVersion, strategy_id)
    if not report.drifted or version is None or version.status == "demoted":
        return report
    version.status = "demoted"
    agents = list(
        db.scalars(
            select(Agent).where(
                Agent.tenant_id == tenant, Agent.strategy_id == strategy_id, Agent.mode == "PAPER"
            )
        )
    )
    for agent in agents:
        if agent.state == "MONITORING":
            agent.state = "SUSPENDED"
    for order in db.scalars(
        select(Order).where(
            Order.tenant_id == tenant,
            Order.mode == "PAPER",
            Order.state == "QUEUED",
            Order.submitted_at.is_(None),
            Order.agent_id.in_([agent.id for agent in agents]),
        )
    ):
        order.state = "CANCELLED"
    context = {"strategy_id": strategy_id}
    if len(report.symbols) == 1:
        context["symbol"] = report.symbols[0]
    cause = (
        f"drift: retorno médio por trade {report.realized} fora da faixa "
        f"[{report.low}, {report.high}] em {report.closed_trades} trades fechados"
    )
    add_lesson(
        db,
        tenant,
        "guidance",
        context,
        "Paper saiu da faixa do backtest",
        cause,
        "revalidate",
        "live",
        strategy_id,
    )
    audit(
        db,
        tenant,
        actor,
        "strategy.demoted",
        {
            "strategy_id": strategy_id,
            "closed_trades": report.closed_trades,
            "baseline": str(report.baseline),
            "realized": str(report.realized),
            "low": str(report.low),
            "high": str(report.high),
        },
    )
    notify(f"Strategy {strategy_id} demoted")
    return report
