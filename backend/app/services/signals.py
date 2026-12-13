import inspect
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.strategy import on_bar
from app.models import Agent, Candle, Instrument, SignalEmission
from app.services.sandbox import run_source


def intents_for(db: Session, agent: Agent, source: str) -> tuple[str, list[dict]]:
    candle = db.scalar(
        select(Candle)
        .join(Instrument, Instrument.id == Candle.instrument_id)
        .where(Instrument.symbol == agent.symbol, Candle.complete.is_(True))
        .order_by(Candle.open_time.desc())
    )
    if candle is None:
        return "", []
    rows = list(
        db.scalars(
            select(Candle)
            .where(
                Candle.instrument_id == candle.instrument_id,
                Candle.timeframe == candle.timeframe,
                Candle.complete.is_(True),
            )
            .order_by(Candle.open_time.desc())
            .limit(200)
        )
    )
    bars = [
        {"close": str(row.close), "open": str(row.open), "high": str(row.high), "low": str(row.low)}
        for row in reversed(rows)
    ]
    position = {"quantity": "0"}
    from app.models import Position

    held = db.scalar(
        select(Position).where(
            Position.agent_id == agent.id,
            Position.symbol == agent.symbol,
            Position.mode == agent.mode,
        )
    )
    if held is not None:
        position = {"quantity": str(held.quantity)}
    bar_time = candle.open_time.isoformat()
    try:
        if source.strip() == inspect.getsource(on_bar).strip():
            found = on_bar(bars, position)
        else:
            found = run_source(source, bars, position)
    except (RuntimeError, ValueError):
        return bar_time, []
    return bar_time, found


def remember(db: Session, agent: Agent, bar_time: str, side: str) -> bool:
    if not bar_time:
        return False
    exists = db.scalar(
        select(SignalEmission).where(
            SignalEmission.agent_id == agent.id,
            SignalEmission.bar_time == bar_time,
            SignalEmission.side == side,
        )
    )
    if exists:
        return False
    db.add(
        SignalEmission(tenant_id=agent.tenant_id, agent_id=agent.id, bar_time=bar_time, side=side)
    )
    return True


def notional_cap(step: int) -> Decimal:
    ladder = [Decimal("100"), Decimal("500"), Decimal("2000"), Decimal("10000")]
    return ladder[min(step, len(ladder) - 1)]
