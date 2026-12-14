from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.client_id import client_order_id
from app.models.base import Base, now, uid

MODES = "('SIMULATION','PAPER','LIVE')"
ORDER_STATES = "('QUEUED','SUBMITTED','PARTIAL','FILLED','REJECTED','CANCELLED','EXPIRED')"


def _client_order_id(context) -> str:
    row = context.get_current_parameters()
    return client_order_id(row["tenant_id"], row["idempotency_key"])


class Profile(Base):
    __tablename__ = "investor_profiles"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), unique=True)
    country: Mapped[str] = mapped_column(String(2))
    answers: Mapped[dict] = mapped_column(JSON)
    tolerance_score: Mapped[int] = mapped_column(Integer)
    capacity_score: Mapped[int] = mapped_column(Integer)
    effective_score: Mapped[int] = mapped_column(Integer)
    policy_version: Mapped[str] = mapped_column(String(30), default="suitability-1")


class InvestorSuitability(Base):
    """Educational questionnaire kept beside the trading profile.

    Scores and caps live here. They do not feed eligibility, capital steps, or mode.
    """

    __tablename__ = "investor_suitability"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), unique=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    answers: Mapped[dict] = mapped_column(JSON)
    score: Mapped[int] = mapped_column(Integer)
    raw_profile: Mapped[str] = mapped_column(String(20))
    final_profile: Mapped[str] = mapped_column(String(20))
    locks: Mapped[list] = mapped_column(JSON)
    contradictions: Mapped[list] = mapped_column(JSON)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Account(Base):
    __tablename__ = "broker_accounts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        CheckConstraint("cash >= 0"),
        CheckConstraint(f"mode IN {MODES}"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), unique=True)
    broker: Mapped[str] = mapped_column(String(40), default="atlas-simulator")
    mode: Mapped[str] = mapped_column(String(20), default="SIMULATION")
    cash: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal("100000"))
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    killed: Mapped[bool] = mapped_column(Boolean, default=False)
    max_order: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal("5000"))
    max_exposure: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal("20000"))
    max_daily_loss: Mapped[Decimal | None] = mapped_column(Numeric(24, 8))
    max_drawdown: Mapped[Decimal | None] = mapped_column(Numeric(24, 8))
    max_orders_per_minute: Mapped[int | None] = mapped_column(Integer)
    price_band: Mapped[Decimal | None] = mapped_column(Numeric(24, 8))
    live_step: Mapped[int] = mapped_column(Integer, default=0)
    equity_peak: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal("100000"))
    day_pnl: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal(0))
    paper_cash: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal("100000"))
    live_cash: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal(0))
    pnl_day: Mapped[str | None] = mapped_column(String(10))
    max_symbol_exposure: Mapped[Decimal | None] = mapped_column(Numeric(24, 8))
    paper_currency: Mapped[str | None] = mapped_column(String(8))
    paper_baseline: Mapped[dict | None] = mapped_column(JSON)
    paper_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paper_reconcile_status: Mapped[str | None] = mapped_column(String(12))
    paper_reconcile_reasons: Mapped[list | None] = mapped_column(JSON)
    paper_reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    live_currency: Mapped[str | None] = mapped_column(String(8))
    live_baseline: Mapped[dict | None] = mapped_column(JSON)
    live_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    live_reconcile_status: Mapped[str | None] = mapped_column(String(12))
    live_reconcile_reasons: Mapped[list | None] = mapped_column(JSON)
    live_reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    live_step_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StrategyVersion(Base):
    __tablename__ = "strategy_versions"
    __table_args__ = (UniqueConstraint("name", "version"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    version: Mapped[str] = mapped_column(String(20))
    code_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(30))
    simulation_only: Mapped[bool] = mapped_column(Boolean, default=True)
    description: Mapped[str] = mapped_column(Text)
    family: Mapped[str] = mapped_column(String(40), default="trend")
    timeframe: Mapped[str] = mapped_column(String(8), default="1h")


class StrategySource(Base):
    __tablename__ = "strategy_sources"
    strategy_id: Mapped[str] = mapped_column(ForeignKey("strategy_versions.id"), primary_key=True)
    source: Mapped[str] = mapped_column(Text)


class Agent(Base):
    __tablename__ = "trading_agents"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "account_id"], ["broker_accounts.tenant_id", "broker_accounts.id"]
        ),
        CheckConstraint("capital > 0"),
        CheckConstraint(f"mode IN {MODES}"),
        CheckConstraint(
            "state IN ('DRAFT','CONFIGURED','READY','MONITORING','PAUSED','ERROR','SUSPENDED','ARCHIVED')"
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    account_id: Mapped[str] = mapped_column(String(36))
    strategy_id: Mapped[str] = mapped_column(ForeignKey("strategy_versions.id"))
    name: Mapped[str] = mapped_column(String(80))
    symbol: Mapped[str] = mapped_column(String(32))
    capital: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    state: Mapped[str] = mapped_column(String(20), default="CONFIGURED")
    mode: Mapped[str] = mapped_column(String(20), default="SIMULATION")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    stop_pct: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    target_pct: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    max_hold_bars: Mapped[int | None] = mapped_column(Integer)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key"),
        UniqueConstraint("tenant_id", "client_order_id"),
        ForeignKeyConstraint(
            ["tenant_id", "agent_id"], ["trading_agents.tenant_id", "trading_agents.id"]
        ),
        ForeignKeyConstraint(
            ["tenant_id", "account_id"], ["broker_accounts.tenant_id", "broker_accounts.id"]
        ),
        CheckConstraint("quantity > 0 AND price > 0"),
        CheckConstraint(f"mode IN {MODES}"),
        CheckConstraint("side IN ('BUY','SELL')"),
        CheckConstraint(f"state IN {ORDER_STATES}"),
        CheckConstraint("purpose IN ('STRATEGY','FLATTEN','EXIT')"),
        CheckConstraint(
            "priced_by IN ('market','owner')",
            name="orders_priced_by_check",
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    account_id: Mapped[str] = mapped_column(String(36), index=True)
    agent_id: Mapped[str] = mapped_column(String(36))
    idempotency_key: Mapped[str] = mapped_column(String(80))
    request_hash: Mapped[str] = mapped_column(String(64))
    symbol: Mapped[str] = mapped_column(String(32))
    side: Mapped[str] = mapped_column(String(4), default="BUY")
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    price: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    state: Mapped[str] = mapped_column(String(20), default="QUEUED", index=True)
    mode: Mapped[str] = mapped_column(String(20), default="SIMULATION")
    correlation_id: Mapped[str] = mapped_column(String(36), default=uid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    fee: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal(0))
    filled_quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal(0))
    slippage_bps: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=Decimal(0))
    client_order_id: Mapped[str] = mapped_column(String(36), default=_client_order_id)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    broker_fees: Mapped[dict | None] = mapped_column(JSON)
    purpose: Mapped[str] = mapped_column(String(12), default="STRATEGY")
    priced_by: Mapped[str] = mapped_column(String(8), default="market")
    reasons: Mapped[list | None] = mapped_column(JSON)
    reason_detail: Mapped[str | None] = mapped_column(String(300))


class Execution(Base):
    __tablename__ = "executions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    price: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Position(Base):
    """One row per agent, symbol and book: a LIVE position never mixes with a PAPER one."""

    __tablename__ = "positions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "agent_id", "symbol", "mode"),
        CheckConstraint(f"mode IN {MODES}"),
        ForeignKeyConstraint(
            ["tenant_id", "agent_id"], ["trading_agents.tenant_id", "trading_agents.id"]
        ),
        ForeignKeyConstraint(
            ["tenant_id", "account_id"], ["broker_accounts.tenant_id", "broker_accounts.id"]
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    account_id: Mapped[str] = mapped_column(String(36), index=True)
    agent_id: Mapped[str] = mapped_column(String(36))
    symbol: Mapped[str] = mapped_column(String(32))
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal(0))
    cost: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal(0))
    realized: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal(0))
    mode: Mapped[str] = mapped_column(String(20), default="SIMULATION")


class RiskDecision(Base):
    __tablename__ = "risk_decisions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    agent_id: Mapped[str] = mapped_column(ForeignKey("trading_agents.id"))
    approved: Mapped[bool] = mapped_column(Boolean)
    reasons: Mapped[list] = mapped_column(JSON)
    stage: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
