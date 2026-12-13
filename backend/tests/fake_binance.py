"""Binance spot emulated below the real ccxt client.

`FakeBinance` is the real `ccxt.binance` with only its HTTP transport replaced, so request
building, signing, response parsing and the error mapping are the ones ccxt ships. It is meant
to be handed to the real `CcxtBroker(client=...)`. No socket is ever opened.
"""

import json
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import ccxt

from app.adapters.brokers import CcxtBroker

OPEN = ("NEW", "PARTIALLY_FILLED")
TESTNET = "testnet.binance.vision"
PRODUCTION = "api.binance.com"
MARKETS = {
    "BTCUSDT": ("BTC", "USDT"),
    "ETHUSDT": ("ETH", "USDT"),
}


def _market(symbol: str, base: str, quote: str) -> dict:
    return {
        "symbol": symbol,
        "status": "TRADING",
        "baseAsset": base,
        "baseAssetPrecision": 8,
        "quoteAsset": quote,
        "quotePrecision": 8,
        "quoteAssetPrecision": 8,
        "orderTypes": ["LIMIT", "MARKET"],
        "isSpotTradingAllowed": True,
        "isMarginTradingAllowed": False,
        "filters": [
            {
                "filterType": "PRICE_FILTER",
                "minPrice": "0.01",
                "maxPrice": "1000000",
                "tickSize": "0.01",
            },
            {
                "filterType": "LOT_SIZE",
                "minQty": "0.00001",
                "maxQty": "9000",
                "stepSize": "0.00001",
            },
            {
                "filterType": "NOTIONAL",
                "minNotional": "5",
                "maxNotional": "9000000",
                "applyMinToMarket": True,
            },
        ],
        "permissions": ["SPOT"],
    }


