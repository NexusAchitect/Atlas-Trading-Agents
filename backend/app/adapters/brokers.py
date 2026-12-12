import sys
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class OrderRequest:
    client_order_id: str
    symbol: str
    side: str
    quantity: Decimal
    price: Decimal
    mode: str


@dataclass(frozen=True)
class BrokerOrder:
    client_order_id: str
    state: str
    filled: Decimal
    price: Decimal


class BrokerUnavailable(RuntimeError):
    pass


class BrokerAdapter:
    name = "base"

    def submit(self, order: OrderRequest) -> BrokerOrder:
        raise BrokerUnavailable(self.name)

    def cancel(self, client_order_id: str, symbol: str = "") -> None:
        raise BrokerUnavailable(self.name)

    def fetch_order(self, client_order_id: str, symbol: str = "") -> BrokerOrder:
        raise BrokerUnavailable(self.name)

    def build(self, order: OrderRequest) -> dict:
        return self.preview(order)

    def balances(self) -> dict[str, Decimal]:
        raise BrokerUnavailable(self.name)

    def open_orders(self) -> list[BrokerOrder]:
        raise BrokerUnavailable(self.name)

    def preview(self, order: OrderRequest) -> dict:
        return {
            "venue": self.name,
            "client_order_id": order.client_order_id,
            "symbol": order.symbol,
            "side": order.side.lower(),
            "quantity": str(order.quantity),
            "price": str(order.price),
            "withdraw": False,
        }


class SimulatorBroker(BrokerAdapter):
    name = "atlas-simulator"

    def __init__(self, cash: Decimal):
        self.cash = cash
        self.orders: dict[str, BrokerOrder] = {}

    def submit(self, order: OrderRequest) -> BrokerOrder:
        filled = BrokerOrder(order.client_order_id, "FILLED", order.quantity, order.price)
        self.orders[order.client_order_id] = filled
        notion = order.quantity * order.price
        self.cash += notion if order.side == "SELL" else -notion
        return filled

    def cancel(self, client_order_id: str, symbol: str = "") -> None:
        del symbol
        current = self.orders.get(client_order_id)
        if current and current.state != "FILLED":
            self.orders[client_order_id] = BrokerOrder(
                client_order_id, "CANCELLED", Decimal(0), current.price
            )

    def fetch_order(self, client_order_id: str, symbol: str = "") -> BrokerOrder:
        del symbol
        return self.orders[client_order_id]

    def balances(self) -> dict[str, Decimal]:
        return {"USD": self.cash}

    def open_orders(self) -> list[BrokerOrder]:
        return [item for item in self.orders.values() if item.state not in {"FILLED", "CANCELLED"}]


class CcxtBroker(BrokerAdapter):
    name = "binance"

    def __init__(self, key: str = "", secret: str = "", testnet: bool = True, client=None):
        self.key = key
        self.secret = secret
        self.testnet = testnet
        self.client = client

    def _exchange(self):
        if self.client is not None:
            return self.client
        if not self.key:
            raise BrokerUnavailable("Binance credentials are missing")
        import ccxt

        exchange = ccxt.binance(
            {"apiKey": self.key, "secret": self.secret, "enableRateLimit": True}
        )
        if self.testnet:
            exchange.set_sandbox_mode(True)
        return exchange

    def preview(self, order: OrderRequest) -> dict:
        body = super().preview(order)
        body["params"] = {"clientOrderId": order.client_order_id, "testnet": self.testnet}
        return body

    def submit(self, order: OrderRequest) -> BrokerOrder:
        exchange = self._exchange()
        response = exchange.create_order(
            order.symbol,
            "limit",
            order.side.lower(),
            float(order.quantity),
            float(order.price),
            {"clientOrderId": order.client_order_id},
        )
        return BrokerOrder(
            order.client_order_id,
            "SUBMITTED",
            Decimal(str(response.get("filled") or 0)),
            Decimal(str(response.get("average") or order.price)),
        )

    def cancel(self, client_order_id: str, symbol: str = "") -> None:
        self._exchange().cancel_order(client_order_id, symbol, {"clientOrderId": client_order_id})

    def fetch_order(self, client_order_id: str, symbol: str = "") -> BrokerOrder:
        response = self._exchange().fetch_order(
            client_order_id, symbol, {"clientOrderId": client_order_id}
        )
        return BrokerOrder(
            client_order_id,
            str(response.get("status", "open")).upper(),
            Decimal(str(response.get("filled") or 0)),
            Decimal(str(response.get("average") or 0)),
        )

    def balances(self) -> dict[str, Decimal]:
        raw = self._exchange().fetch_balance()["total"]
        return {name: Decimal(str(value)) for name, value in raw.items() if value}

    def open_orders(self) -> list[BrokerOrder]:
        rows = self._exchange().fetch_open_orders()
        return [
            BrokerOrder(
                str(row.get("clientOrderId") or row.get("id")),
                "SUBMITTED",
                Decimal(str(row.get("filled") or 0)),
                Decimal(str(row.get("price") or 0)),
            )
            for row in rows
        ]


class AlpacaBroker(BrokerAdapter):
    name = "alpaca"

    def __init__(self, key: str = "", secret: str = ""):
        self.key = key
        self.secret = secret

    def preview(self, order: OrderRequest) -> dict:
        return {
            "path": "/v2/orders",
            "symbol": order.symbol.replace("/", ""),
            "qty": str(order.quantity),
            "side": order.side.lower(),
            "type": "limit",
            "time_in_force": "day",
            "limit_price": str(order.price),
            "client_order_id": order.client_order_id,
        }

    def submit(self, order: OrderRequest) -> BrokerOrder:
        payload = self.build(order)
        if not self.key:
            raise BrokerUnavailable("Alpaca credentials are missing")
        raise BrokerUnavailable(
            f"Alpaca submit is not sent without a live client: {payload['path']}"
        )


class IbkrBroker(BrokerAdapter):
    name = "ibkr"

    def __init__(self, key: str = ""):
        self.key = key

    def preview(self, order: OrderRequest) -> dict:
        return {
            "path": "/iserver/account/orders",
            "orders": [
                {
                    "cOID": order.client_order_id,
                    "ticker": order.symbol,
                    "side": order.side,
                    "orderType": "LMT",
                    "price": str(order.price),
                    "quantity": str(order.quantity),
                }
            ],
        }

    def submit(self, order: OrderRequest) -> BrokerOrder:
        payload = self.build(order)
        if not self.key:
            raise BrokerUnavailable("Interactive Brokers credentials are missing")
        raise BrokerUnavailable(f"IBKR submit is not sent without a gateway: {payload['path']}")


class Mt5Broker(BrokerAdapter):
    name = "mt5"

    def preview(self, order: OrderRequest) -> dict:
        return {
            "action": "TRADE_ACTION_DEAL",
            "symbol": order.symbol,
            "volume": str(order.quantity),
            "type": "ORDER_TYPE_BUY" if order.side == "BUY" else "ORDER_TYPE_SELL",
            "price": str(order.price),
            "comment": order.client_order_id,
        }

    def submit(self, order: OrderRequest) -> BrokerOrder:
        del order
        if sys.platform != "win32":
            raise BrokerUnavailable("MetaTrader 5 only runs on Windows")
        try:
            import MetaTrader5  # noqa: F401
        except ImportError as exc:
            raise BrokerUnavailable("MetaTrader 5 only runs on Windows") from exc
        raise BrokerUnavailable("MetaTrader 5 terminal is not connected")
