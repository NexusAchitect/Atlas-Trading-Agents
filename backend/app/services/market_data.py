from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.strategy import STRATEGY_ID
from app.models import Candle, Instrument, now

FRAME_SECONDS = {"15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
SYNTHETIC = "SYNTH-ETF"


def assess(candles: list[dict]) -> list[str]:
    reasons: list[str] = []
    seen: set[datetime] = set()
    ordered = sorted(candles, key=lambda row: row["open_time"])
    for index, candle in enumerate(ordered):
        if candle["open_time"] in seen:
            reasons.append("DUPLICATE")
        seen.add(candle["open_time"])
        if not candle.get("complete", True):
            reasons.append("INCOMPLETE")
        high, low = Decimal(str(candle["high"])), Decimal(str(candle["low"]))
        open_, close = Decimal(str(candle["open"])), Decimal(str(candle["close"]))
        if high < max(open_, close) or low > min(open_, close) or low > high:
            reasons.append("RANGE")
        if index:
            gap = (candle["open_time"] - ordered[index - 1]["open_time"]).total_seconds()
            if gap > FRAME_SECONDS[candle["timeframe"]]:
                reasons.append("GAP")
    return list(dict.fromkeys(reasons))


def quote(db: Session, symbol: str) -> tuple[Decimal, datetime, int]:
    timestamp = now()
    if symbol == SYNTHETIC or symbol == STRATEGY_ID:
        return Decimal("100.00000000"), timestamp, 30
    candle = db.scalar(
        select(Candle)
        .join(Instrument, Instrument.id == Candle.instrument_id)
        .where(Instrument.symbol == symbol, Candle.complete.is_(True))
        .order_by(Candle.open_time.desc())
    )
    if candle is None:
        return Decimal(0), timestamp - timedelta(days=1), 30
    frame = FRAME_SECONDS.get(candle.timeframe, 3600)
    close_time = candle.open_time + timedelta(seconds=frame)
    return candle.close, close_time, frame + 30


def store_candles(db: Session, venue: str, kind: str, rows: list[dict]) -> dict:
    kept = 0
    issues = assess(rows)
    blocking = {code for code in issues if code in {"RANGE", "INCOMPLETE"}}
    seen: set[tuple] = set()
    for row in rows:
        if not row.get("complete", True):
            continue
        high, low = Decimal(str(row["high"])), Decimal(str(row["low"]))
        open_, close = Decimal(str(row["open"])), Decimal(str(row["close"]))
        if high < max(open_, close) or low > min(open_, close):
            continue
        instrument = db.scalar(
            select(Instrument).where(Instrument.venue == venue, Instrument.symbol == row["symbol"])
        )
        if instrument is None:
            instrument = Instrument(
                venue=venue,
                symbol=row["symbol"],
                kind=kind,
                tick=Decimal("0.01"),
                lot=Decimal("0.0001"),
                min_notional=Decimal("5"),
                maker_fee=Decimal("0.001"),
                taker_fee=Decimal("0.001"),
                margin_rate=Decimal("0.1") if kind == "future" else None,
                quote_currency=row["symbol"].split(":")[0].partition("/")[2][:8] or "USDT",
            )
            db.add(instrument)
            db.flush()
        key = (instrument.id, row["timeframe"], row["open_time"])
        if key in seen:
            continue
        exists = db.scalar(
            select(Candle).where(
                Candle.instrument_id == instrument.id,
                Candle.timeframe == row["timeframe"],
                Candle.open_time == row["open_time"],
            )
        )
        if exists:
            continue
        seen.add(key)
        db.add(
            Candle(
                instrument_id=instrument.id,
                timeframe=row["timeframe"],
                open_time=row["open_time"],
                open=open_,
                high=high,
                low=low,
                close=close,
                volume=Decimal(str(row["volume"])),
                complete=True,
            )
        )
        kept += 1
    return {"stored": kept, "issues": issues, "blocked": sorted(blocking)}
