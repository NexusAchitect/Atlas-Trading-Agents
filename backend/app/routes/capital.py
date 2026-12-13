from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account, User
from app.schemas.capital import CapitalView
from app.services.capital_view import capital_view
from app.services.security import current_user

router = APIRouter(tags=["Capital"])


@router.get("/capital", response_model=CapitalView)
def capital(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The ladder, the current step and what it did, the pending step proposal with its
    evidence, and per strategy what blocks an approval and what blocks a real order now."""
    account = db.scalar(select(Account).where(Account.tenant_id == user.tenant_id))
    if account is None:
        raise HTTPException(404, "Account not found")
    return capital_view(db, account)
