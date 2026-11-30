from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class RiskContext:
    quantity: Decimal
    price: Decimal
    cash: Decimal
    reserved: Decimal
    exposure: Decimal
    agent_exposure: Decimal
    agent_capital: Decimal
    max_order: Decimal
    max_exposure: Decimal
    killed: bool
    monitoring: bool
    strategy_available: bool
    eligible: bool
    quote_time: datetime
    now: datetime
    max_age_seconds: int = 30


def evaluate(ctx: RiskContext) -> list[str]:
    reasons = []
    value = ctx.quantity * ctx.price
    checks = [
        (ctx.quantity <= 0 or ctx.price <= 0, "INVALID_NOTIONAL"),
        (ctx.killed, "KILL_SWITCH"),
        (not ctx.monitoring, "AGENT_NOT_MONITORING"),
        (not ctx.strategy_available, "STRATEGY_UNAVAILABLE"),
        (not ctx.eligible, "NOT_ELIGIBLE"),
        (value > ctx.max_order, "ORDER_LIMIT"),
        (value + ctx.reserved > ctx.cash, "INSUFFICIENT_CASH"),
        (value + ctx.reserved + ctx.exposure > ctx.max_exposure, "ACCOUNT_EXPOSURE"),
        (value + ctx.agent_exposure > ctx.agent_capital, "AGENT_CAPITAL"),
    ]
    for blocked, reason in checks:
        if blocked:
            reasons.append(reason)
    age = (ctx.now - ctx.quote_time).total_seconds()
    if age < 0 or age > ctx.max_age_seconds:
        reasons.append("STALE_MARKET_DATA")
    return reasons
