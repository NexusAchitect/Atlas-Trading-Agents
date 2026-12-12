import hashlib
import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Order, User
from app.routes.serialize import record
from app.schemas import OrderInput
from app.schemas.views import OrderRow
from app.services.audit import audit
from app.services.market_data import quote as market_quote
from app.services.security import verified_user
from app.services.trading import SYNTHETIC_PRICE, lock_account, owned_agent, risk_check

router = APIRouter(tags=["Orders"])


@router.post("/orders", response_model=OrderRow, response_model_exclude_unset=True)
def place_order(
    body: OrderInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    account = lock_account(db, user.tenant_id)
    fingerprint = hashlib.sha256(
        json.dumps(
            {
                "agent_id": body.agent_id,
                "quantity": str(body.quantity.normalize()),
                "side": body.side,
            },
            sort_keys=True,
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
    reasons = risk_check(db, account, agent, body.quantity, "SUBMISSION", side=body.side)
    if reasons:
        audit(
            db, user.tenant_id, user.id, "risk.denied", {"agent_id": agent.id, "reasons": reasons}
        )
        return {"accepted": False, "reasons": reasons}
    price, _, _ = market_quote(db, agent.symbol)
    if agent.symbol == "SYNTH-ETF" or price <= 0:
        price = SYNTHETIC_PRICE
    order = Order(
        tenant_id=user.tenant_id,
        account_id=account.id,
        agent_id=agent.id,
        idempotency_key=body.idempotency_key,
        request_hash=fingerprint,
        symbol=agent.symbol,
        quantity=body.quantity,
        price=price,
        side=body.side,
        mode=agent.mode,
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
