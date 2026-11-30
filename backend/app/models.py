import uuid
from datetime import UTC, datetime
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

from app.db import Base


def uid() -> str:
    return str(uuid.uuid4())


def now() -> datetime:
    return datetime.now(UTC)


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(100))
    audit_sequence: Mapped[int] = mapped_column(Integer, default=0)
    audit_head: Mapped[str] = mapped_column(String(64), default="0" * 64)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_secret: Mapped[str | None] = mapped_column(Text)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_last_step: Mapped[int] = mapped_column(Integer, default=-1)
    role: Mapped[str] = mapped_column(String(20), default="owner")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AuthSession(Base):
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    csrf: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AuthToken(Base):
    __tablename__ = "auth_tokens"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    purpose: Mapped[str] = mapped_column(String(20))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class RateLimit(Base):
    __tablename__ = "rate_limits"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)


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


class Account(Base):
    __tablename__ = "broker_accounts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        CheckConstraint("cash >= 0"),
        CheckConstraint("mode = 'SIMULATION'"),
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


class Agent(Base):
    __tablename__ = "trading_agents"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "account_id"], ["broker_accounts.tenant_id", "broker_accounts.id"]
        ),
        CheckConstraint("capital > 0"),
        CheckConstraint("mode = 'SIMULATION'"),
        CheckConstraint(
            "state IN ('DRAFT','CONFIGURED','READY','MONITORING','PAUSED','ERROR','SUSPENDED','ARCHIVED')"
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    account_id: Mapped[str] = mapped_column(String(36))
    strategy_id: Mapped[str] = mapped_column(ForeignKey("strategy_versions.id"))
    name: Mapped[str] = mapped_column(String(80))
    symbol: Mapped[str] = mapped_column(String(16))
    capital: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    state: Mapped[str] = mapped_column(String(20), default="CONFIGURED")
    mode: Mapped[str] = mapped_column(String(20), default="SIMULATION")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["tenant_id", "agent_id"], ["trading_agents.tenant_id", "trading_agents.id"]
        ),
        ForeignKeyConstraint(
            ["tenant_id", "account_id"], ["broker_accounts.tenant_id", "broker_accounts.id"]
        ),
        CheckConstraint("quantity > 0 AND price > 0"),
        CheckConstraint("mode = 'SIMULATION'"),
        CheckConstraint("side = 'BUY'"),
        CheckConstraint("state IN ('QUEUED','FILLED','REJECTED','CANCELLED')"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    account_id: Mapped[str] = mapped_column(String(36), index=True)
    agent_id: Mapped[str] = mapped_column(String(36))
    idempotency_key: Mapped[str] = mapped_column(String(80))
    request_hash: Mapped[str] = mapped_column(String(64))
    symbol: Mapped[str] = mapped_column(String(16))
    side: Mapped[str] = mapped_column(String(4), default="BUY")
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    price: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    state: Mapped[str] = mapped_column(String(20), default="QUEUED", index=True)
    mode: Mapped[str] = mapped_column(String(20), default="SIMULATION")
    correlation_id: Mapped[str] = mapped_column(String(36), default=uid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Execution(Base):
    __tablename__ = "executions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), unique=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    price: Mapped[Decimal] = mapped_column(Numeric(24, 8))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Position(Base):
    __tablename__ = "positions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "agent_id", "symbol"),
        ForeignKeyConstraint(
            ["tenant_id", "agent_id"], ["trading_agents.tenant_id", "trading_agents.id"]
        ),
        ForeignKeyConstraint(
            ["tenant_id", "account_id"], ["broker_accounts.tenant_id", "broker_accounts.id"]
        ),
        CheckConstraint("quantity >= 0"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    account_id: Mapped[str] = mapped_column(String(36), index=True)
    agent_id: Mapped[str] = mapped_column(String(36))
    symbol: Mapped[str] = mapped_column(String(16))
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal(0))
    cost: Mapped[Decimal] = mapped_column(Numeric(24, 8), default=Decimal(0))


class RiskDecision(Base):
    __tablename__ = "risk_decisions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    agent_id: Mapped[str] = mapped_column(ForeignKey("trading_agents.id"))
    approved: Mapped[bool] = mapped_column(Boolean)
    reasons: Mapped[list] = mapped_column(JSON)
    stage: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (UniqueConstraint("tenant_id", "sequence"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    actor_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(80))
    payload: Mapped[dict] = mapped_column(JSON)
    previous_hash: Mapped[str] = mapped_column(String(64))
    event_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
