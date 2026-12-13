from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.brokers import (
    AlpacaBroker,
    BrokerError,
    CcxtBroker,
    IbkrBroker,
    Mt5Broker,
    OrderRequest,
    SimulatorBroker,
)
from app.db import get_db
from app.models import Account, BrokerCredential, User
from app.schemas import CredentialInput
from app.schemas.views import CredentialView, View
from app.services.audit import audit
from app.services.broker_book import set_book
from app.services.key_safety import unsafe
from app.services.security import cipher, current_user, verified_user

router = APIRouter(tags=["Brokers"])


class BrokerPreview(View):
    name: str
    preview: dict


@router.post("/brokers/credentials", status_code=201, response_model=CredentialView)
def save_credentials(
    body: CredentialInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    if body.mode == "LIVE":
        _require_trade_only(body)
    box = cipher()
    current = db.scalar(
        select(BrokerCredential).where(
            BrokerCredential.tenant_id == user.tenant_id,
            BrokerCredential.venue == body.venue,
            BrokerCredential.mode == body.mode,
        )
    )
    if current is None:
        current = BrokerCredential(
            tenant_id=user.tenant_id,
            venue=body.venue,
            mode=body.mode,
            key_cipher="",
            secret_cipher="",
        )
        db.add(current)
    current.key_cipher = box.encrypt(body.api_key.encode()).decode()
    current.secret_cipher = box.encrypt(body.api_secret.encode()).decode()
    current.withdraw_enabled = False
    account = db.scalar(
        select(Account).where(Account.tenant_id == user.tenant_id).with_for_update()
    )
    if account is not None:
        # A new key may point at another account: the book is anchored again before trading.
        set_book(account, body.mode, synced_at=None)
    audit(
        db, user.tenant_id, user.id, "broker.credential", {"venue": body.venue, "mode": body.mode}
    )
    return {"venue": body.venue, "mode": body.mode, "withdraw_enabled": False}


def _require_trade_only(body: CredentialInput) -> None:
    """Ask the broker what the key may do before it is stored. A key that can withdraw is
    refused, and so is one whose permissions cannot be read: nothing is assumed."""
    if body.venue != "binance":
        raise HTTPException(422, "Live keys are only accepted for binance")
    try:
        permissions = CcxtBroker(body.api_key, body.api_secret, testnet=False).permissions()
    except BrokerError as error:
        raise HTTPException(502, "Broker permissions could not be read") from error
    reasons = unsafe(permissions)
    if reasons:
        raise HTTPException(422, f"Live key must be trade-only: {','.join(reasons)}")


@router.get("/brokers/preview", response_model=list[BrokerPreview])
def broker_preview(user: User = Depends(current_user)):
    sample = OrderRequest("idem-1", "BTC/USDT", "BUY", Decimal("0.01"), Decimal("100"), "PAPER")
    brokers = [
        SimulatorBroker(Decimal("100000")),
        CcxtBroker(),
        AlpacaBroker(),
        IbkrBroker(),
        Mt5Broker(),
    ]
    return [{"name": item.name, "preview": item.preview(sample)} for item in brokers]
