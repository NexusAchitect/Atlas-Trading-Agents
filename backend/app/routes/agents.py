from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.domain.suitability import assess
from app.models import (
    Agent,
    BrokerCredential,
    Order,
    Position,
    Profile,
    StrategyVersion,
    User,
)
from app.routes.serialize import record
from app.schemas import AgentInput, AgentUpdate, ModeInput, ProfileInput, Transition
from app.schemas.views import AgentRow, ModeView
from app.services.audit import audit
from app.services.lifecycle import live_approval, live_blockers
from app.services.security import current_user, verified_user
from app.services.signals import notional_cap
from app.services.trading import EXECUTABLE, lock_account, owned_agent

router = APIRouter(tags=["Agents"])

TRANSITIONS = {
    "CONFIGURED": {"READY", "ARCHIVED"},
    "READY": {"MONITORING", "PAUSED", "ARCHIVED"},
    "MONITORING": {"PAUSED"},
    "PAUSED": {"READY", "ARCHIVED"},
    "SUSPENDED": {"PAUSED"},
    "ERROR": {"PAUSED"},
    "ARCHIVED": set(),
    "DRAFT": set(),
}


@router.get("/agents", response_model=list[AgentRow], response_model_exclude_unset=True)
def agents(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [
        record(a, "id name symbol capital state mode strategy_id created_at")
        for a in db.scalars(
            select(Agent).where(Agent.tenant_id == user.tenant_id).order_by(Agent.created_at.desc())
        )
    ]


@router.post("/agents", status_code=201, response_model=AgentRow, response_model_exclude_unset=True)
def create_agent(
    body: AgentInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    account = lock_account(db, user.tenant_id)
    profile = db.scalar(select(Profile).where(Profile.tenant_id == user.tenant_id))
    if not profile or not assess(ProfileInput(**profile.answers))["eligible"]:
        raise HTTPException(403, "Investor profile does not permit this product")
    version = db.get(StrategyVersion, body.strategy_id)
    if not version or version.status not in EXECUTABLE:
        raise HTTPException(422, "Unavailable strategy version")
    allocated = sum(
        db.scalars(
            select(Agent.capital).where(
                Agent.tenant_id == user.tenant_id, Agent.state != "ARCHIVED"
            )
        ),
        Decimal(0),
    )
    if allocated + body.capital > account.max_exposure or allocated + body.capital > Decimal(
        100000
    ):
        raise HTTPException(422, "Allocations exceed account exposure limit")
    agent = Agent(tenant_id=user.tenant_id, account_id=account.id, **body.model_dump())
    db.add(agent)
    db.flush()
    audit(
        db, user.tenant_id, user.id, "agent.created", {"agent_id": agent.id, "mode": "SIMULATION"}
    )
    return record(agent, "id name state mode capital")


@router.put("/agents/{agent_id}", response_model=AgentRow, response_model_exclude_unset=True)
def update_agent(
    agent_id: str,
    body: AgentUpdate,
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
):
    agent = owned_agent(db, user.tenant_id, agent_id)
    for field in ("stop_pct", "target_pct", "max_hold_bars"):
        if field in body.model_fields_set:
            setattr(agent, field, getattr(body, field))
    audit(db, user.tenant_id, user.id, "agent.updated", {"agent_id": agent.id})
    return record(agent, "id stop_pct target_pct max_hold_bars")


@router.post("/agents/{agent_id}/state", response_model=AgentRow, response_model_exclude_unset=True)
def transition(
    agent_id: str,
    body: Transition,
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
):
    account = lock_account(db, user.tenant_id)
    agent = owned_agent(db, user.tenant_id, agent_id)
    if body.state not in TRANSITIONS[agent.state]:
        raise HTTPException(409, "Invalid state transition")
    if body.state in {"READY", "MONITORING"}:
        profile = db.scalar(select(Profile).where(Profile.tenant_id == user.tenant_id))
        version = db.get(StrategyVersion, agent.strategy_id)
        if (
            account.killed
            or not profile
            or not assess(ProfileInput(**profile.answers))["eligible"]
            or not version
            or version.status not in EXECUTABLE
        ):
            raise HTTPException(409, "Readiness checks failed")
    if body.state == "ARCHIVED":
        position = db.scalar(
            select(Position).where(
                Position.tenant_id == user.tenant_id,
                Position.agent_id == agent.id,
                Position.quantity > 0,
            )
        )
        pending = db.scalar(
            select(Order).where(
                Order.tenant_id == user.tenant_id,
                Order.agent_id == agent.id,
                Order.state == "QUEUED",
            )
        )
        if position or pending:
            raise HTTPException(409, "Agent has positions or queued orders")
    old, agent.state = agent.state, body.state
    audit(
        db,
        user.tenant_id,
        user.id,
        "agent.transition",
        {"agent_id": agent.id, "from": old, "to": agent.state},
    )
    return record(agent, "id state")


@router.post("/agents/{agent_id}/mode", response_model=ModeView)
def set_mode(
    agent_id: str,
    body: ModeInput,
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
):
    agent = owned_agent(db, user.tenant_id, agent_id)
    if body.mode == "PAPER" and body.confirm != "ENABLE_PAPER":
        raise HTTPException(422, "Confirmation does not match")
    if body.mode == "LIVE":
        if body.confirm != "ENABLE_LIVE":
            raise HTTPException(422, "Confirmation does not match")
        blockers = [
            item
            for item in live_blockers(db, user.tenant_id, agent.strategy_id)
            if item != "HUMAN_APPROVAL"
        ]
        if live_approval(db, user.tenant_id, agent.strategy_id) is None:
            blockers.append("HUMAN_APPROVAL")
        if blockers:
            raise HTTPException(409, ",".join(blockers))
        cap = notional_cap(lock_account(db, user.tenant_id).live_step)
        others = sum(
            db.scalars(
                select(Agent.capital).where(
                    Agent.tenant_id == user.tenant_id,
                    Agent.mode == "LIVE",
                    Agent.state != "ARCHIVED",
                    Agent.id != agent.id,
                )
            ),
            Decimal(0),
        )
        if agent.capital + others > cap:
            raise HTTPException(422, "Capital is above the current live step")
    else:
        credential = db.scalar(
            select(BrokerCredential).where(
                BrokerCredential.tenant_id == user.tenant_id, BrokerCredential.mode == "PAPER"
            )
        )
        if credential is None:
            raise HTTPException(409, "Paper credentials are required")
    agent.mode = body.mode
    audit(db, user.tenant_id, user.id, "agent.mode", {"agent_id": agent.id, "mode": body.mode})
    return {"id": agent.id, "mode": agent.mode}
