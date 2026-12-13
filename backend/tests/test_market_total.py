from datetime import UTC, datetime, timedelta
from decimal import Decimal

from conftest import signup
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Candle, Instrument
from app.services.market_data import store_candles

SYMBOL = "BTC/USDT"
COUNT = 230


def test_candle_list_reports_the_real_total_and_keeps_the_latest_two_hundred(client):
    signup(client, "coverage@example.com")
    start = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(
        hours=COUNT + 3
    )
    first = {
        "symbol": SYMBOL,
        "timeframe": "1h",
        "open_time": start,
        "open": "100",
        "high": "100",
        "low": "100",
        "close": "100",
        "volume": "1",
    }
    with SessionLocal.begin() as db:
        assert store_candles(db, "binance", "spot", [first])["stored"] == 1
        instrument = db.scalar(select(Instrument.id).where(Instrument.symbol == SYMBOL))
        for index in range(1, COUNT):
            price = Decimal(100)
            db.add(
                Candle(
                    instrument_id=instrument,
                    timeframe="1h",
                    open_time=start + timedelta(hours=index),
                    open=price,
                    high=price,
                    low=price,
                    close=price,
                    volume=Decimal(1),
                    complete=True,
                )
            )
        db.add(
            Candle(
                instrument_id=instrument,
                timeframe="1h",
                open_time=start + timedelta(hours=COUNT + 1),
                open=Decimal(100),
                high=Decimal(100),
                low=Decimal(100),
                close=Decimal(100),
                volume=Decimal(1),
                complete=False,
            )
        )
        assert (
            store_candles(
                db,
                "binance",
                "spot",
                [
                    {
                        "symbol": "ETH/USDT",
                        "timeframe": "1h",
                        "open_time": start,
                        "open": "100",
                        "high": "100",
                        "low": "100",
                        "close": "100",
                        "volume": "1",
                    }
                ],
            )["stored"]
            == 1
        )

    listed = client.get("/api/market/candles", params={"symbol": SYMBOL})
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] == COUNT
    assert len(body["candles"]) == 200
    times = sorted(datetime.fromisoformat(row["open_time"]) for row in body["candles"])
    assert times[0] == start + timedelta(hours=COUNT - 200)
    assert times[-1] == start + timedelta(hours=COUNT - 1)
    assert all(row["complete"] for row in body["candles"])
