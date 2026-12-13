from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, now, uid


class Experiment(Base):
    __tablename__ = "experiments"
    __table_args__ = (UniqueConstraint("tenant_id", "hypothesis_fp"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    hypothesis: Mapped[str] = mapped_column(Text)
    hypothesis_fp: Mapped[str] = mapped_column(String(64))
    change_note: Mapped[str] = mapped_column(Text, default="")
    code: Mapped[str] = mapped_column(Text)
    code_hash: Mapped[str] = mapped_column(String(64))
    params: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20))
    origin: Mapped[str] = mapped_column(String(16), default="human")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    strategy_id: Mapped[str | None] = mapped_column(ForeignKey("strategy_versions.id"), index=True)


class Lesson(Base):
    __tablename__ = "lessons"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    kind: Mapped[str] = mapped_column(String(12))
    context: Mapped[dict] = mapped_column(JSON)
    summary: Mapped[str] = mapped_column(Text)
    cause: Mapped[str] = mapped_column(Text)
    rule: Mapped[str] = mapped_column(Text)
    hypothesis_hash: Mapped[str] = mapped_column(String(64), default="", index=True)
    evidence_id: Mapped[str] = mapped_column(String(64), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    origin: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Approval(Base):
    """A decision about one strategy. `status` is PENDING while a step proposal waits for the
    owner, CONFIRMED once a person decided in favour, DECLINED when the owner refused it,
    REVOKED when a retreat or a later rejection withdrew it, VOID when it lost its ground."""

    __tablename__ = "approvals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    strategy_id: Mapped[str] = mapped_column(ForeignKey("strategy_versions.id"))
    actor_id: Mapped[str] = mapped_column(String(36))
    decision: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    status: Mapped[str] = mapped_column(String(12), default="CONFIRMED")
    step: Mapped[int | None] = mapped_column(Integer)
    evidence: Mapped[dict | None] = mapped_column(JSON)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[str | None] = mapped_column(String(36))


class SignalEmission(Base):
    __tablename__ = "signal_emissions"
    __table_args__ = (UniqueConstraint("agent_id", "bar_time", "side"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    agent_id: Mapped[str] = mapped_column(ForeignKey("trading_agents.id"))
    bar_time: Mapped[str] = mapped_column(String(40))
    side: Mapped[str] = mapped_column(String(4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class LlmSpend(Base):
    __tablename__ = "llm_spend"
    __table_args__ = (UniqueConstraint("tenant_id", "day"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    day: Mapped[str] = mapped_column(String(10))
    usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(0))
    calls: Mapped[int] = mapped_column(Integer, default=0)


class BrokerCredential(Base):
    __tablename__ = "broker_credentials"
    __table_args__ = (UniqueConstraint("tenant_id", "venue", "mode"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    venue: Mapped[str] = mapped_column(String(40))
    mode: Mapped[str] = mapped_column(String(20))
    key_cipher: Mapped[str] = mapped_column(Text)
    secret_cipher: Mapped[str] = mapped_column(Text)
    withdraw_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
