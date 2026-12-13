import logging
import time

from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.models import Order
from app.services.trading import process_order
from app.workers.paper import run_paper

log = logging.getLogger("atlas.worker")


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


def maintain() -> int:
    cfg = settings()
    if cfg.market_ingest:
        from app.adapters.market import CcxtMarket
        from app.workers.ingest import sync_known

        with SessionLocal.begin() as db:
            sync_known(db, CcxtMarket(cfg.exchange_id))
    if cfg.research_worker:
        from app.workers.research import produce, run_queued

        with SessionLocal.begin() as db:
            ran = run_queued(db)
        if not ran:
            with SessionLocal.begin() as db:
                produce(db)
    return run_paper()


def run() -> None:
    try:
        while True:
            try:
                count = tick()
                signaled = autonomous()
                maintain()
                if count or signaled:
                    log.info("processed=%s", count)
            except Exception:
                log.exception("Worker iteration rolled back; dispatch blocked")
            time.sleep(1)
    except KeyboardInterrupt:
        log.info("Worker stopped")
