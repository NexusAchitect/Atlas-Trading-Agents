from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field

from app.schemas.common import Contract, Money


class CandleInput(Contract):
    symbol: str = Field(min_length=2, max_length=32)
    timeframe: Literal["15m", "1h", "4h", "1d"]
    open_time: datetime
    open: Money
    high: Money
    low: Money
    close: Money
    volume: Decimal = Field(ge=0, max_digits=24, decimal_places=8)
    complete: bool = True


class CandleBatch(Contract):
    venue: str = Field(default="binance", max_length=40)
    kind: Literal["spot", "future"] = "spot"
    candles: list[CandleInput] = Field(min_length=1, max_length=2000)


class IngestInput(Contract):
    symbol: str = Field(min_length=2, max_length=32)
    timeframe: Literal["15m", "1h", "4h", "1d"] = "1h"
    limit: int = Field(default=500, ge=10, le=1500)


class ResearchInput(Contract):
    context: dict = Field(default_factory=dict)
    change_note: str = Field(default="", max_length=500)
    hypothesis: str | None = Field(default=None, max_length=2000)
    code: str | None = Field(default=None, max_length=20000)


class LessonInput(Contract):
    kind: Literal["guidance", "lock"]
    summary: str = Field(min_length=2, max_length=500)
    cause: str = Field(min_length=2, max_length=500)
    rule: str = Field(min_length=1, max_length=500)
    context: dict = Field(default_factory=dict)
    origin: str = Field(default="human", max_length=16)


class LessonUpdate(Contract):
    active: bool | None = None
    kind: Literal["guidance", "lock"] | None = None
    summary: str | None = Field(default=None, max_length=500)
    cause: str | None = Field(default=None, max_length=500)
    rule: str | None = Field(default=None, max_length=500)
    context: dict | None = None


class CredentialInput(Contract):
    venue: Literal["binance", "alpaca", "ibkr", "mt5"]
    mode: Literal["PAPER", "LIVE"]
    api_key: str = Field(min_length=4, max_length=200)
    api_secret: str = Field(min_length=4, max_length=200)


class ModeInput(Contract):
    mode: Literal["PAPER", "LIVE"]
    confirm: Literal["ENABLE_PAPER", "ENABLE_LIVE"]


class ApprovalInput(Contract):
    strategy_id: str
    confirm: Literal["APPROVE_LIVE", "REJECT_LIVE"]


class AllocationInput(Contract):
    weights: dict[str, Decimal]
    max_correlation: Decimal = Field(default=Decimal("0.8"), ge=0, le=1)
