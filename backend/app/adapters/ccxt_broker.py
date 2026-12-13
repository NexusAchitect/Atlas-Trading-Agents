from collections.abc import Sequence
from decimal import Decimal
from urllib.parse import urlsplit

from app.adapters.base import (
    UNKNOWN_FEE,
    BrokerAdapter,
    BrokerError,
    BrokerOrder,
    BrokerRejected,
    BrokerUnavailable,
    DuplicateOrder,
    OrderMissing,
    OrderRequest,
)

TESTNET_HOST = "testnet.binance.vision"
PRODUCTION_HOST = "api.binance.com"
FILTER_MARKERS = ("Filter failure", "LOT_SIZE", "PRICE_FILTER", "NOTIONAL", "Precision is over")
DUPLICATE_MARKERS = ("Duplicate order", "-4116")
FINAL_STATES = {
    "closed": "FILLED",
    "canceled": "CANCELLED",
    "expired": "EXPIRED",
    "rejected": "REJECTED",
}


def order_state(status: str, filled: Decimal) -> str:
    """Atlas state for a ccxt status; anything not final is still working at the broker."""
    final = FINAL_STATES.get(status)
    if final is not None:
        return final
    return "PARTIAL" if filled > 0 else "SUBMITTED"


def translate(error: Exception) -> Exception:
    import ccxt

    if isinstance(error, BrokerError):
        return error
    text = str(error)
    detail = text[:300]
    if isinstance(error, ccxt.OperationFailed) or not isinstance(error, ccxt.BaseError):
        return BrokerUnavailable(detail)
    if isinstance(error, ccxt.OrderNotFound):
        return OrderMissing(detail)
    if isinstance(error, ccxt.DuplicateOrderId) or any(item in text for item in DUPLICATE_MARKERS):
        return DuplicateOrder(detail)
    if isinstance(error, ccxt.BadSymbol):
        return BrokerRejected("UNKNOWN_SYMBOL", detail)
    if any(item in text for item in FILTER_MARKERS):
        return BrokerRejected("EXCHANGE_FILTER", detail)
    if isinstance(error, ccxt.InsufficientFunds):
        return BrokerRejected("INSUFFICIENT_FUNDS", detail)
    if isinstance(error, ccxt.AuthenticationError):
        return BrokerRejected("BROKER_AUTH", detail)
    return BrokerRejected("BROKER_REJECTED", detail)


def _number(value) -> Decimal:
    return Decimal(0) if value in (None, "") else Decimal(str(value))


def _pair(symbol: str) -> tuple[str, str]:
    base, _, quote = symbol.split(":")[0].partition("/")
    return base, quote


def _listed_fees(row: dict) -> list[dict]:
    return list(row.get("fees") or ([row["fee"]] if row.get("fee") else []))


def _outside(value: Decimal, bounds: dict | None) -> bool:
    low, high = (bounds or {}).get("min"), (bounds or {}).get("max")
    return (low is not None and value < _number(low)) or (
        high is not None and value > _number(high)
    )


def _precise(convert, symbol: str, value: Decimal) -> str | None:
    """The value in the exchange's precision, or None when it cannot be expressed in it."""
    import ccxt

    try:
        return str(convert(symbol, str(value)))
    except ccxt.BaseError:
        return None


