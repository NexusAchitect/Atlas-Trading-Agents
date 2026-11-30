from decimal import Decimal

STRATEGY_ID = "synthetic-trend-v1"


def signal(closes: list[Decimal]) -> str:
    """Research fixture using completed bars, not a live-approved strategy."""
    if len(closes) < 6:
        return "HOLD"
    fast, slow = sum(closes[-3:]) / Decimal(3), sum(closes[-6:]) / Decimal(6)
    return "BUY" if fast > slow else "HOLD"
