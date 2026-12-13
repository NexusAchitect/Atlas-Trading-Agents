from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Agent, Lesson
from app.services.baseline import backtest_returns
from app.services.memory import add_lesson
from app.services.round_trips import closed_trades

SLIPPAGE_LIMIT_BPS = Decimal(25)
LOSS_MARGIN = Decimal("0.5")
LOSS_FLOOR = Decimal("0.005")
PLACES = Decimal("0.00000001")


def slippage_bps(expected: Decimal, realized: Decimal, side: str = "BUY") -> Decimal:
    """Signed slippage: positive when the fill was worse than expected (a BUY above the price,
    a SELL below it), negative when it was better."""
    if expected <= 0:
        return Decimal(0)
    adverse = realized - expected if side == "BUY" else expected - realized
    return adverse / expected * Decimal(10000)


def loss_limit(returns: list[Decimal]) -> Decimal | None:
    """Worst return per trade still expected from the backtest: its worst trade (zero when it
    never lost) widened by half its size, and by at least 0.5% of entry notional."""
    if not returns:
        return None
    worst = min(min(returns), Decimal(0))
    return worst - max(abs(worst) * LOSS_MARGIN, LOSS_FLOOR)


def review_closed(db: Session, tenant: str, agent: Agent, mode: str = "PAPER") -> int:
    """One `live` lesson per closed trade of the book of `mode` that lost more than the backtest
    expected or slipped past the limit. The trade's last execution is the evidence, so it is
    never repeated."""
    trades = closed_trades(db, tenant, [agent.id], mode)
    if not trades:
        return 0
    reviewed = set(
        db.scalars(
            select(Lesson.evidence_id).where(
                Lesson.tenant_id == tenant,
                Lesson.origin == "live",
                Lesson.evidence_id.in_([trade.id for trade in trades]),
            )
        )
    )
    limit = loss_limit(backtest_returns(db, agent.strategy_id))
    created = 0
    for trade in trades:
        if trade.id in reviewed:
            continue
        causes = []
        if limit is not None and trade.ret < limit:
            causes.append(
                f"retorno de {trade.ret.quantize(PLACES)} no trade, abaixo do limite "
                f"{limit.quantize(PLACES)} esperado pelo backtest"
            )
        if trade.slippage_bps > SLIPPAGE_LIMIT_BPS:
            causes.append(
                f"slippage de {trade.slippage_bps.quantize(Decimal('0.01'))} bps, acima de "
                f"{SLIPPAGE_LIMIT_BPS} bps"
            )
        if not causes:
            continue
        add_lesson(
            db,
            tenant,
            "guidance",
            {"symbol": trade.symbol, "strategy_id": agent.strategy_id},
            f"Trade em {'capital real' if mode == 'LIVE' else 'paper'} fora do esperado pelo backtest",
            "; ".join(causes),
            "revalidate",
            "live",
            trade.id,
        )
        created += 1
    return created
