"""Stop, target and maximum holding time on the real book.

A retreat moves the agent to paper and leaves the real position where it is. These exits keep
watching that position, and the strategy locks do not refuse them. The emergency pause and the
master flag send nothing automatic. This module only queues a sell; the execution worker is
what talks to the broker.
"""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Account, Agent, Order, Position, uid
from app.services.market_data import quote

OPEN = ("QUEUED", "SUBMITTED", "PARTIAL")


def enqueue(db: Session) -> int:
    """Queue one market sell per real position whose stop, target or time limit is hit.

    At most one open exit per agent and symbol, and a flatten already in flight counts as
    that exit. A paused account, or live trading switched off, queues nothing."""
    if not settings().live_trading_enabled:
        return 0
    from app.workers.signals import mandatory_exit

    created = 0
    paused: dict[str, bool] = {}
    positions = db.scalars(
        select(Position)
        .where(Position.mode == "LIVE", Position.quantity > 0)
        .order_by(Position.tenant_id, Position.symbol, Position.id)
    )
    for position in positions:
        if position.tenant_id not in paused:
            account = db.scalar(
                select(Account).where(Account.tenant_id == position.tenant_id).with_for_update()
            )
            paused[position.tenant_id] = account is None or account.killed
        if paused[position.tenant_id]:
            continue
        agent = db.get(Agent, position.agent_id)
        if agent is None or agent.symbol != position.symbol:
            continue
        price, _moment, _age = quote(db, position.symbol)
        if price <= 0:
            continue
        forced = mandatory_exit(db, agent, price, "LIVE")
        if not forced or forced[0].get("side") != "SELL":
            continue
        quantity = min(Decimal(str(forced[0].get("quantity", "0"))), position.quantity)
        if quantity <= 0:
            continue
        closing = db.scalar(
            select(Order.id).where(
                Order.tenant_id == position.tenant_id,
                Order.agent_id == position.agent_id,
                Order.symbol == position.symbol,
                Order.mode == "LIVE",
                Order.purpose.in_(("EXIT", "FLATTEN")),
                Order.state.in_(OPEN),
            )
        )
        if closing is not None:
            continue
        db.add(
            Order(
                tenant_id=position.tenant_id,
                account_id=position.account_id,
                agent_id=position.agent_id,
                idempotency_key=f"exit-{uid()}",
                request_hash=uid(),
                symbol=position.symbol,
                side="SELL",
                quantity=quantity,
                price=price,
                mode="LIVE",
                purpose="EXIT",
            )
        )
        created += 1
    return created
