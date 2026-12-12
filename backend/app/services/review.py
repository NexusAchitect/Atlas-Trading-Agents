from decimal import Decimal

from app.services.memory import add_lesson


def slippage_bps(expected: Decimal, realized: Decimal) -> Decimal:
    if expected <= 0:
        return Decimal(0)
    return abs(realized - expected) / expected * Decimal(10000)


def post_trade(
    db,
    tenant: str,
    context: dict,
    expected: Decimal,
    realized: Decimal,
    limit: Decimal = Decimal(25),
):
    bps = slippage_bps(expected, realized)
    lesson = None
    if bps > limit:
        lesson = add_lesson(
            db,
            tenant,
            "guidance",
            context,
            "Slippage acima da tolerância",
            f"{bps} bps",
            "review the exit price",
            "live",
        )
    return {"slippage_bps": bps, "lesson": lesson is not None}
