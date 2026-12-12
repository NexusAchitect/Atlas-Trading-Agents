from decimal import Decimal


def initial_margin(notional: Decimal, kind: str, margin_rate: Decimal | None) -> Decimal:
    if kind == "spot" or not margin_rate:
        return notional
    return notional * margin_rate


def liquidation_price(entry: Decimal, kind: str, side: str, margin_rate: Decimal) -> Decimal | None:
    if kind != "future":
        return None
    move = entry * margin_rate
    if side == "BUY":
        return entry - move
    return entry + move


def pearson(left: list[Decimal], right: list[Decimal]) -> Decimal:
    size = min(len(left), len(right))
    if size < 3:
        return Decimal(0)
    xs, ys = left[-size:], right[-size:]
    mean_x = sum(xs, Decimal(0)) / size
    mean_y = sum(ys, Decimal(0)) / size
    cov = sum(((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True)), Decimal(0))
    var_x = sum(((x - mean_x) ** 2 for x in xs), Decimal(0))
    var_y = sum(((y - mean_y) ** 2 for y in ys), Decimal(0))
    if var_x == 0 or var_y == 0:
        return Decimal(0)
    return cov / (var_x.sqrt() * var_y.sqrt())


def as_returns(values: list[Decimal]) -> list[Decimal]:
    if len(values) < 3 or not all(item > 1 for item in values):
        return values
    returns = []
    for prev, nxt in zip(values, values[1:], strict=False):
        returns.append((nxt - prev) / prev if prev else Decimal(0))
    return returns


def allocation_ok(
    weights: dict[str, Decimal], series: dict[str, list[Decimal]], limit: Decimal
) -> list[str]:
    reasons = []
    total = sum(weights.values(), Decimal(0))
    if total > 1:
        reasons.append("WEIGHTS")
    names = [name for name, weight in weights.items() if weight > 0]
    for index, left in enumerate(names):
        for right in names[index + 1 :]:
            left_series = as_returns(list(series.get(left, [])))
            right_series = as_returns(list(series.get(right, [])))
            if pearson(left_series, right_series) > limit:
                reasons.append("CORRELATION")
                return reasons
    return reasons