class FakeBinance(ccxt.binance):
    def __init__(self, balances: dict[str, str] | None = None, sandbox: bool = True):
        """`sandbox=False` emulates production: every request must then go to the production
        host, exactly as the testnet one must go to the testnet."""
        super().__init__(
            {
                "apiKey": "test-key",
                "secret": "test-secret",
                "enableRateLimit": False,
                "options": {
                    "defaultType": "spot",
                    "fetchMarkets": {"types": ["spot"]},
                    "fetchCurrencies": False,
                    "fetchMargins": False,
                },
            }
        )
        if sandbox:
            self.set_sandbox_mode(True)
        self.host = TESTNET if sandbox else PRODUCTION
        self.restrictions: object = {
            "ipRestrict": False,
            "createTime": 1,
            "enableReading": True,
            "enableSpotAndMarginTrading": True,
            "enableWithdrawals": False,
            "enableInternalTransfer": False,
            "enableMargin": False,
            "enableFutures": False,
        }
        self.last: dict[str, str] = {}
        self.wallet = {
            asset: Decimal(amount) for asset, amount in (balances or {"USDT": "10000"}).items()
        }
        self.book: dict[str, dict] = {}
        self.trades: list[dict] = []
        self.requests: list[tuple[str, str, dict]] = []
        self.plans: list[dict] = []
        self.down = False
        self.quotes: dict[str, str | None] = {}
        self._serial = 0

    # ---- test controls -------------------------------------------------

    def fail(self, method: str, path: str, error: Exception, after: bool = False) -> None:
        """Raise `error` on the next matching request; `after` lets the exchange process it
        first, like a reply lost on the way back."""
        self.plans.append({"method": method, "path": path, "error": error, "after": after})

    def refuse(self, method: str, path: str, code: int, message: str) -> None:
        """Answer the next matching request with a Binance error body."""
        self.plans.append({"method": method, "path": path, "refusal": (code, message)})

    def before(self, method: str, path: str, action) -> None:
        """Run `action` right before the exchange handles the next matching request."""
        self.plans.append({"method": method, "path": path, "action": action})

    def count(self, method: str, path: str) -> int:
        return sum(1 for verb, route, _ in self.requests if verb == method and route == path)

    def fill(
        self,
        client_order_id: str,
        quantity: str,
        price: str | None = None,
        commission: str = "0",
        asset: str | None = None,
    ) -> None:
        order = self.book[client_order_id]
        base, quote = MARKETS[order["symbol"]]
        amount = Decimal(quantity)
        paid = Decimal(price or order["price"])
        fee = Decimal(commission)
        asset = asset or quote
        order["executedQty"] = str(Decimal(order["executedQty"]) + amount)
        order["cummulativeQuoteQty"] = str(Decimal(order["cummulativeQuoteQty"]) + amount * paid)
        done = Decimal(order["executedQty"]) >= Decimal(order["origQty"])
        order["status"] = "FILLED" if done else "PARTIALLY_FILLED"
        sign = 1 if order["side"] == "BUY" else -1
        self._move(base, sign * amount)
        self._move(quote, -sign * amount * paid)
        self._move(asset, -fee)
        self._serial += 1
        self.trades.append(
            {
                "symbol": order["symbol"],
                "id": self._serial,
                "orderId": order["orderId"],
                "price": str(paid),
                "qty": str(amount),
                "quoteQty": str(amount * paid),
                "commission": str(fee),
                "commissionAsset": asset,
                "time": self._serial,
                "isBuyer": order["side"] == "BUY",
                "isMaker": True,
                "isBestMatch": True,
            }
        )

    def end(self, client_order_id: str, status: str) -> None:
        """Close an order from the exchange side: CANCELED, EXPIRED or REJECTED."""
        self.book[client_order_id]["status"] = status

    def _move(self, asset: str, delta: Decimal) -> None:
        self.wallet[asset] = self.wallet.get(asset, Decimal(0)) + delta

    # ---- transport -----------------------------------------------------

    def fetch(self, url, method="GET", headers=None, body=None):
        parts = urlsplit(url)
        params = {key: values[0] for key, values in parse_qs(parts.query).items()}
        params.update({key: values[0] for key, values in parse_qs(body or "").items()})
        path = "/" + parts.path.rsplit("/", 1)[-1]
        assert parts.netloc == self.host, url
        self.requests.append((method, path, params))
        if self.down:
            raise ccxt.NetworkError("binance GET " + url)
        plan = next(
            (item for item in self.plans if item["method"] == method and item["path"] == path),
            None,
        )
        if plan is not None:
            self.plans.remove(plan)
            if "action" in plan:
                plan["action"]()
            elif "refusal" in plan:
                self._refuse(url, method, headers, *plan["refusal"])
            elif not plan["after"]:
                raise plan["error"]
        answer = self._answer(url, method, headers, path, params)
        if plan is not None and plan.get("after"):
            raise plan["error"]
        return answer

    def _refuse(self, url, method, headers, code: int, message: str):
        text = json.dumps({"code": code, "msg": message})
        self.handle_errors(
            400, "Bad Request", url, method, headers, text, json.loads(text), None, None
        )
        raise AssertionError("ccxt accepted a Binance error body")

    def _answer(self, url, method, headers, path: str, params: dict):
        if path == "/24hr":
            symbol = params.get("symbol", "")
            if symbol not in MARKETS:
                self._refuse(url, method, headers, -1121, "Invalid symbol.")
            price = self.quotes[symbol] if symbol in self.quotes else "100"
            if not price:
                return {"symbol": symbol}
            return {
                "symbol": symbol,
                "priceChange": "0",
                "priceChangePercent": "0",
                "weightedAvgPrice": price,
                "lastPrice": price,
                "openPrice": price,
                "highPrice": price,
                "lowPrice": price,
                "volume": "1",
                "quoteVolume": price,
                "bidPrice": price,
                "askPrice": price,
                "openTime": 1,
                "closeTime": 2,
                "count": 1,
            }
        if path == "/exchangeInfo":
            return {
                "timezone": "UTC",
                "serverTime": 1,
                "rateLimits": [],
                "exchangeFilters": [],
                "symbols": [_market(symbol, *assets) for symbol, assets in MARKETS.items()],
            }
        if path == "/apiRestrictions":
            assert self.host == PRODUCTION, "key permissions only exist in production"
            return self.restrictions
        if path == "/account":
            return {
                "balances": [
                    {"asset": asset, "free": str(amount), "locked": "0"}
                    for asset, amount in self.wallet.items()
                ]
            }
        if path == "/openOrders":
            return [
                dict(order)
                for order in self.book.values()
                if order["status"] in OPEN and order["symbol"] == params.get("symbol")
            ]
        if path == "/myTrades":
            return [
                dict(trade)
                for trade in self.trades
                if trade["symbol"] == params["symbol"]
                and str(trade["orderId"]) == str(params.get("orderId", trade["orderId"]))
            ]
        if path == "/order" and method == "POST":
            client_id = params["newClientOrderId"]
            if client_id in self.book:
                self._refuse(url, method, headers, -2010, "Duplicate order sent.")
            self._serial += 1
            self.book[client_id] = {
                "symbol": params["symbol"],
                "orderId": self._serial,
                "clientOrderId": client_id,
                "transactTime": self._serial,
                "time": self._serial,
                "updateTime": self._serial,
                "price": params.get("price", "0"),
                "origQty": params["quantity"],
                "executedQty": "0",
                "cummulativeQuoteQty": "0",
                "status": "NEW",
                "timeInForce": params.get("timeInForce", "GTC"),
                "type": params["type"],
                "side": params["side"],
                "isWorking": True,
            }
            if params["type"] == "MARKET":
                # A market order takes the whole quantity at the last traded price at once.
                assert "price" not in params, "a market order carries no price"
                self.fill(client_id, params["quantity"], self.last.get(params["symbol"], "100"))
            return {**self.book[client_id], "fills": []}
        order = self.book.get(params.get("origClientOrderId", ""))
        if path == "/order" and method == "GET":
            if order is None:
                self._refuse(url, method, headers, -2013, "Order does not exist.")
            return dict(order)
        if path == "/order" and method == "DELETE":
            if order is None or order["status"] not in OPEN:
                self._refuse(url, method, headers, -2011, "Unknown order sent.")
            order["status"] = "CANCELED"
            return dict(order)
        raise AssertionError(f"Unexpected request {method} {url}")


def paper_broker(exchange: FakeBinance) -> CcxtBroker:
    return CcxtBroker(client=exchange)


def live_broker(exchange: FakeBinance) -> CcxtBroker:
    """The real adapter in LIVE mode over an emulated production exchange."""
    return CcxtBroker(client=exchange, testnet=False)
