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
    day_pnl: Decimal = Decimal(0)
    max_daily_loss: Decimal | None = None
    drawdown: Decimal = Decimal(0)
    max_drawdown: Decimal | None = None
    orders_in_window: int = 0
    max_orders_in_window: int | None = None
    reference_price: Decimal | None = None
    price_band: Decimal | None = None
    symbol_exposure: Decimal = Decimal(0)
    max_symbol_exposure: Decimal | None = None
    side: str = "BUY"
    kind: str = "spot"
    margin_rate: Decimal | None = None
    liquidation: Decimal | None = None
    mark: Decimal | None = None
    position_side: str = "BUY"


def evaluate(ctx: RiskContext) -> list[str]:
    reasons = []
    value = ctx.quantity * ctx.price
    charged = value * ctx.margin_rate if ctx.kind == "future" and ctx.margin_rate else value
    checks = [
        (ctx.quantity <= 0 or ctx.price <= 0, "INVALID_NOTIONAL"),
        (ctx.killed, "KILL_SWITCH"),
        (not ctx.monitoring, "AGENT_NOT_MONITORING"),
        (not ctx.strategy_available, "STRATEGY_UNAVAILABLE"),
        (not ctx.eligible, "NOT_ELIGIBLE"),
        (value > ctx.max_order, "ORDER_LIMIT"),
        (ctx.side == "BUY" and charged + ctx.reserved > ctx.cash, "INSUFFICIENT_CASH"),
        (
            ctx.side == "BUY" and charged + ctx.reserved + ctx.exposure > ctx.max_exposure,
            "ACCOUNT_EXPOSURE",
        ),
        (ctx.side == "BUY" and charged + ctx.agent_exposure > ctx.agent_capital, "AGENT_CAPITAL"),
    ]
    for blocked, reason in checks:
        if blocked:
            reasons.append(reason)
    age = (ctx.now - ctx.quote_time).total_seconds()
    if age < 0 or age > ctx.max_age_seconds:
        reasons.append("STALE_MARKET_DATA")
    if ctx.max_daily_loss is not None and ctx.day_pnl < -ctx.max_daily_loss:
        reasons.append("DAILY_LOSS")
    if ctx.max_drawdown is not None and ctx.drawdown > ctx.max_drawdown:
        reasons.append("DRAWDOWN")
    if ctx.max_orders_in_window is not None and ctx.orders_in_window >= ctx.max_orders_in_window:
        reasons.append("ORDER_RATE")
    if ctx.reference_price is not None and ctx.price_band is not None:
        drift = abs(ctx.price - ctx.reference_price)
        if drift > ctx.price_band:
            reasons.append("PRICE_BAND")
    if (
        ctx.max_symbol_exposure is not None
        and value + ctx.symbol_exposure > ctx.max_symbol_exposure
    ):
        reasons.append("CONCENTRATION")
    if ctx.kind == "future" and ctx.liquidation is not None and ctx.mark is not None:
        breached = (ctx.position_side == "BUY" and ctx.mark <= ctx.liquidation) or (
            ctx.position_side == "SELL" and ctx.mark >= ctx.liquidation
        )
        if breached:
            reasons.append("LIQUIDATION")
    return reasons
