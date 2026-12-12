from datetime import UTC, datetime
from decimal import Decimal

from app.services.market_data import FRAME_SECONDS, store_candles


def rows_from_ohlcv(symbol: str, timeframe: str, raw: list[list], now: datetime) -> list[dict]:
    step = FRAME_SECONDS[timeframe]
    parsed = []
    for item in raw:
        opened = datetime.fromtimestamp(item[0] / 1000, UTC)
        complete = (now - opened).total_seconds() >= step
        parsed.append(
            {
                "symbol": symbol,
                "timeframe": timeframe,
                "open_time": opened,
                "open": Decimal(str(item[1])),
                "high": Decimal(str(item[2])),
                "low": Decimal(str(item[3])),
                "close": Decimal(str(item[4])),
                "volume": Decimal(str(item[5])),
                "complete": complete,
            }
        )
    return parsed


def ingest(db, adapter, symbol: str, timeframe: str, limit: int = 500) -> dict:
    from app.models import now

    raw = adapter.fetch_ohlcv(symbol, timeframe, limit)
    rows = rows_from_ohlcv(symbol, timeframe, raw, now())
    return store_candles(db, "binance", "spot", rows)
