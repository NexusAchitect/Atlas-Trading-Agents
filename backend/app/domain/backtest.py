import random
from decimal import ROUND_CEILING, Decimal

from app.domain.approval import Policy, judge, max_drawdown, monte_carlo
from app.domain.portfolio import initial_margin
from app.domain.strategy import on_bar


def _price(bar: dict) -> Decimal:
    return Decimal(str(bar["close"]))


def regime_label(bars: list[dict]) -> str:
    if len(bars) < 3:
        return "range"
    returns = []
    for prev, nxt in zip(bars, bars[1:], strict=False):
        left, right = _price(prev), _price(nxt)
        returns.append((right - left) / left if left else Decimal(0))
    average = sum(returns, Decimal(0)) / Decimal(len(returns))
    if average > Decimal("0.002"):
        return "up"
    if average < Decimal("-0.002"):
        return "down"
    return "range"


def run(
    bars: list[dict],
    fee_bps: Decimal = Decimal(10),
    slippage_bps: Decimal = Decimal(5),
    strategy=on_bar,
    stop_pct: Decimal | None = None,
    target_pct: Decimal | None = None,
    max_hold_bars: int | None = None,
    kind: str = "spot",
    margin_rate: Decimal | None = None,
) -> dict:
    cash = Decimal("100000")
    quantity = Decimal(0)
    cost = Decimal(0)
    held = 0
    entry_px = Decimal(0)
    pnls: list[Decimal] = []
    returns: list[Decimal] = []
    trip_notional = Decimal(0)
    trip_pnl = Decimal(0)
    equity: list[Decimal] = []
    lengths: list[int] = []
    had_exit = False
    for index, _bar in enumerate(bars):
        window = bars[: index + 1]
        lengths.append(len(window))
        price = _price(window[-1])
        slip = price * slippage_bps / Decimal(10000)
        intents = list(strategy(window, {"quantity": str(quantity)}))
        if quantity != 0:
            held += 1
            entry = abs(cost / quantity)
            force = False
            if stop_pct is not None and (
                (quantity > 0 and price <= entry * (1 - stop_pct))
                or (quantity < 0 and price >= entry * (1 + stop_pct))
            ):
                force = True
            elif target_pct is not None and (
                (quantity > 0 and price >= entry * (1 + target_pct))
                or (quantity < 0 and price <= entry * (1 - target_pct))
            ):
                force = True
            elif max_hold_bars is not None and held >= max_hold_bars:
                force = True
            if force:
                intents.append(
                    {
                        "side": "SELL" if quantity > 0 else "BUY",
                        "quantity": str(abs(quantity)),
                    }
                )
        for intent in intents:
            side = str(intent.get("side", ""))
            requested = Decimal(str(intent.get("quantity", "0")))
            if requested <= 0:
                continue
            if side == "BUY" and quantity == 0:
                fill = price + slip
                fee = fill * requested * fee_bps / Decimal(10000)
                notion = fill * requested
                quantity = requested
                cost = (
                    initial_margin(notion, kind, margin_rate) + fee
                    if kind == "future"
                    else notion + fee
                )
                cash -= cost
                entry_px = fill
                held = 0
                trip_notional, trip_pnl = notion, Decimal(0)
            elif side == "BUY" and kind == "future" and quantity < 0:
                had_exit = True
                fill = price + slip
                covered = min(requested, abs(quantity))
                fee = fill * covered * fee_bps / Decimal(10000)
                basis = cost * covered / abs(quantity)
                pnl = basis - fill * covered - fee
                pnls.append(pnl)
                trip_pnl += pnl
                cash += basis
                cash -= fill * covered + fee
                quantity += covered
                cost -= basis
                if quantity == 0:
                    cost = Decimal(0)
                    held = 0
                    returns.append(trip_pnl / trip_notional if trip_notional else Decimal(0))
                    trip_notional, trip_pnl = Decimal(0), Decimal(0)
            elif side == "SELL" and quantity > 0 and kind == "future":
                had_exit = True
                fill = price - slip
                sold = min(requested, quantity)
                fee = fill * sold * fee_bps / Decimal(10000)
                released = cost * sold / quantity
                pnl = (fill - entry_px) * sold - fee
                pnls.append(pnl)
                trip_pnl += pnl
                cash += released + pnl
                quantity -= sold
                cost -= released
                if quantity == 0:
                    cost = Decimal(0)
                    held = 0
                    returns.append(trip_pnl / trip_notional if trip_notional else Decimal(0))
                    trip_notional, trip_pnl = Decimal(0), Decimal(0)
            elif side == "SELL" and quantity > 0:
                had_exit = True
                fill = price - slip
                sold = min(requested, quantity)
                fee = fill * sold * fee_bps / Decimal(10000)
                proceeds = fill * sold - fee
                basis = cost * sold / quantity
                pnls.append(proceeds - basis)
                trip_pnl += proceeds - basis
                cash += proceeds
                quantity -= sold
                cost -= basis
                if quantity == 0:
                    cost = Decimal(0)
                    held = 0
                    returns.append(trip_pnl / trip_notional if trip_notional else Decimal(0))
                    trip_notional, trip_pnl = Decimal(0), Decimal(0)
            elif kind == "future" and side == "SELL" and quantity <= 0:
                fill = price - slip
                fee = fill * requested * fee_bps / Decimal(10000)
                debit = initial_margin(fill * requested, kind, margin_rate) + fee
                quantity -= requested
                cost += debit
                entry_px = fill
                cash -= debit
                held = 0
                trip_notional += fill * requested
        equity.append(cash + quantity * price)
    return {
        "pnls": pnls,
        "returns": returns,
        "drawdown": max_drawdown(equity),
        "equity": equity[-1] if equity else cash,
        "open_quantity": quantity,
        "lengths": lengths,
        "had_exit": had_exit,
    }


