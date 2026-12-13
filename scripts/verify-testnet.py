"""Manual check of the paper path against the Binance spot testnet.

Run from `backend/`, with testnet keys only:

    BINANCE_TESTNET_KEY=... BINANCE_TESTNET_SECRET=... PYTHONPATH=. \
        uv run python ../scripts/verify-testnet.py

It uses the same `CcxtBroker` the worker uses, refuses to continue unless the client is in
sandbox mode, and places two small orders: one far from the market, cancelled right away, and
one that executes. Any failed step ends the script with a non-zero exit code.
"""

import os
import sys
import time
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from app.adapters.brokers import BrokerError, BrokerOrder, CcxtBroker, OrderRequest
from app.domain.client_id import client_order_id

SYMBOL = os.environ.get("VERIFY_SYMBOL", "BTC/USDT")
FAR_FACTOR = Decimal("0.8")
CROSS_FACTOR = Decimal("1.01")
MIN_NOTIONAL = Decimal("10")
FILL_WAIT_SECONDS = 20


class Failed(RuntimeError):
    pass


def step(text: str) -> None:
    print(f"[verify-testnet] {text}", flush=True)


def require(condition: bool, text: str) -> None:
    if not condition:
        raise Failed(text)


def _number(value) -> Decimal:
    return Decimal(str(value))


def _sized(market: dict, reference: Decimal, factor: Decimal) -> tuple[Decimal, Decimal]:
    """A limit price on the tick and the smallest quantity on the lot above the minimum."""
    tick = _number(market["precision"]["price"])
    lot = _number(market["precision"]["amount"])
    price = (reference * factor / tick).to_integral_value(ROUND_FLOOR) * tick
    limits = market.get("limits") or {}
    floor = max(_number((limits.get("cost") or {}).get("min") or 0) * 2, MIN_NOTIONAL)
    quantity = (floor / price / lot).to_integral_value(ROUND_CEILING) * lot
    return max(quantity, _number((limits.get("amount") or {}).get("min") or 0)), price


def _show(label: str, order: BrokerOrder | None) -> None:
    if order is None:
        step(f"{label}: not found")
        return
    fees = {asset: str(amount) for asset, amount in order.fees.items()}
    step(
        f"{label}: state={order.state} filled={order.filled} average={order.price} "
        f"fee={order.fee} fees={fees} unpriced={list(order.unpriced)}"
    )


def _fetch(broker: CcxtBroker, client_id: str) -> BrokerOrder:
    order = broker.fetch_order(client_id, SYMBOL)
    require(order is not None, f"order {client_id} was not found at the testnet")
    assert order is not None
    return order


def far_order(broker: CcxtBroker, market: dict, last: Decimal, run: str) -> None:
    quantity, price = _sized(market, last, FAR_FACTOR)
    client_id = client_order_id("verify-testnet", f"far-{run}")
    step(f"1. sending BUY {quantity} {SYMBOL} at {price}, far from the market ({client_id})")
    _show(
        "   submit", broker.submit(OrderRequest(client_id, SYMBOL, "BUY", quantity, price, "PAPER"))
    )
    seen = _fetch(broker, client_id)
    _show("   fetch", seen)
    require(seen.state == "SUBMITTED", f"expected SUBMITTED, got {seen.state}")
    listed = [item.client_order_id for item in broker.open_orders([SYMBOL])]
    require(client_id in listed, "the order is not among the open orders")
    step("2. cancelling it")
    broker.cancel(client_id, SYMBOL)
    gone = _fetch(broker, client_id)
    _show("   fetch", gone)
    require(gone.state == "CANCELLED", f"expected CANCELLED, got {gone.state}")
    listed = [item.client_order_id for item in broker.open_orders([SYMBOL])]
    require(client_id not in listed, "the cancelled order is still open")


def executable_order(broker: CcxtBroker, market: dict, last: Decimal, run: str) -> None:
    quantity, price = _sized(market, last, CROSS_FACTOR)
    client_id = client_order_id("verify-testnet", f"fill-{run}")
    before = broker.balances()
    step(f"3. sending BUY {quantity} {SYMBOL} at {price}, above the market ({client_id})")
    _show(
        "   submit", broker.submit(OrderRequest(client_id, SYMBOL, "BUY", quantity, price, "PAPER"))
    )
    done = _fetch(broker, client_id)
    deadline = time.monotonic() + FILL_WAIT_SECONDS
    while done.state in ("SUBMITTED", "PARTIAL") and time.monotonic() < deadline:
        time.sleep(1)
        done = _fetch(broker, client_id)
    _show("   fetch", done)
    if done.state != "FILLED":
        broker.cancel(client_id, SYMBOL)
        raise Failed(f"expected FILLED within {FILL_WAIT_SECONDS}s, got {done.state}")
    require(done.filled == quantity, f"filled {done.filled}, expected {quantity}")
    after = broker.balances()
    base, quote = market["base"], market["quote"]
    for asset in (quote, base):
        was, held = before.get(asset, Decimal(0)), after.get(asset, Decimal(0))
        step(f"   balance {asset}: {was} -> {held} ({held - was:+})")
    require(after.get(base, Decimal(0)) > before.get(base, Decimal(0)), f"{base} did not grow")
    require(after.get(quote, Decimal(0)) < before.get(quote, Decimal(0)), f"{quote} did not drop")
    if done.unpriced:
        step(f"   fee charged in {list(done.unpriced)}: Atlas books 0 and audits it")


def main() -> int:
    key = os.environ.get("BINANCE_TESTNET_KEY", "")
    secret = os.environ.get("BINANCE_TESTNET_SECRET", "")
    if not key or not secret:
        step("BINANCE_TESTNET_KEY and BINANCE_TESTNET_SECRET are required")
        return 2
    broker = CcxtBroker(key, secret, testnet=True)
    try:
        require(broker.sandboxed(), "sandbox mode is not active; refusing to continue")
        exchange = broker.client
        step(f"0. sandbox active: {exchange.urls['api']['private']}")
        exchange.load_markets()
        market = exchange.market(SYMBOL)
        last = _number(exchange.fetch_ticker(SYMBOL)["last"])
        step(f"   {SYMBOL} last price {last}; balances {broker.balances()}")
        run = str(int(time.time()))
        far_order(broker, market, last, run)
        executable_order(broker, market, last, run)
    except (Failed, BrokerError) as error:
        step(f"FAILED: {error}")
        return 1
    except Exception as error:
        step(f"FAILED: {type(error).__name__}: {error}")
        return 1
    step("OK: sent, followed, cancelled and filled on the testnet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
