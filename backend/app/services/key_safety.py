"""A LIVE key may trade and nothing else. What the broker reports decides, never the form."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.base import BrokerAdapter, BrokerError, BrokerUnavailable
from app.models import BrokerCredential
from app.services.alerts import notify_mode
from app.services.audit import audit


def unsafe(permissions: dict[str, bool]) -> list[str]:
    """Why a key must be refused. A missing answer counts as the dangerous one."""
    reasons = []
    if permissions.get("enableWithdrawals") is not False:
        reasons.append("WITHDRAWALS")
    if permissions.get("enableInternalTransfer") is True:
        reasons.append("INTERNAL_TRANSFER")
    return reasons


def recheck(db: Session, tenant: str, broker: BrokerAdapter) -> bool:
    """Read the LIVE key permissions again. A key that gained the right to withdraw, or whose
    permissions the broker no longer lets us read, is flagged, which closes every live send
    until a safe key is saved. A broker that cannot be reached decides nothing: no order can
    leave through it either. True when flagged now."""
    try:
        reasons = unsafe(broker.permissions())
    except BrokerUnavailable:
        return False
    except BrokerError:
        reasons = ["PERMISSIONS_UNREADABLE"]
    if not reasons:
        return False
    flagged = False
    for credential in db.scalars(
        select(BrokerCredential).where(
            BrokerCredential.tenant_id == tenant, BrokerCredential.mode == "LIVE"
        )
    ):
        if not credential.withdraw_enabled:
            credential.withdraw_enabled = True
            flagged = True
    if flagged:
        audit(db, tenant, "worker", "broker.key_unsafe", {"reasons": reasons})
        notify_mode("LIVE", f"Live key is no longer trade-only: {','.join(reasons)}")
    return flagged
