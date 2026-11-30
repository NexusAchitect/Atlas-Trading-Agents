import logging
import time

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Order
from app.services.trading import process_order

logging.basicConfig(level=logging.INFO, format='{"level":"%(levelname)s","message":"%(message)s"}')


def tick() -> int:
    with SessionLocal() as db:
        pending = list(
            db.execute(select(Order.id, Order.tenant_id).where(Order.state == "QUEUED").limit(100))
        )
    count = 0
    for order_id, tenant in pending:
        with SessionLocal.begin() as db:
            count += int(process_order(db, order_id, tenant))
    return count


if __name__ == "__main__":
    try:
        while True:
            try:
                count = tick()
                if count:
                    logging.info("processed=%s", count)
            except Exception:
                logging.exception("Worker iteration rolled back; dispatch blocked")
            time.sleep(1)
    except KeyboardInterrupt:
        logging.info("Worker stopped")
