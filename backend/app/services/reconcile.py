from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.brokers import BrokerAdapter
from app.models import Account, Agent, Order
from app.services.alerts import notify
from app.services.audit import audit

OPEN = {"SUBMITTED", "PARTIAL", "QUEUED"}


def compare(
    ledger_cash: Decimal, broker_cash: Decimal, local_ids: set[str], remote_ids: set[str]
) -> list[str]:
    reasons = []
    if ledger_cash != broker_cash:
        reasons.append("BALANCE")
    if local_ids != remote_ids:
        reasons.append("ORDERS")
    return reasons


def reconcile(db: Session, tenant: str, broker: BrokerAdapter) -> list[str]:
    account = db.scalar(select(Account).where(Account.tenant_id == tenant))
    if account is None:
        return ["ACCOUNT"]
    local_ids = set(
        db.scalars(
            select(Order.idempotency_key).where(
                Order.tenant_id == tenant, Order.mode != "SIMULATION", Order.state.in_(OPEN)
            )
        )
    )
    remote = {item.client_order_id for item in broker.open_orders()}
    cash = broker.balances().get(account.currency, Decimal(0))
    reasons = compare(account.paper_cash, cash, local_ids, remote)
    if reasons:
        for agent in db.scalars(
            select(Agent).where(Agent.tenant_id == tenant, Agent.state == "MONITORING")
        ):
            agent.state = "SUSPENDED"
        audit(db, tenant, "worker", "broker.diverged", {"reasons": reasons})
        notify(f"Divergence: {','.join(reasons)}")
    return reasons
