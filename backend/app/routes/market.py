from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.adapters.market import CcxtMarket
from app.config import settings
from app.db import get_db
from app.models import Candle, Instrument, User
from app.routes.serialize import record
from app.schemas import CandleBatch, IngestInput
from app.schemas.views import CandleReport, MarketList
from app.services.audit import audit
from app.services.ingest import ingest
from app.services.market_data import quote, store_candles
from app.services.security import current_user, verified_user

router = APIRouter(tags=["Market"])


@router.post("/market/candles", response_model=CandleReport)
def load_candles(
    body: CandleBatch, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    rows = [row.model_dump(mode="python") for row in body.candles]
    report = store_candles(db, body.venue, body.kind, rows)
    audit(db, user.tenant_id, user.id, "market.candles", {"stored": report["stored"]})
    return report


@router.post("/market/ingest", response_model=CandleReport)
def pull_market(
    body: IngestInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    try:
        report = ingest(
            db, CcxtMarket(settings().exchange_id), body.symbol, body.timeframe, body.limit
        )
    except Exception as exc:
        raise HTTPException(503, f"Market ingest failed: {exc.__class__.__name__}") from exc
    audit(
        db,
        user.tenant_id,
        user.id,
        "market.ingest",
        {"symbol": body.symbol, "stored": report["stored"]},
    )
    return report


@router.get("/market/candles", response_model=MarketList)
def list_candles(symbol: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    complete = (Instrument.symbol == symbol, Candle.complete.is_(True))
    total = db.scalar(
        select(func.count(Candle.id))
        .join(Instrument, Instrument.id == Candle.instrument_id)
        .where(*complete)
    )
    rows = list(
        db.scalars(
            select(Candle)
            .join(Instrument, Instrument.id == Candle.instrument_id)
            .where(*complete)
            .order_by(Candle.open_time.desc())
            .limit(200)
        )
    )
    price, stamp, _age = quote(db, symbol)
    return {
        "price": str(price),
        "quoted_at": stamp,
        "total": int(total or 0),
        "candles": [
            record(row, "timeframe open_time open high low close volume complete") for row in rows
        ],
    }
