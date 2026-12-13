import hashlib
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Order, User
from app.routes.serialize import record
from app.schemas import OrderInput
from app.schemas.views import CancelView, OrderDetail, OrderRow
from app.services.audit import audit
from app.services.market_data import quote as market_quote
from app.services.order_cancel import cancel_order
from app.services.security import current_user, verified_user
from app.services.trading import SYNTHETIC_PRICE, lock_account, owned_agent, risk_check

router = APIRouter(tags=["Orders"])
DETAIL = (
    "id agent_id symbol side mode state quantity filled_quantity price fee slippage_bps "
    "created_at submitted_at purpose reasons reason_detail"
)


@router.get("/orders", response_model=list[OrderDetail])
def list_orders(
    mode: Literal["SIMULATION", "PAPER", "LIVE"] | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    query = select(Order).where(Order.tenant_id == user.tenant_id)
    if mode is not None:
        query = query.where(Order.mode == mode)
    rows = db.scalars(query.order_by(Order.created_at.desc(), Order.id).limit(100))
    return [record(row, DETAIL) for row in rows]


@router.post("/orders/{order_id}/cancel", response_model=CancelView)
def cancel(order_id: str, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    order = cancel_order(db, user.tenant_id, order_id, user.id)
    return record(order, "id state filled_quantity")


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
                "price": None if body.price is None else str(body.price.normalize()),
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
    quoted, _, _ = market_quote(db, agent.symbol)
    if body.price is not None:
        price = body.price
        priced_by = "owner"
    else:
        price = SYNTHETIC_PRICE if agent.symbol == "SYNTH-ETF" or quoted <= 0 else quoted
        priced_by = "market"
    # A limit the owner named is what the risk measures. Without one, the candle close is,
    # and a paper order replaces that close with the testnet ticker at send time.
    reasons = risk_check(
        db,
        account,
        agent,
        body.quantity,
        "SUBMISSION",
        side=body.side,
        order_price=body.price,
    )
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
        price=price,
        side=body.side,
        mode=agent.mode,
        priced_by=priced_by,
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