class CcxtBroker(BrokerAdapter):
    name = "binance"

    def __init__(self, key: str = "", secret: str = "", testnet: bool = True, client=None):
        self.key = key
        self.secret = secret
        self.testnet = testnet
        self.client = client

    def _connect(self):
        if not self.key:
            raise BrokerUnavailable("Binance credentials are missing")
        import ccxt

        exchange = ccxt.binance(
            {
                "apiKey": self.key,
                "secret": self.secret,
                "enableRateLimit": True,
                "options": {
                    "defaultType": "spot",
                    "fetchMarkets": {"types": ["spot"]},
                    "fetchCurrencies": False,
                    "fetchMargins": False,
                },
            }
        )
        if self.testnet:
            exchange.set_sandbox_mode(True)
        return exchange

    def _exchange(self):
        if self.client is None:
            self.client = self._connect()
        return self.client

    def environment(self) -> str:
        """The only order mode this connection was built for."""
        return "PAPER" if self.testnet else "LIVE"

    def serves(self, mode: str) -> bool:
        return mode == self.environment()

    def _target(self) -> tuple[bool, str | None]:
        exchange = self._exchange()
        private = str((getattr(exchange, "urls", {}).get("api") or {}).get("private", ""))
        return bool(getattr(exchange, "isSandboxModeEnabled", False)), urlsplit(private).hostname

    def sandboxed(self) -> bool:
        """True only when the client is in sandbox mode and its private API is the testnet."""
        sandbox, host = self._target()
        return sandbox and host == TESTNET_HOST

    def production(self) -> bool:
        """True only when the client is out of sandbox mode and its private API is production."""
        sandbox, host = self._target()
        return not sandbox and host == PRODUCTION_HOST

    def _admit(self, mode: str) -> None:
        """Refuse, before anything is sent, an order of the other mode or a client that does
        not point where this connection says it does. PAPER and LIVE never cross."""
        if not self.serves(mode):
            raise BrokerRejected(
                "BROKER_MODE", f"{mode} order on a {self.environment()} connection", sent=False
            )
        if self.testnet and not self.sandboxed():
            raise BrokerRejected("NOT_TESTNET", "paper orders only go to the testnet", sent=False)
        if not self.testnet and not self.production():
            raise BrokerRejected(
                "NOT_PRODUCTION", "live orders only go to the production API", sent=False
            )

    def permissions(self) -> dict[str, bool]:
        """The API key restrictions Binance reports. Only production has this endpoint."""
        if self.testnet or not self.production():
            raise BrokerRejected(
                "NOT_PRODUCTION", "key permissions are only read in production", sent=False
            )
        raw = self._call(self._exchange().sapiGetAccountApiRestrictions)
        if not isinstance(raw, dict):
            raise BrokerRejected("PERMISSIONS_UNREADABLE", str(raw)[:300])
        return {str(name): value for name, value in raw.items() if isinstance(value, bool)}

    def sellable(self, symbol: str, quantity: Decimal) -> Decimal:
        """The smaller of `quantity` and the balance of the base asset, cut down to the lot.
        A fee charged in the asset bought leaves the account with less than the book says."""
        exchange = self._exchange()
        self._call(exchange.load_markets)
        self._call(exchange.market, symbol)
        amount = min(quantity, self.balances().get(_pair(symbol)[0], Decimal(0)))
        if amount <= 0:
            return Decimal(0)
        exact = _precise(exchange.amount_to_precision, symbol, amount)
        return Decimal(exact) if exact is not None else Decimal(0)

    @staticmethod
    def _call(method, *args):
        try:
            return method(*args)
        except Exception as error:
            translated = translate(error)
            if translated is error:
                raise
            raise translated from error

    def preview(self, order: OrderRequest) -> dict:
        body = super().preview(order)
        body["params"] = {"clientOrderId": order.client_order_id, "testnet": self.testnet}
        return body

    def _conform(self, exchange, market: dict, order: OrderRequest) -> tuple[str, str | None]:
        """Amount and price as the exchange takes them, or EXCHANGE_FILTER before sending.
        Nothing is rounded on the way: a value off the lot or the tick is refused. A market
        order carries no price, so only its amount is checked here."""
        amount = _precise(exchange.amount_to_precision, order.symbol, order.quantity)
        limits = market.get("limits") or {}
        lot = (
            amount is None
            or Decimal(amount) != order.quantity
            or _outside(order.quantity, limits.get("amount"))
        )
        if order.kind == "market":
            if lot or amount is None:
                raise BrokerRejected("EXCHANGE_FILTER", "LOT_SIZE", sent=False)
            return amount, None
        price = _precise(exchange.price_to_precision, order.symbol, order.price)
        checks = (
            ("LOT_SIZE", lot),
            (
                "PRICE_FILTER",
                price is None
                or Decimal(price) != order.price
                or _outside(order.price, limits.get("price")),
            ),
            ("NOTIONAL", _outside(order.quantity * order.price, limits.get("cost"))),
        )
        broken = [name for name, failed in checks if failed]
        if broken or amount is None or price is None:
            raise BrokerRejected("EXCHANGE_FILTER", ",".join(broken), sent=False)
        return amount, price

    def _fees(
        self, exchange, symbol: str, response: dict, filled: Decimal, known_filled: Decimal
    ) -> tuple[dict[str, Decimal], bool]:
        listed = _listed_fees(response)
        known = True
        if not listed and filled > known_filled and response.get("id"):
            try:
                trades = self._call(
                    exchange.fetch_my_trades, symbol, None, None, {"orderId": str(response["id"])}
                )
                listed = [fee for trade in trades for fee in _listed_fees(trade)]
            except (BrokerRejected, OrderMissing):
                known = False
        totals: dict[str, Decimal] = {}
        for item in listed:
            currency, amount = item.get("currency"), item.get("cost")
            if currency and amount is not None:
                totals[str(currency)] = totals.get(str(currency), Decimal(0)) + _number(amount)
        return totals, known

    def _order(
        self,
        exchange,
        symbol: str,
        client_order_id: str,
        response: dict,
        known_filled: Decimal = Decimal(0),
    ) -> BrokerOrder:
        info = response.get("info") or {}
        filled = _number(info.get("executedQty", response.get("filled")))
        cost = _number(info.get("cummulativeQuoteQty", response.get("cost")))
        if filled > 0 and cost > 0:
            average = cost / filled
        else:
            average = _number(response.get("average"))
            cost = average * filled
        fees, known = self._fees(exchange, symbol, response, filled, known_filled)
        base, quote = _pair(symbol)
        fee = Decimal(0)
        unpriced = [] if known else [UNKNOWN_FEE]
        for currency, amount in fees.items():
            if currency == quote:
                fee += amount
            elif currency == base:
                fee += amount * average
            elif amount > 0:
                unpriced.append(currency)
        return BrokerOrder(
            client_order_id,
            order_state(str(response.get("status") or "open"), filled),
            filled,
            average,
            fee,
            cost,
            fees,
            tuple(sorted(unpriced)),
            str(response.get("id") or ""),
        )

    def last_price(self, symbol: str) -> Decimal | None:
        """Last price on this connection, or None when the ticker has none.

        Paper uses the testnet client. A client pointed somewhere else is refused here, before
        the price is read, the same way an order of the wrong mode is refused before it is sent."""
        self._admit(self.environment())
        exchange = self._exchange()
        self._call(exchange.load_markets)
        ticker = self._call(exchange.fetch_ticker, symbol)
        last = ticker.get("last")
        if last in (None, ""):
            last = ticker.get("close")
        if last in (None, ""):
            return None
        price = _number(last)
        return price if price > 0 else None

    def submit(self, order: OrderRequest) -> BrokerOrder:
        if order.kind not in ("limit", "market"):
            raise BrokerRejected("ORDER_KIND", order.kind, sent=False)
        self._admit(order.mode)
        exchange = self._exchange()
        self._call(exchange.load_markets)
        market = self._call(exchange.market, order.symbol)
        amount, price = self._conform(exchange, market, order)
        response = self._call(
            exchange.create_order,
            order.symbol,
            order.kind,
            order.side.lower(),
            amount,
            price,
            {"clientOrderId": order.client_order_id},
        )
        return self._order(exchange, order.symbol, order.client_order_id, response)

    def cancel(self, client_order_id: str, symbol: str = "") -> None:
        try:
            self._call(
                self._exchange().cancel_order,
                client_order_id,
                symbol,
                {"clientOrderId": client_order_id},
            )
        except OrderMissing:
            return None

    def fetch_order(
        self, client_order_id: str, symbol: str = "", known_filled: Decimal = Decimal(0)
    ) -> BrokerOrder | None:
        exchange = self._exchange()
        try:
            response = self._call(
                exchange.fetch_order,
                client_order_id,
                symbol,
                {"clientOrderId": client_order_id},
            )
        except OrderMissing:
            return None
        return self._order(exchange, symbol, client_order_id, response, known_filled)

    def balances(self) -> dict[str, Decimal]:
        response = self._call(self._exchange().fetch_balance)
        raw = (response.get("info") or {}).get("balances")
        if isinstance(raw, list):
            totals = {
                str(row["asset"]): _number(row.get("free")) + _number(row.get("locked"))
                for row in raw
            }
        else:
            totals = {name: _number(value) for name, value in (response.get("total") or {}).items()}
        return {name: value for name, value in totals.items() if value}

    def open_orders(self, symbols: Sequence[str] = ()) -> list[BrokerOrder]:
        exchange = self._exchange()
        found = []
        listed = self._call(exchange.load_markets) if symbols else {}
        for symbol in dict.fromkeys(symbols):
            if symbol not in listed:
                continue
            for row in self._call(exchange.fetch_open_orders, symbol):
                filled = _number(row.get("filled"))
                found.append(
                    BrokerOrder(
                        str(row.get("clientOrderId") or row.get("id")),
                        order_state(str(row.get("status") or "open"), filled),
                        filled,
                        _number(row.get("price")),
                    )
                )
        return found
