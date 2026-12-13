"""The execution desk: PAPER and LIVE orders share one send, one follow-up and one
reconciliation. What differs is decided by the services: the locks before a LIVE order leaves,
and the connection each mode is allowed to use."""

import logging
import time

from sqlalchemy import select

from app.adapters.base import BrokerError
from app.config import settings
from app.db import SessionLocal
from app.models import Agent, Approval, Order
from app.services import broker_access
from app.services.broker_book import EXTERNAL, WORKING, sync_baseline
from app.services.capital import supervise
from app.services.dispatch import claim, submit_claimed
from app.services.drift import enforce
from app.services.key_safety import recheck
from app.services.lifecycle import promote_candidate
from app.services.order_sync import sync_order
from app.services.reconcile import mark_unreachable, reconcile
from app.services.review import review_closed
from app.services.risk_gate import lock_account

log = logging.getLogger("atlas.worker.execution")
clock = time.monotonic
_next: dict[str, float] = {}
Down = set[tuple[str, str]]


def reset() -> None:
    _next.clear()


def _due(name: str, seconds: int) -> bool:
    moment = clock()
    deadline = _next.get(name)
    if deadline is not None and moment < deadline:
        return False
    _next[name] = moment + seconds
    return True


def _unavailable(down: Down, tenant: str, mode: str, error: BrokerError) -> None:
    down.add((tenant, mode))
    log.warning("%s broker unavailable for tenant %s: %s", mode, tenant, error)


def send(retry: bool, down: Down) -> tuple[int, set[str]]:
    """Send queued PAPER and LIVE orders. One whose earlier attempt has an unknown outcome
    waits for the poll interval and is looked up at the broker before anything else."""
    with SessionLocal() as db:
        queued = list(
            db.execute(
                select(Order.id, Order.tenant_id, Order.mode, Order.submitted_at)
                .where(Order.mode.in_(EXTERNAL), Order.state == "QUEUED")
                .order_by(Order.created_at)
                .limit(50)
            )
        )
    count = 0
    touched = set()
    for order_id, tenant, mode, attempted in queued:
        if (tenant, mode) in down or (attempted is not None and not retry):
            continue
        try:
            with SessionLocal.begin() as db:
                verify = claim(db, order_id, tenant)
            if verify is None:
                continue
            with SessionLocal.begin() as db:
                handled = submit_claimed(db, order_id, tenant, verify)
        except BrokerError as error:
            _unavailable(down, tenant, mode, error)
            continue
        if handled:
            count += 1
            touched.add(tenant)
    return count, touched


def follow(down: Down) -> set[str]:
    """Ask the broker about every working order, one transaction per order. A LIVE order is
    followed even with live trading switched off: it is already out there."""
    with SessionLocal() as db:
        working = list(
            db.execute(
                select(Order.id, Order.tenant_id, Order.mode)
                .where(Order.mode.in_(EXTERNAL), Order.state.in_(WORKING))
                .order_by(Order.created_at)
                .limit(200)
            )
        )
    touched = set()
    for order_id, tenant, mode in working:
        if (tenant, mode) in down:
            continue
        try:
            with SessionLocal.begin() as db:
                broker, _missing = broker_access.route(db, tenant, mode)
                if broker is not None and sync_order(db, order_id, tenant, broker, mode=mode):
                    touched.add(tenant)
        except BrokerError as error:
            _unavailable(down, tenant, mode, error)
    return touched


def _tenants() -> list[str]:
    with SessionLocal() as db:
        agents = db.scalars(
            select(Agent.tenant_id).where(Agent.mode.in_(EXTERNAL), Agent.state != "ARCHIVED")
        )
        orders = db.scalars(
            select(Order.tenant_id).where(
                Order.mode.in_(EXTERNAL), Order.state.in_(("QUEUED", *WORKING))
            )
        )
        approved = db.scalars(
            select(Approval.tenant_id).where(
                Approval.decision == "APPROVE_LIVE", Approval.status == "CONFIRMED"
            )
        )
        return sorted({*agents, *orders, *approved})


def _in_use(db, tenant: str, mode: str) -> bool:
    """A book is checked at the broker once an agent or an order of its mode exists."""
    agent = db.scalar(
        select(Agent.id).where(
            Agent.tenant_id == tenant, Agent.mode == mode, Agent.state != "ARCHIVED"
        )
    )
    return agent is not None or (
        db.scalar(select(Order.id).where(Order.tenant_id == tenant, Order.mode == mode)) is not None
    )


def _check_book(tenant: str, mode: str, down: Down) -> None:
    with SessionLocal.begin() as db:
        if not _in_use(db, tenant, mode):
            return
        broker, _missing = broker_access.route(db, tenant, mode)
        if broker is None:
            return
        if (tenant, mode) in down:
            mark_unreachable(db, tenant, mode)
            return
        try:
            anchored = sync_baseline(db, lock_account(db, tenant), broker, mode=mode)
        except BrokerError as error:
            _unavailable(down, tenant, mode, error)
            mark_unreachable(db, tenant, mode)
            return
        if not anchored:
            return
        if mode == "LIVE":
            recheck(db, tenant, broker)
            reconcile(db, tenant, broker, "LIVE")
        else:
            reconcile(db, tenant, broker)


def check(tenants: list[str], down: Down) -> None:
    """Anchor each book on first contact, then reconcile it with the broker. The real book is
    only touched while live trading is switched on."""
    for tenant in tenants:
        _check_book(tenant, "PAPER", down)
        if settings().live_trading_enabled:
            _check_book(tenant, "LIVE", down)


def learn(tenants: list[str]) -> None:
    """Review closed trades, measure drift and promote, per strategy of each PAPER agent.
    Then look at the real book: lessons from its closed trades, retreat or step proposal."""
    for tenant in tenants:
        with SessionLocal.begin() as db:
            account = lock_account(db, tenant)
            agents = list(db.scalars(select(Agent).where(Agent.tenant_id == tenant)))
            paper = [agent for agent in agents if agent.mode == "PAPER"]
            for agent in paper:
                review_closed(db, tenant, agent)
            for strategy_id in dict.fromkeys(agent.strategy_id for agent in paper):
                enforce(db, tenant, strategy_id)
                promote_candidate(db, tenant, strategy_id)
            traded = set(
                db.scalars(
                    select(Order.agent_id)
                    .where(Order.tenant_id == tenant, Order.mode == "LIVE")
                    .distinct()
                )
            )
            for agent in agents:
                if agent.id in traded:
                    review_closed(db, tenant, agent, "LIVE")
            supervise(db, account)


def run_execution() -> int:
    """One pass of the desk. New orders go out on every pass; talking to the broker about
    known orders and reconciling follow their own intervals."""
    cfg = settings()
    poll = _due("poll", cfg.paper_poll_seconds)
    audit_due = _due("reconcile", cfg.reconcile_interval_seconds)
    down: Down = set()
    sent, touched = send(poll, down)
    if poll:
        touched |= follow(down)
    if audit_due:
        tenants = _tenants()
        check(tenants, down)
        touched |= set(tenants)
    learn(sorted(touched))
    return sent
