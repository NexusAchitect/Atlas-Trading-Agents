from decimal import Decimal

from app.domain.approval import Policy, profit_factor
from app.domain.backtest import CASH, FEE_BPS, SLIPPAGE_BPS, final_window

EXITS = ("stop_pct", "target_pct", "max_hold_bars")


def terms(policy: Policy, bars: int) -> list[str]:
    """The approval policy in numbers the generator can plan a trade frequency against."""
    window = final_window(bars)
    every = max(1, window // policy.min_trades)
    trip = 2 * (FEE_BPS + SLIPPAGE_BPS)
    doubled = " and a positive result with doubled costs" if policy.require_doubled_cost else ""
    return [
        f"Approval policy {policy.version}, on the {bars} bars available: every walk-forward test "
        f"window, including the last one of {window} bars, needs at least {policy.min_trades} "
        f"closed trades. That is one entry and its exit every {every} bars on average, so "
        f"max_hold_bars must stay well below {every} and the entry must fire again soon after "
        "an exit.",
        f"It also needs profit factor of {policy.min_profit_factor} or more, drawdown of at most "
        f"{policy.max_drawdown}{doubled}.",
        f"Each fill pays {FEE_BPS} bps of fee and {SLIPPAGE_BPS} bps of slippage, {trip} bps per "
        f"round trip and {2 * trip} bps with doubled costs: the average trade must earn more "
        f"than {2 * trip} bps.",
        "Too few trades is rejected as MIN_TRADES whatever the profit. Prefer a frequent entry "
        "signal with one or two filters that overlap over stacked conditions, and exits that "
        "free the position fast: a short max_hold_bars, with stop and target near the move "
        "expected in that time.",
    ]


def scorecard(result: dict, params: dict) -> str:
    """Trades, profit factor, drawdown and return of the last test window, and the exits used."""
    parts = []
    if "pnls" in result:
        pnls = [Decimal(str(item)) for item in result["pnls"]]
        parts.append(f"{len(pnls)} trades in the last window")
        parts.append(f"profit factor {profit_factor(pnls):.2f}")
    if "drawdown" in result:
        parts.append(f"drawdown {Decimal(str(result['drawdown'])):.3f}")
    if "equity" in result:
        parts.append(f"return {Decimal(str(result['equity'])) / CASH - 1:+.4f}")
    parts += [f"{key} {params[key]}" for key in EXITS if params.get(key) not in (None, "")]
    return "; ".join(parts)
