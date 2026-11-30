from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

Money = Annotated[Decimal, Field(gt=0, max_digits=20, decimal_places=8, allow_inf_nan=False)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Register(Contract):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    name: str = Field(min_length=2, max_length=80)


class Login(Contract):
    email: EmailStr
    password: str = Field(max_length=128)
    otp: str | None = Field(default=None, pattern=r"^\d{6}$")


class TokenInput(Contract):
    token: str = Field(min_length=20, max_length=128)


class Forgot(Contract):
    email: EmailStr


class Reset(TokenInput):
    password: str = Field(min_length=12, max_length=128)


class StepUp(Contract):
    password: str = Field(max_length=128)


class OTPInput(Contract):
    otp: str = Field(pattern=r"^\d{6}$")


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
    symbol: Literal["SYNTH-ETF"] = "SYNTH-ETF"
    capital: Money
    mode: Literal["SIMULATION"] = "SIMULATION"


class Transition(Contract):
    state: Literal["READY", "MONITORING", "PAUSED", "ARCHIVED"]


class OrderInput(Contract):
    agent_id: str
    quantity: Money
    idempotency_key: str = Field(min_length=8, max_length=80)


class KillInput(Contract):
    confirm: Literal["SUSPEND_NEW_ORDERS"]
    cancel_pending: bool = True


class RiskInput(Contract):
    max_order: Money
    max_exposure: Money