def stable_under_shuffle(strategy, bars: list[dict], cut: int) -> bool:
    base = [strategy(bars[: index + 1], {"quantity": "0"}) for index in range(cut)]
    future = list(bars[cut:])
    random.Random(1).shuffle(future)  # noqa: S311
    mixed = list(bars[:cut]) + future
    again = [strategy(mixed[: index + 1], {"quantity": "0"}) for index in range(cut)]
    return base == again


def required_bars(policy: Policy) -> int:
    """Fewest bars whose last walk-forward window can hold min_trades round trips."""
    window = Decimal(2 * policy.min_trades - 6)
    return max(12, int((window / Decimal("0.3")).to_integral_value(ROUND_CEILING)))


def walk_forward(
    bars: list[dict], policy: Policy, strategy=on_bar, source: str | None = None, **stops
) -> dict:
    if len(bars) >= 8:
        cuts = [max(1, int(len(bars) * Decimal(part))) for part in ("0.5", "0.7")]
    else:
        cuts = [max(1, int(len(bars) * Decimal("0.7")))]
    from app.services.sandbox import run_series

    def _execute(sample: list[dict], **extra):
        if source is None:
            return run(sample, strategy=strategy, **stops, **extra)
        series = run_series(source, sample)

        def replay(window, position, rows=series):
            del position
            return rows[len(window) - 1]

        return run(sample, strategy=replay, **stops, **extra)

    reasons: list[str] = []
    last = _execute(bars)
    for split in cuts:
        sample = bars[max(0, split - 6) :] if len(bars) > split else bars
        test = _execute(sample)
        doubled = _execute(sample, fee_bps=Decimal(20), slippage_bps=Decimal(10))
        reasons.extend(
            judge(test["pnls"], test["drawdown"], doubled["equity"] - Decimal("100000"), policy)
        )
        if test["open_quantity"] > 0 and not test["had_exit"]:
            reasons.append("EXIT_REQUIRED")
        if test["lengths"] != list(range(1, len(test["lengths"]) + 1)):
            reasons.append("LOOKAHEAD")
        last = test
    from app.domain.scenarios import perturb

    unique = list(dict.fromkeys(reasons))
    return {
        "reasons": unique,
        "passed": not unique,
        "test": last,
        "policy": policy.version,
        "windows": len(cuts),
        "regime": regime_label(bars),
        "monte_carlo": str(monte_carlo(last["pnls"])),
        "perturbation": [list(pair) for pair in perturb(3, 6)],
    }
