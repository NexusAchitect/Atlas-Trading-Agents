from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.brokers import (
    AlpacaBroker,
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
from app.services.security import cipher, current_user, verified_user

router = APIRouter(tags=["Brokers"])


class BrokerPreview(View):
    name: str
    preview: dict


@router.post("/brokers/credentials", status_code=201, response_model=CredentialView)
def save_credentials(
    body: CredentialInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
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
    if body.mode == "PAPER":
        account = db.scalar(
            select(Account).where(Account.tenant_id == user.tenant_id).with_for_update()
        )
        if account is not None:
            account.paper_synced_at = None
    audit(
        db, user.tenant_id, user.id, "broker.credential", {"venue": body.venue, "mode": body.mode}
    )
    return {"venue": body.venue, "mode": body.mode, "withdraw_enabled": False}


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
