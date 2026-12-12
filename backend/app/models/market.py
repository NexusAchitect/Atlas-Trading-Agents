from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, uid


class Instrument(Base):
    __tablename__ = "instruments"
    __table_args__ = (UniqueConstraint("venue", "symbol"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    venue: Mapped[str] = mapped_column(String(40))
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="spot")
    tick: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    lot: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    min_notional: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    maker_fee: Mapped[Decimal] = mapped_column(Numeric(12, 8), default=Decimal(0))
    taker_fee: Mapped[Decimal] = mapped_column(Numeric(12, 8), default=Decimal(0))
    quote_currency: Mapped[str] = mapped_column(String(8), default="USDT")
    margin_rate: Mapped[Decimal | None] = mapped_column(Numeric(12, 8))


class Candle(Base):
    __tablename__ = "candles"
    __table_args__ = (UniqueConstraint("instrument_id", "timeframe", "open_time"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    instrument_id: Mapped[str] = mapped_column(ForeignKey("instruments.id"), index=True)
    timeframe: Mapped[str] = mapped_column(String(8))
    open_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    open: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    high: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    low: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    close: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    volume: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    complete: Mapped[bool] = mapped_column(Boolean, default=True)
