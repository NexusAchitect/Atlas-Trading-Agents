import hashlib
from datetime import timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.portfolio import liquidation_price
from app.domain.risk import RiskContext, evaluate
from app.domain.suitability import assess
from app.models import (
    Account,
    Agent,
    Candle,
    Instrument,
    Order,
    Position,
    Profile,
    RiskDecision,
    StrategySource,
    StrategyVersion,
    now,
)
from app.schemas import ProfileInput
from app.services.market_data import quote

EXECUTABLE = {"SIMULATION_ONLY", "robust", "paper", "candidate", "live_min", "live_scaled"}


def lock_account(db: Session, tenant: str) -> Account:
    account = db.scalar(select(Account).where(Account.tenant_id == tenant).with_for_update())
    if account is None:
        raise HTTPException(404, "Account not found")
    return account


def owned_agent(db: Session, tenant: str, agent_id: str) -> Agent:
    agent = db.scalar(select(Agent).where(Agent.id == agent_id, Agent.tenant_id == tenant))
    if agent is None:
        raise HTTPException(404, "Agent not found")
    return agent


def wallet(account: Account, mode: str) -> Decimal:
    if mode == "PAPER":
        return account.paper_cash
    if mode == "LIVE":
        return account.live_cash
    return account.cash


def roll_day(account: Account, timestamp) -> None:
    today = timestamp.date().isoformat()
    if account.pnl_day == today:
        return
    if account.pnl_day:
        account.day_pnl = Decimal(0)
    account.pnl_day = today


def risk_check(
    db: Session,
    account: Account,
    agent: Agent,
    quantity: Decimal,
    stage: str,
    excluding: str | None = None,
    side: str = "BUY",
) -> list[str]:
    open_orders = list(
        db.scalars(
            select(Order).where(
                Order.account_id == account.id,
                Order.tenant_id == account.tenant_id,
                Order.state.in_(("QUEUED", "PARTIAL", "SUBMITTED")),
            )
        )
    )
    open_orders = [order for order in open_orders if order.id != excluding and order.side == "BUY"]
    positions = list(
        db.scalars(
            select(Position).where(
                Position.account_id == account.id, Position.tenant_id == account.tenant_id
            )
        )
    )
    reserved = sum((o.quantity * o.price for o in open_orders), Decimal(0))
    agent_used = sum((p.cost for p in positions if p.agent_id == agent.id), Decimal(0))
    agent_used += sum(
        (o.quantity * o.price for o in open_orders if o.agent_id == agent.id), Decimal(0)
    )
    version = db.get(StrategyVersion, agent.strategy_id)
    source = db.get(StrategySource, agent.strategy_id)
    profile = db.scalar(select(Profile).where(Profile.tenant_id == account.tenant_id))
    eligible = bool(profile and assess(ProfileInput(**profile.answers))["eligible"])
    price, quote_time, max_age = quote(db, agent.symbol)
    timestamp = now()
    roll_day(account, timestamp)
    exposure = sum((p.cost for p in positions), Decimal(0))
    equity = wallet(account, agent.mode) + exposure
    peak = account.equity_peak or equity
    drawdown = (peak - equity) / peak if peak else Decimal(0)
    window = db.scalar(
        select(func.count())
        .select_from(Order)
        .where(
            Order.tenant_id == account.tenant_id,
            Order.created_at >= timestamp - timedelta(seconds=60),
        )
    )
    symbol_exposure = sum((p.cost for p in positions if p.symbol == agent.symbol), Decimal(0))
    available = bool(version and version.status in EXECUTABLE)
    if source is not None and version is not None:
        digest = hashlib.sha256(source.source.encode()).hexdigest()
        available = available and digest == version.code_hash
    instrument = db.scalar(select(Instrument).where(Instrument.symbol == agent.symbol))
    kind = instrument.kind if instrument is not None else "spot"
    margin_rate = instrument.margin_rate if instrument is not None else None
    reference = None
    if account.price_band is not None:
        closes = list(
            db.scalars(
                select(Candle.close)
                .join(Instrument, Instrument.id == Candle.instrument_id)
                .where(Instrument.symbol == agent.symbol, Candle.complete.is_(True))
                .order_by(Candle.open_time.desc())
                .limit(2)
            )
        )
        reference = closes[1] if len(closes) > 1 else None
    held = next(
        (item for item in positions if item.agent_id == agent.id and item.symbol == agent.symbol),
        None,
    )
    liquidation = None
    position_side = "BUY"
    if kind == "future" and held is not None and held.quantity != 0 and margin_rate:
        position_side = "BUY" if held.quantity > 0 else "SELL"
        entry = abs(held.cost / held.quantity)
        liquidation = liquidation_price(entry, kind, position_side, margin_rate)
    reasons = evaluate(
        RiskContext(
            quantity=quantity,
            price=price,
            cash=wallet(account, agent.mode),
            reserved=reserved,
            exposure=exposure,
            agent_exposure=agent_used,
            agent_capital=agent.capital,
            max_order=account.max_order,
            max_exposure=account.max_exposure,
            killed=account.killed,
            monitoring=agent.state == "MONITORING",
            strategy_available=available,
            eligible=eligible,
            quote_time=quote_time,
            now=timestamp,
            max_age_seconds=max_age,
            day_pnl=account.day_pnl or Decimal(0),
            max_daily_loss=account.max_daily_loss,
            drawdown=drawdown,
            max_drawdown=account.max_drawdown,
            orders_in_window=int(window or 0),
            max_orders_in_window=account.max_orders_per_minute,
            reference_price=reference,
            price_band=account.price_band,
            symbol_exposure=symbol_exposure,
            max_symbol_exposure=account.max_symbol_exposure,
            side=side,
            kind=kind,
            margin_rate=margin_rate,
            liquidation=liquidation,
            mark=price if liquidation is not None else None,
            position_side=position_side,
        )
    )
    db.add(
        RiskDecision(
            tenant_id=agent.tenant_id,
            agent_id=agent.id,
            approved=not reasons,
            reasons=reasons,
            stage=stage,
        )
    )
    return reasons
