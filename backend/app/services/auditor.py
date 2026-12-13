from sqlalchemy.orm import Session

from app.schemas import AuditVerdict
from app.services.llm import complete
from app.services.reply import parse
from app.services.roles import AUDITOR


def audit(db: Session, tenant: str, code: str, transport=None) -> AuditVerdict | None:
    """Return the structured verdict, or None when the reply does not validate."""
    text = complete(db, tenant, AUDITOR, code, transport)
    try:
        return parse(text, AuditVerdict)
    except ValueError:
        return None
