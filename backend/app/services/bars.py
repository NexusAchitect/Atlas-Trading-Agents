from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Candle, Instrument

MIN_BARS = 12


def load_bars(db: Session, symbol: str, timeframe: str | None = None) -> list[dict]:
    query = (
        select(Candle)
        .join(Instrument, Instrument.id == Candle.instrument_id)
        .where(Instrument.symbol == symbol, Candle.complete.is_(True))
    )
    if timeframe:
        query = query.where(Candle.timeframe == timeframe)
    return [
        {"close": str(row.close), "open": str(row.open), "high": str(row.high), "low": str(row.low)}
        for row in db.scalars(query.order_by(Candle.open_time))
    ]


def count_bars(db: Session, symbol: str, timeframe: str | None = None) -> int:
    query = (
        select(func.count(Candle.id))
        .join(Instrument, Instrument.id == Candle.instrument_id)
        .where(Instrument.symbol == symbol, Candle.complete.is_(True))
    )
    if timeframe:
        query = query.where(Candle.timeframe == timeframe)
    return int(db.scalar(query) or 0)


def covered_markets(db: Session, minimum: int) -> list[tuple[str, str]]:
    """Symbols with enough complete candles, each with its best covered timeframe."""
    total = func.count(Candle.id)
    rows = db.execute(
        select(Instrument.symbol, Candle.timeframe, total)
        .join(Candle, Candle.instrument_id == Instrument.id)
        .where(Candle.complete.is_(True))
        .group_by(Instrument.symbol, Candle.timeframe)
        .having(total >= minimum)
        .order_by(Instrument.symbol, total.desc(), Candle.timeframe)
    )
    best: dict[str, str] = {}
    for symbol, timeframe, _count in rows:
        best.setdefault(symbol, timeframe)
    return sorted(best.items())
