import logging
import time

from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.models import Execution, Order
from app.services.alerts import notify
from app.services.dispatch import dispatch_paper, resolve_broker
from app.services.lifecycle import drift_band, drifted, promote_candidate
from app.services.memory import add_lesson
from app.services.reconcile import reconcile
from app.services.review import post_trade
from app.services.trading import process_order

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


def _settle(db) -> None:
    tenants = list(
        db.scalars(
            select(Order.tenant_id).where(Order.mode == "PAPER", Order.state == "FILLED").distinct()
        )
    )
    for tenant in tenants:
        broker = resolve_broker(db, tenant, "PAPER")
        if broker is None:
            continue
        reasons = reconcile(db, tenant, broker)
        if reasons:
            notify(f"Divergence for {tenant}: {','.join(reasons)}")
        latest = db.scalar(
            select(Execution)
            .join(Order, Order.id == Execution.order_id)
            .where(Order.tenant_id == tenant, Order.mode == "PAPER")
            .order_by(Execution.created_at.desc())
        )
        if latest is None:
            continue
        order = db.get(Order, latest.order_id)
        post_trade(db, tenant, {"order_id": order.id}, order.price, latest.price)
        from app.models import Experiment, StrategyVersion

        experiment = db.scalar(
            select(Experiment)
            .where(Experiment.tenant_id == tenant, Experiment.status == "robust")
            .order_by(Experiment.created_at.desc())
        )
        if experiment is None:
            continue
        version = db.scalar(select(StrategyVersion).where(StrategyVersion.status == "robust"))
        if version is None:
            continue
        from decimal import Decimal

        baseline = Decimal(str(experiment.result.get("equity", "0")))
        low, high = drift_band(baseline)
        live = order.price * latest.quantity - latest.price * latest.quantity
        if drifted(live, low, high):
            version.status = "demoted"
            add_lesson(
                db,
                tenant,
                "guidance",
                {"strategy_id": version.id},
                "Paper saiu da faixa do backtest",
                "drift",
                "revalidate",
                "live",
                version.id,
            )
            notify(f"Strategy {version.id} demoted")
        promote_candidate(db, tenant, version.id)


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
    paper = 0
    with SessionLocal.begin() as db:
        paper = dispatch_paper(db)
        if paper:
            _settle(db)
    return paper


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
