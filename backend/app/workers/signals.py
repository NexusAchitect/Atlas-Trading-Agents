from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Agent, Candle, Execution, Instrument, Order, Position, StrategySource, uid
from app.services.live_exits import enqueue
from app.services.market_data import quote
from app.services.signals import intents_for, remember
from app.services.trading import lock_account, risk_check


def mandatory_exit(
    db: Session, agent: Agent, price: Decimal, mode: str | None = None
) -> list[dict]:
    """Stop, target or maximum holding time on one book. The agent's own book when `mode` is
    omitted, so a simulation or paper agent is unchanged. Real exits pass `LIVE` and keep
    watching that book after the agent has gone back to paper."""
    book = agent.mode if mode is None else mode
    position = db.scalar(
        select(Position).where(
            Position.agent_id == agent.id,
            Position.symbol == agent.symbol,
            Position.mode == book,
        )
    )
    if position is None or position.quantity <= 0 or price <= 0:
        return []
    entry = position.cost / position.quantity
    if agent.stop_pct is not None and price <= entry * (1 - agent.stop_pct):
        return [{"side": "SELL", "quantity": str(position.quantity)}]
    if agent.target_pct is not None and price >= entry * (1 + agent.target_pct):
        return [{"side": "SELL", "quantity": str(position.quantity)}]
    if agent.max_hold_bars is None:
        return []
    opened = db.scalar(
        select(func.min(Execution.created_at))
        .join(Order, Order.id == Execution.order_id)
        .where(Order.agent_id == agent.id, Order.symbol == agent.symbol, Order.mode == book)
    )
    if opened is None:
        return []
    held = db.scalar(
        select(func.count())
        .select_from(Candle)
        .join(Instrument, Instrument.id == Candle.instrument_id)
        .where(Instrument.symbol == agent.symbol, Candle.open_time >= opened)
    )
    if int(held or 0) >= agent.max_hold_bars:
        return [{"side": "SELL", "quantity": str(position.quantity)}]
    return []


def emit(db: Session) -> int:
    created = 0
    for agent in db.scalars(select(Agent).where(Agent.state == "MONITORING")):
        source = db.get(StrategySource, agent.strategy_id)
        if source is None:
            continue
        price, _, _ = quote(db, agent.symbol)
        if price <= 0:
            continue
        bar_time, intents = intents_for(db, agent, source.source)
        forced = mandatory_exit(db, agent, price)
        if forced and agent.mode != "LIVE":
            intents = forced
        elif forced:
            # The same stop on a real position is a market EXIT, queued below. A limit sell
            # here would reserve the quantity and the exit would not leave.
            intents = []
        account = lock_account(db, agent.tenant_id)
        for intent in intents:
            side = str(intent.get("side", "BUY"))
            quantity = Decimal(str(intent.get("quantity", "0")))
            if quantity <= 0 or not remember(db, agent, bar_time, side):
                continue
            if risk_check(db, account, agent, quantity, "SIGNAL", side=side):
                continue
            db.add(
                Order(
                    tenant_id=agent.tenant_id,
                    account_id=account.id,
                    agent_id=agent.id,
                    idempotency_key=f"sig-{agent.id}-{bar_time}-{side}"[:80],
                    request_hash=uid(),
                    symbol=agent.symbol,
                    side=side,
                    quantity=quantity,
                    price=price,
                    mode=agent.mode,
                )
            )
            created += 1
    return created + enqueue(db)
