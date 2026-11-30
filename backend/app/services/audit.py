import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent, Organization


def digest_event(
    tenant: str, sequence: int, actor: str, kind: str, payload: dict, previous: str
) -> str:
    body = json.dumps(
        [tenant, sequence, actor, kind, payload, previous], sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(body.encode()).hexdigest()


def audit(db: Session, tenant: str, actor: str, kind: str, payload: dict) -> None:
    org = db.execute(
        select(Organization).where(Organization.id == tenant).with_for_update()
    ).scalar_one()
    sequence = org.audit_sequence + 1
    digest = digest_event(tenant, sequence, actor, kind, payload, org.audit_head)
    db.add(
        AuditEvent(
            tenant_id=tenant,
            sequence=sequence,
            actor_id=actor,
            kind=kind,
            payload=payload,
            previous_hash=org.audit_head,
            event_hash=digest,
        )
    )
    org.audit_sequence, org.audit_head = sequence, digest
    db.flush()


def verify_chain(events: list[AuditEvent], head: str, count: int) -> bool:
    previous = "0" * 64
    for sequence, event in enumerate(events, 1):
        if event.sequence != sequence or event.previous_hash != previous:
            return False
        if event.event_hash != digest_event(
            event.tenant_id, sequence, event.actor_id, event.kind, event.payload, previous
        ):
            return False
        previous = event.event_hash
    return len(events) == count and previous == head
