import logging
import threading
from functools import lru_cache

from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.models import Order
from app.services.trading import process_order
from app.workers.execution import run_execution
from app.workers.shutdown import stop_on_signals

log = logging.getLogger("atlas.worker")
SLOW_GRACE_SECONDS = 3


def tick() -> int:
    with SessionLocal() as db:
        pending = list(
            db.execute(
                select(Order.id, Order.tenant_id)
                .where(Order.state.in_(("QUEUED", "PARTIAL")), Order.mode == "SIMULATION")
                .limit(100)
            )
        )
    count = 0
    for order_id, tenant in pending:
        with SessionLocal.begin() as db:
            count += int(process_order(db, order_id, tenant))
    return count


def autonomous() -> int:
    if not settings().autonomous_signals:
        return 0
    from app.workers.signals import emit

    with SessionLocal.begin() as db:
        return emit(db)


@lru_cache(maxsize=4)
def _market(exchange_id: str):
    """One client for the life of the worker: this pass repeats every second."""
    from app.adapters.market import CcxtMarket

    return CcxtMarket(exchange_id)


def background() -> None:
    """The slow jobs: market ingest and research, whose model call may take a minute."""
    cfg = settings()
    if cfg.market_ingest:
        from app.workers.ingest import sync_known

        with SessionLocal.begin() as db:
            sync_known(db, _market(cfg.exchange_id))
    if cfg.research_worker:
        from app.workers.research import produce, run_queued

        with SessionLocal.begin() as db:
            ran = run_queued(db)
        if not ran:
            with SessionLocal.begin() as db:
                produce(db)


def maintain() -> int:
    """The slow jobs followed by one pass of the execution desk, in this thread."""
    background()
    return run_execution()


def _background_forever(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            background()
        except Exception:
            log.exception("Background iteration failed")
        stop.wait(1)


def run() -> None:
    """Orders never wait for research: the slow jobs run in their own thread, so sending,
    following and pausing keep their one-second pace while a model call is in flight.

    SIGTERM and SIGINT end the loop after the pass in progress. A research pass still waiting
    on the model gets a short grace and is then left behind: its thread is a daemon and the
    whole pass is one transaction, which the database rolls back when the process exits."""
    stop = threading.Event()
    stop_on_signals(stop)
    slow = threading.Thread(target=_background_forever, args=(stop,), daemon=True, name="slow")
    slow.start()
    try:
        while not stop.is_set():
            try:
                count = tick()
                signaled = autonomous()
                run_execution()
                if count or signaled:
                    log.info("processed=%s", count)
            except Exception:
                log.exception("Worker iteration rolled back; dispatch blocked")
            stop.wait(1)
    finally:
        stop.set()
        slow.join(SLOW_GRACE_SECONDS)
        if slow.is_alive():
            log.warning("Worker stopped; the research pass in flight rolls back")
        else:
            log.info("Worker stopped")
