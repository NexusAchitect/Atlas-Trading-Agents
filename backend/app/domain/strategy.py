from decimal import Decimal

STRATEGY_ID = "synthetic-trend-v1"


def signal(closes: list[Decimal]) -> str:
    """Research fixture using completed bars, not a live-approved strategy."""
    if len(closes) < 6:
        return "HOLD"
    fast, slow = sum(closes[-3:]) / Decimal(3), sum(closes[-6:]) / Decimal(6)
    return "BUY" if fast > slow else "HOLD"


def on_bar(bars: list[dict], position: dict) -> list[dict]:
    """Same moving-average fixture behind the strategy interface. Includes an exit."""
    closes = [Decimal(str(bar["close"])) for bar in bars]
    decision = signal(closes)
    quantity = Decimal(str(position.get("quantity", "0")))
    if decision == "BUY" and quantity == 0:
        return [{"side": "BUY", "quantity": "1"}]
    if decision == "HOLD" and quantity > 0:
        return [{"side": "SELL", "quantity": str(quantity)}]
    return []
