from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Candle, Instrument, now
from app.services.ingest import rows_from_ohlcv
from app.services.market_data import store_candles


def sync_symbol(
    db: Session, adapter, symbol: str, timeframe: str = "1h", limit: int = 500, kind: str = "spot"
) -> dict:
    last = db.scalar(
        select(Candle.open_time)
        .join(Instrument, Instrument.id == Candle.instrument_id)
        .where(
            Instrument.symbol == symbol, Candle.timeframe == timeframe, Candle.complete.is_(True)
        )
        .order_by(Candle.open_time.desc())
        .limit(1)
    )
    cursor = int(last.timestamp() * 1000) + 1 if last is not None else None
    stored = 0
    issues: list[str] = []
    for _ in range(8):
        raw = adapter.fetch_ohlcv(symbol, timeframe, limit, since=cursor)
        if not raw:
            break
        report = store_candles(db, "binance", kind, rows_from_ohlcv(symbol, timeframe, raw, now()))
        stored += report["stored"]
        issues.extend(report["issues"])
        nxt = raw[-1][0]
        if cursor is not None and nxt <= cursor:
            break
        if len(raw) < limit:
            break
        cursor = nxt + 1
    return {"stored": stored, "issues": list(dict.fromkeys(issues))}


def sync_known(db: Session, adapter) -> int:
    symbols = list(db.scalars(select(Instrument.symbol).distinct()))
    total = 0
    for symbol in symbols:
        total += sync_symbol(db, adapter, symbol)["stored"]
    return total
