from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import AuditEvent, Organization, User
from app.routes.serialize import record
from app.schemas.views import AuditView
from app.services.audit import verify_chain
from app.services.security import current_user

router = APIRouter(tags=["Audit"])


@router.get("/audit", response_model=AuditView)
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
