import hashlib
import json
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.domain.suitability import assess
from app.models import (
    Account,
    Agent,
    AuditEvent,
    Order,
    Organization,
    Position,
    Profile,
    RiskDecision,
    StrategyVersion,
    User,
)
from app.schemas import AgentInput, KillInput, OrderInput, ProfileInput, RiskInput, Transition
from app.services.audit import audit, verify_chain
from app.services.security import current_user, verified_user
from app.services.trading import SYNTHETIC_PRICE, lock_account, owned_agent, risk_check

router = APIRouter(tags=["Trading foundation"])


def record(obj, fields: str) -> dict:
    return {field: getattr(obj, field) for field in fields.split()}


@router.get("/catalog")
def catalog(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [
        record(s, "id name version code_hash status simulation_only description")
        for s in db.scalars(select(StrategyVersion))
    ]


@router.get("/brokers")
def brokers(user: User = Depends(current_user)):
    return [
        {
            "id": "atlas-simulator",
            "status": "SIMULATED",
            "modes": ["SIMULATION"],
            "capabilities": ["accounts", "balances", "positions", "orders", "atomic_fill"],
        },
        *[
            {"id": name, "status": "EXTERNAL_DEPENDENCY", "modes": [], "capabilities": []}
            for name in [
                "Brazilian partner (not supplied)",
                "Interactive Brokers",
                "Alpaca",
                "cTrader",
                "MetaTrader 5",
            ]
        ],
    ]


@router.put("/profile")
def put_profile(
    body: ProfileInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    lock_account(db, user.tenant_id)
    result = assess(body)
    profile = db.scalar(select(Profile).where(Profile.tenant_id == user.tenant_id))
    if profile is None:
        profile = Profile(tenant_id=user.tenant_id)
        db.add(profile)
    profile.country, profile.answers = body.country, body.model_dump(mode="json")
    for key in ("tolerance_score", "capacity_score", "effective_score"):
        setattr(profile, key, result[key])
    if not result["eligible"]:
        for agent in db.scalars(
            select(Agent).where(Agent.tenant_id == user.tenant_id, Agent.state == "MONITORING")
        ):
            agent.state = "SUSPENDED"
    audit(
        db,
        user.tenant_id,
        user.id,
        "profile.updated",
        {"policy": result["policy_version"], "eligible": result["eligible"]},
    )
    return result


@router.get("/profile")
def get_profile(user: User = Depends(current_user), db: Session = Depends(get_db)):
    profile = db.scalar(select(Profile).where(Profile.tenant_id == user.tenant_id))
    return (
        {"answers": profile.answers, "result": assess(ProfileInput(**profile.answers))}
        if profile
        else None
    )


@router.get("/agents")
def agents(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [
        record(a, "id name symbol capital state mode strategy_id created_at")
        for a in db.scalars(
            select(Agent).where(Agent.tenant_id == user.tenant_id).order_by(Agent.created_at.desc())
        )
    ]


@router.post("/agents", status_code=201)
def create_agent(
    body: AgentInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    account = lock_account(db, user.tenant_id)
    profile = db.scalar(select(Profile).where(Profile.tenant_id == user.tenant_id))
    if not profile or not assess(ProfileInput(**profile.answers))["eligible"]:
        raise HTTPException(403, "Investor profile does not permit this product")
    version = db.get(StrategyVersion, body.strategy_id)
    if not version or version.status != "SIMULATION_ONLY":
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


@router.post("/agents/{agent_id}/state")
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
            or version.status != "SIMULATION_ONLY"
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


@router.post("/orders")
def place_order(
    body: OrderInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    account = lock_account(db, user.tenant_id)
    fingerprint = hashlib.sha256(
        json.dumps(
            {"agent_id": body.agent_id, "quantity": str(body.quantity.normalize())}, sort_keys=True
        ).encode()
    ).hexdigest()
    existing = db.scalar(
        select(Order).where(
            Order.tenant_id == user.tenant_id, Order.idempotency_key == body.idempotency_key
        )
    )
    if existing:
        if existing.request_hash != fingerprint:
            raise HTTPException(409, "Idempotency key reused for different request")
        return record(existing, "id state mode quantity price correlation_id")
    agent = owned_agent(db, user.tenant_id, body.agent_id)
    reasons = risk_check(db, account, agent, body.quantity, "SUBMISSION")
    if reasons:
        audit(
            db, user.tenant_id, user.id, "risk.denied", {"agent_id": agent.id, "reasons": reasons}
        )
        return {"accepted": False, "reasons": reasons}
    order = Order(
        tenant_id=user.tenant_id,
        account_id=account.id,
        agent_id=agent.id,
        idempotency_key=body.idempotency_key,
        request_hash=fingerprint,
        symbol=agent.symbol,
        quantity=body.quantity,
        price=SYNTHETIC_PRICE,
    )
    db.add(order)
    db.flush()
    audit(
        db,
        user.tenant_id,
        user.id,
        "order.queued",
        {"order_id": order.id, "correlation_id": order.correlation_id},
    )
    return record(order, "id state mode quantity price correlation_id")


@router.post("/risk/kill")
def kill(body: KillInput, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    account = lock_account(db, user.tenant_id)
    account.killed = True
    for agent in db.scalars(
        select(Agent).where(Agent.tenant_id == user.tenant_id, Agent.state == "MONITORING")
    ):
        agent.state = "SUSPENDED"
    if body.cancel_pending:
        for order in db.scalars(
            select(Order).where(Order.tenant_id == user.tenant_id, Order.state == "QUEUED")
        ):
            order.state = "CANCELLED"
    audit(
        db,
        user.tenant_id,
        user.id,
        "kill.activated",
        {"cancel_pending": body.cancel_pending, "close_positions": False},
    )
    return {"killed": True, "positions_closed": False}


@router.put("/risk/policy")
def update_risk(
    body: RiskInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    account = lock_account(db, user.tenant_id)
    if body.max_order > body.max_exposure or body.max_exposure > Decimal(100000):
        raise HTTPException(422, "Invalid simulation limits")
    account.max_order, account.max_exposure = body.max_order, body.max_exposure
    audit(db, user.tenant_id, user.id, "risk.policy.updated", body.model_dump(mode="json"))
    return body


@router.get("/dashboard")
def dashboard(user: User = Depends(current_user), db: Session = Depends(get_db)):
    account = db.execute(select(Account).where(Account.tenant_id == user.tenant_id)).scalar_one()
    positions = list(db.scalars(select(Position).where(Position.tenant_id == user.tenant_id)))
    orders = list(
        db.scalars(
            select(Order)
            .where(Order.tenant_id == user.tenant_id)
            .order_by(Order.created_at.desc())
            .limit(100)
        )
    )
    exposure = sum((p.cost for p in positions), Decimal(0))
    return {
        "account": record(account, "id broker mode cash currency killed max_order max_exposure"),
        "exposure": exposure,
        "equity": account.cash + exposure,
        "live_enabled": False,
        "market_data": {
            "source": "SYNTHETIC_CONSTANT",
            "symbol": "SYNTH-ETF",
            "price": SYNTHETIC_PRICE,
        },
        "positions": [record(p, "id agent_id symbol quantity cost") for p in positions],
        "orders": [
            record(o, "id agent_id symbol side quantity price state mode correlation_id created_at")
            for o in orders
        ],
    }


@router.get("/audit")
def audit_events(user: User = Depends(current_user), db: Session = Depends(get_db)):
    org = db.execute(select(Organization).where(Organization.id == user.tenant_id)).scalar_one()
    events = list(
        db.scalars(
            select(AuditEvent)
            .where(AuditEvent.tenant_id == user.tenant_id)
            .order_by(AuditEvent.sequence)
        )
    )
    return {
        "verified": verify_chain(events, org.audit_head, org.audit_sequence),
        "events": [
            record(e, "id sequence kind payload event_hash created_at") for e in events[-100:]
        ],
    }


@router.get("/risk/decisions")
def decisions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [
        record(r, "id agent_id approved reasons stage created_at")
        for r in db.scalars(
            select(RiskDecision)
            .where(RiskDecision.tenant_id == user.tenant_id)
            .order_by(RiskDecision.created_at.desc())
            .limit(100)
        )
    ]
