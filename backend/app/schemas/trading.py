from typing import Literal

from pydantic import Field

from app.schemas.common import Contract, Money


class ProfileInput(Contract):
    country: Literal["BR", "US", "DE", "FR", "PT", "GB"]
    experience: int = Field(ge=0, le=4)
    knowledge: int = Field(ge=0, le=4)
    tolerance: int = Field(ge=0, le=4)
    loss_capacity: int = Field(ge=0, le=4)
    horizon: int = Field(ge=0, le=4)
    liquidity_need: int = Field(ge=0, le=4)
    capital: Money
    objective: Literal["preservation", "income", "growth"]
    leverage_experience: int = Field(ge=0, le=4)
    derivatives_knowledge: int = Field(ge=0, le=4)
    preference: Literal["swing", "position", "trend"]


class AgentInput(Contract):
    name: str = Field(min_length=2, max_length=80)
    strategy_id: str
    symbol: str = Field(default="SYNTH-ETF", min_length=2, max_length=32)
    capital: Money
    mode: Literal["SIMULATION"] = "SIMULATION"
    stop_pct: Money | None = None
    target_pct: Money | None = None
    max_hold_bars: int | None = Field(default=None, ge=1, le=10000)


class AgentUpdate(Contract):
    stop_pct: Money | None = None
    target_pct: Money | None = None
    max_hold_bars: int | None = Field(default=None, ge=1, le=10000)


class Transition(Contract):
    state: Literal["READY", "MONITORING", "PAUSED", "ARCHIVED"]


class OrderInput(Contract):
    agent_id: str
    quantity: Money
    idempotency_key: str = Field(min_length=8, max_length=80)
    side: Literal["BUY", "SELL"] = "BUY"
    price: Money | None = None


class KillInput(Contract):
    confirm: Literal["SUSPEND_NEW_ORDERS"]
    cancel_pending: bool = True
    close_positions: bool = False


class ResumeInput(Contract):
    confirm: Literal["RESUME_ORDERS"]


class RiskInput(Contract):
    max_order: Money
    max_exposure: Money
    max_daily_loss: Money | None = None
    max_drawdown: Money | None = None
    max_orders_per_minute: int | None = Field(default=None, ge=1, le=1000)
    price_band: Money | None = None
    max_symbol_exposure: Money | None = None
