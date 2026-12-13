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


PAGE = 1000  # Binance returns at most this many klines per request


def ingest(db, adapter, symbol: str, timeframe: str, limit: int = 500) -> dict:
    from app.models import now

    moment = now()
    if limit <= PAGE:
        raw = adapter.fetch_ohlcv(symbol, timeframe, limit)
    else:
        step_ms = FRAME_SECONDS[timeframe] * 1000
        cursor = int(moment.timestamp() * 1000) - limit * step_ms
        raw = []
        while len(raw) < limit:
            page = adapter.fetch_ohlcv(symbol, timeframe, min(PAGE, limit - len(raw)), since=cursor)
            fresh = [item for item in page if item[0] >= cursor]
            if not fresh:
                break
            raw.extend(fresh)
            cursor = fresh[-1][0] + 1
    rows = rows_from_ohlcv(symbol, timeframe, raw, moment)
    return store_candles(db, "binance", "spot", rows)
