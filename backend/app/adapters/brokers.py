import sys
from collections.abc import Sequence
from decimal import Decimal

from app.adapters.base import (
    BrokerAdapter,
    BrokerError,
    BrokerOrder,
    BrokerRejected,
    BrokerUnavailable,
    DuplicateOrder,
    OrderMissing,
    OrderRequest,
)
from app.adapters.ccxt_broker import CcxtBroker

__all__ = [
    "AlpacaBroker",
    "BrokerAdapter",
    "BrokerError",
    "BrokerOrder",
    "BrokerRejected",
    "BrokerUnavailable",
    "CcxtBroker",
    "DuplicateOrder",
    "IbkrBroker",
    "Mt5Broker",
    "OrderMissing",
    "OrderRequest",
    "SimulatorBroker",
]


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

    def fetch_order(
        self, client_order_id: str, symbol: str = "", known_filled: Decimal = Decimal(0)
    ) -> BrokerOrder | None:
        del symbol, known_filled
        return self.orders.get(client_order_id)

    def balances(self) -> dict[str, Decimal]:
        return {"USD": self.cash}

    def open_orders(self, symbols: Sequence[str] = ()) -> list[BrokerOrder]:
        del symbols
        return [item for item in self.orders.values() if item.state not in {"FILLED", "CANCELLED"}]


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
