from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Agent, Order, Position, RiskDecision, User
from app.routes.orders import DETAIL
from app.routes.serialize import record
from app.schemas import KillInput, ResumeInput, RiskInput
from app.schemas.capital import FlattenInput, FlattenView
from app.schemas.views import KillResult, RiskDecisionRow
from app.services.alerts import notify
from app.services.audit import audit
from app.services.emergency import block, withdraw_open
from app.services.flatten import flatten_live
from app.services.market_data import quote as market_quote
from app.services.security import current_user, verified_user
from app.services.trading import SYNTHETIC_PRICE, apply_fill, lock_account, owned_agent

router = APIRouter(tags=["Risk"])


@router.post("/risk/kill", response_model=KillResult)
def kill(body: KillInput, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    """Emergency pause. New sends are blocked first and that is committed; only then are the
    open PAPER and LIVE orders cancelled at their brokers. Real positions are never touched
    here: closing them is POST /risk/flatten."""
    block(db, user.tenant_id, body.cancel_pending)
    account = lock_account(db, user.tenant_id)
    closed = False
    if body.close_positions:
        for position in db.scalars(
            select(Position).where(
                Position.tenant_id == user.tenant_id,
                Position.quantity > 0,
                Position.mode == "SIMULATION",
            )
        ):
            agent = owned_agent(db, user.tenant_id, position.agent_id)
            fill_price, _, _ = market_quote(db, position.symbol)
            if fill_price <= 0:
                fill_price = SYNTHETIC_PRICE
            order = Order(
                tenant_id=user.tenant_id,
                account_id=account.id,
                agent_id=agent.id,
                idempotency_key=f"kill-{position.id}",
                request_hash="kill",
                symbol=position.symbol,
                side="SELL",
                quantity=position.quantity,
                price=fill_price,
                state="QUEUED",
            )
            db.add(order)
            db.flush()
            closed = (
                apply_fill(db, account, order, agent, position.quantity, fill_price, Decimal(0))
                or closed
            )
    audit(
        db,
        user.tenant_id,
        user.id,
        "kill.activated",
        {"cancel_pending": body.cancel_pending, "close_positions": body.close_positions},
    )
    notify("Kill switch activated")
    cancelled, pending = withdraw_open(db, user.tenant_id, user.id)
    return {
        "killed": True,
        "positions_closed": bool(body.close_positions and closed),
        "orders_cancelled": cancelled,
        "orders_pending": pending,
    }


@router.post("/risk/flatten", response_model=FlattenView)
def flatten(body: FlattenInput, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    """Close every real position with market orders. Separate from the pause and only with
    the confirmation typed out."""
    del body
    orders, skipped = flatten_live(db, user.tenant_id, user.id)
    return {"orders": [record(order, DETAIL) for order in orders], "skipped": skipped}


@router.put("/risk/policy", response_model=RiskInput)
def update_risk(
    body: RiskInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    account = lock_account(db, user.tenant_id)
    if body.max_order > body.max_exposure or body.max_exposure > Decimal(100000):
        raise HTTPException(422, "Invalid simulation limits")
    account.max_order, account.max_exposure = body.max_order, body.max_exposure
    account.max_daily_loss = body.max_daily_loss
    account.max_drawdown = body.max_drawdown
    account.max_orders_per_minute = body.max_orders_per_minute
    account.price_band = body.price_band
    account.max_symbol_exposure = body.max_symbol_exposure
    audit(db, user.tenant_id, user.id, "risk.policy.updated", body.model_dump(mode="json"))
    return body


@router.post("/risk/resume", response_model=KillResult)
def resume(body: ResumeInput, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    del body
    account = lock_account(db, user.tenant_id)
    account.killed = False
    for agent in db.scalars(
        select(Agent).where(Agent.tenant_id == user.tenant_id, Agent.state == "SUSPENDED")
    ):
        agent.state = "PAUSED"
    audit(db, user.tenant_id, user.id, "kill.released", {})
    return {"killed": False}


@router.get("/risk/decisions", response_model=list[RiskDecisionRow])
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
