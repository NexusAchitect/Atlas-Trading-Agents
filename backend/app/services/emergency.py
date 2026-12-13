"""The emergency pause: stop every new send first, then pull the open orders off the brokers."""

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.adapters.base import BrokerError
from app.models import Agent, Order
from app.services import broker_access
from app.services.audit import audit
from app.services.broker_book import EXTERNAL, WORKING
from app.services.order_sync import FINAL, withdraw
from app.services.risk_gate import lock_account, owned_agent


def block(db: Session, tenant: str, cancel_pending: bool) -> int:
    """Mark the account paused, suspend every monitoring agent and cancel the orders that
    never left. Touches the database only, so it holds whatever the brokers answer later."""
    account = lock_account(db, tenant)
    account.killed = True
    for agent in db.scalars(
        select(Agent).where(Agent.tenant_id == tenant, Agent.state == "MONITORING")
    ):
        agent.state = "SUSPENDED"
    cancelled = 0
    if cancel_pending:
        for order in db.scalars(
            select(Order).where(
                Order.tenant_id == tenant,
                Order.state == "QUEUED",
                Order.submitted_at.is_(None),
            )
        ):
            order.state = "CANCELLED"
            cancelled += 1
    return cancelled


def withdraw_open(db: Session, tenant: str, actor: str) -> tuple[int, int]:
    """Cancel at the broker every PAPER and LIVE order that is, or may be, there. Each order
    is its own transaction. Returns how many were confirmed closed and how many still wait;
    those are withdrawn by the order follow-up, which keeps trying while the pause lasts."""
    open_ids = list(
        db.execute(
            select(Order.id, Order.mode)
            .where(
                Order.tenant_id == tenant,
                Order.mode.in_(EXTERNAL),
                or_(
                    Order.state.in_(WORKING),
                    and_(Order.state == "QUEUED", Order.submitted_at.is_not(None)),
                ),
            )
            .order_by(Order.created_at)
        )
    )
    db.commit()
    closed = waiting = 0
    for order_id, mode in open_ids:
        try:
            account = lock_account(db, tenant)
            order = db.scalar(
                select(Order)
                .where(Order.id == order_id, Order.tenant_id == tenant)
                .with_for_update()
            )
            if order is None or order.state in FINAL:
                db.commit()
                continue
            broker, _missing = broker_access.route(db, tenant, mode)
            done = broker is not None and withdraw(
                db, account, owned_agent(db, tenant, order.agent_id), order, broker, "CANCELLED"
            )
            db.commit()
        except BrokerError:
            db.rollback()
            done = False
        closed += int(done)
        waiting += int(not done)
    if open_ids:
        audit(db, tenant, actor, "kill.orders_withdrawn", {"closed": closed, "waiting": waiting})
        db.commit()
    return closed, waiting
