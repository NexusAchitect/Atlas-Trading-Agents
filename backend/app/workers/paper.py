import logging
import time

from sqlalchemy import select

from app.adapters.base import BrokerError
from app.config import settings
from app.db import SessionLocal
from app.models import Agent, Order
from app.services.dispatch import claim, resolve_broker, submit_claimed
from app.services.drift import enforce
from app.services.lifecycle import promote_candidate
from app.services.order_sync import sync_order
from app.services.paper_book import WORKING, sync_baseline
from app.services.reconcile import mark_unreachable, reconcile
from app.services.review import review_closed
from app.services.risk_gate import lock_account

log = logging.getLogger("atlas.worker.paper")
clock = time.monotonic
_next: dict[str, float] = {}


def reset() -> None:
    _next.clear()


def _due(name: str, seconds: int) -> bool:
    moment = clock()
    deadline = _next.get(name)
    if deadline is not None and moment < deadline:
        return False
    _next[name] = moment + seconds
    return True


def _unavailable(down: set[str], tenant: str, error: BrokerError) -> None:
    down.add(tenant)
    log.warning("Paper broker unavailable for tenant %s: %s", tenant, error)


def send(retry: bool, down: set[str]) -> tuple[int, set[str]]:
    """Send queued paper orders. One whose earlier attempt has an unknown outcome waits for
    the poll interval and is looked up at the broker before it is sent again."""
    with SessionLocal() as db:
        queued = list(
            db.execute(
                select(Order.id, Order.tenant_id, Order.submitted_at)
                .where(Order.mode == "PAPER", Order.state == "QUEUED")
                .order_by(Order.created_at)
                .limit(50)
            )
        )
    count = 0
    touched = set()
    for order_id, tenant, attempted in queued:
        if tenant in down or (attempted is not None and not retry):
            continue
        try:
            with SessionLocal.begin() as db:
                verify = claim(db, order_id, tenant)
            if verify is None:
                continue
            with SessionLocal.begin() as db:
                handled = submit_claimed(db, order_id, tenant, verify)
        except BrokerError as error:
            _unavailable(down, tenant, error)
            continue
        if handled:
            count += 1
            touched.add(tenant)
    return count, touched


def follow(down: set[str]) -> set[str]:
    """Ask the broker about every working paper order, one transaction per order."""
    with SessionLocal() as db:
        working = list(
            db.execute(
                select(Order.id, Order.tenant_id)
                .where(Order.mode == "PAPER", Order.state.in_(WORKING))
                .order_by(Order.created_at)
                .limit(200)
            )
        )
    touched = set()
    for order_id, tenant in working:
        if tenant in down:
            continue
        try:
            with SessionLocal.begin() as db:
                broker = resolve_broker(db, tenant, "PAPER")
                if broker is not None and sync_order(db, order_id, tenant, broker):
                    touched.add(tenant)
        except BrokerError as error:
            _unavailable(down, tenant, error)
    return touched


def _tenants() -> list[str]:
    with SessionLocal() as db:
        agents = db.scalars(
            select(Agent.tenant_id).where(Agent.mode == "PAPER", Agent.state != "ARCHIVED")
        )
        orders = db.scalars(
            select(Order.tenant_id).where(
                Order.mode == "PAPER", Order.state.in_(("QUEUED", *WORKING))
            )
        )
        return sorted({*agents, *orders})


def check(tenants: list[str], down: set[str]) -> None:
    """Anchor the paper book on first contact, then reconcile it with the broker."""
    for tenant in tenants:
        with SessionLocal.begin() as db:
            broker = resolve_broker(db, tenant, "PAPER")
            if broker is None:
                continue
            if tenant in down:
                mark_unreachable(db, tenant)
                continue
            try:
                anchored = sync_baseline(db, lock_account(db, tenant), broker)
            except BrokerError as error:
                _unavailable(down, tenant, error)
                mark_unreachable(db, tenant)
                continue
            if anchored:
                reconcile(db, tenant, broker)


def learn(tenants: list[str]) -> None:
    """Review closed trades, measure drift and promote, per strategy of each PAPER agent."""
    for tenant in tenants:
        with SessionLocal.begin() as db:
            lock_account(db, tenant)
            agents = list(
                db.scalars(select(Agent).where(Agent.tenant_id == tenant, Agent.mode == "PAPER"))
            )
            for agent in agents:
                review_closed(db, tenant, agent)
            for strategy_id in dict.fromkeys(agent.strategy_id for agent in agents):
                enforce(db, tenant, strategy_id)
                promote_candidate(db, tenant, strategy_id)


def run_paper() -> int:
    """One pass of the paper desk. New orders go out on every pass; talking to the broker
    about known orders and reconciling follow their own intervals."""
    cfg = settings()
    poll = _due("poll", cfg.paper_poll_seconds)
    audit_due = _due("reconcile", cfg.reconcile_interval_seconds)
    down: set[str] = set()
    sent, touched = send(poll, down)
    if poll:
        touched |= follow(down)
    if audit_due:
        tenants = _tenants()
        check(tenants, down)
        touched |= set(tenants)
    learn(sorted(touched))
    return sent
