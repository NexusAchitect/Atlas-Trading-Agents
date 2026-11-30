import hashlib
import inspect
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import strategy
from app.domain.risk import RiskContext, evaluate
from app.domain.suitability import assess
from app.models import (
    Account,
    Agent,
    Execution,
    Order,
    Position,
    Profile,
    RiskDecision,
    StrategyVersion,
    now,
)
from app.schemas import ProfileInput
from app.services.audit import audit

SYNTHETIC_PRICE = Decimal("100.00000000")


def seed(db: Session) -> None:
    if db.get(StrategyVersion, strategy.STRATEGY_ID) is None:
        db.add(
            StrategyVersion(
                id=strategy.STRATEGY_ID,
                name="Synthetic trend research fixture",
                version="1.0.0",
                code_hash=hashlib.sha256(inspect.getsource(strategy.signal).encode()).hexdigest(),
                status="SIMULATION_ONLY",
                simulation_only=True,
                description="Synthetic demo only. No backtest, audit or live approval claimed.",
            )
        )
        db.commit()


def lock_account(db: Session, tenant: str) -> Account:
    account = db.scalar(select(Account).where(Account.tenant_id == tenant).with_for_update())
    if account is None:
        raise HTTPException(404, "Account not found")
    return account


def owned_agent(db: Session, tenant: str, agent_id: str) -> Agent:
    agent = db.scalar(select(Agent).where(Agent.id == agent_id, Agent.tenant_id == tenant))
    if agent is None:
        raise HTTPException(404, "Agent not found")
    return agent


def risk_check(
    db: Session,
    account: Account,
    agent: Agent,
    quantity: Decimal,
    stage: str,
    excluding: str | None = None,
) -> list[str]:
    queued = list(
        db.scalars(
            select(Order).where(
                Order.account_id == account.id,
                Order.tenant_id == account.tenant_id,
                Order.state == "QUEUED",
            )
        )
    )
    queued = [order for order in queued if order.id != excluding]
    positions = list(
        db.scalars(
            select(Position).where(
                Position.account_id == account.id, Position.tenant_id == account.tenant_id
            )
        )
    )
    reserved = sum((o.quantity * o.price for o in queued), Decimal(0))
    agent_used = sum((p.cost for p in positions if p.agent_id == agent.id), Decimal(0))
    agent_used += sum((o.quantity * o.price for o in queued if o.agent_id == agent.id), Decimal(0))
    version = db.get(StrategyVersion, agent.strategy_id)
    profile = db.scalar(select(Profile).where(Profile.tenant_id == account.tenant_id))
    eligible = bool(profile and assess(ProfileInput(**profile.answers))["eligible"])
    timestamp = now()
    reasons = evaluate(
        RiskContext(
            quantity=quantity,
            price=SYNTHETIC_PRICE,
            cash=account.cash,
            reserved=reserved,
            exposure=sum((p.cost for p in positions), Decimal(0)),
            agent_exposure=agent_used,
            agent_capital=agent.capital,
            max_order=account.max_order,
            max_exposure=account.max_exposure,
            killed=account.killed,
            monitoring=agent.state == "MONITORING",
            strategy_available=bool(version and version.status == "SIMULATION_ONLY"),
            eligible=eligible,
            quote_time=timestamp,
            now=timestamp,
        )
    )
    db.add(
        RiskDecision(
            tenant_id=agent.tenant_id,
            agent_id=agent.id,
            approved=not reasons,
            reasons=reasons,
            stage=stage,
        )
    )
    return reasons


def process_order(db: Session, order_id: str, tenant: str) -> bool:
    account = lock_account(db, tenant)
    order = db.scalar(
        select(Order).where(Order.id == order_id, Order.tenant_id == tenant).with_for_update()
    )
    if order is None or order.state != "QUEUED":
        return False
    agent = owned_agent(db, tenant, order.agent_id)
    reasons = risk_check(db, account, agent, order.quantity, "DISPATCH", order.id)
    if reasons:
        order.state = "REJECTED"
        audit(db, tenant, "worker", "order.rejected", {"order_id": order.id, "reasons": reasons})
        return True
    account.cash -= order.quantity * order.price
    position = db.scalar(
        select(Position).where(
            Position.tenant_id == tenant,
            Position.agent_id == agent.id,
            Position.symbol == order.symbol,
        )
    )
    if position is None:
        position = Position(
            tenant_id=tenant,
            account_id=account.id,
            agent_id=agent.id,
            symbol=order.symbol,
            quantity=Decimal(0),
            cost=Decimal(0),
        )
        db.add(position)
    position.quantity += order.quantity
    position.cost += order.quantity * order.price
    db.add(
        Execution(tenant_id=tenant, order_id=order.id, quantity=order.quantity, price=order.price)
    )
    order.state = "FILLED"
    audit(
        db,
        tenant,
        "worker",
        "order.filled",
        {"order_id": order.id, "quantity": str(order.quantity), "synthetic": True},
    )
    return True
