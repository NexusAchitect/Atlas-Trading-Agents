from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal

UNKNOWN_FEE = "UNKNOWN"


@dataclass(frozen=True)
class OrderRequest:
    client_order_id: str
    symbol: str
    side: str
    quantity: Decimal
    price: Decimal
    mode: str
    kind: str = "limit"


@dataclass(frozen=True)
class BrokerOrder:
    """Cumulative view of one order. `fee` is in the quote currency; `fees` is as charged.
    `unpriced` names fee assets left out of `fee`, or UNKNOWN_FEE when the fees are not known."""

    client_order_id: str
    state: str
    filled: Decimal
    price: Decimal
    fee: Decimal = Decimal(0)
    cost: Decimal = Decimal(0)
    fees: dict[str, Decimal] = field(default_factory=dict)
    unpriced: tuple[str, ...] = ()
    order_id: str = ""


class BrokerError(RuntimeError):
    pass


class BrokerUnavailable(BrokerError):
    """The broker could not be reached or answered; the outcome is unknown and retryable."""


class BrokerRejected(BrokerError):
    """The broker, or its filters, refused the request for good."""

    def __init__(self, reason: str, detail: str = "", sent: bool = True):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail
        self.sent = sent


class DuplicateOrder(BrokerRejected):
    def __init__(self, detail: str = ""):
        super().__init__("DUPLICATE_ORDER", detail)


class OrderMissing(BrokerError):
    pass


class BrokerAdapter:
    name = "base"

    def serves(self, mode: str) -> bool:
        """Whether this connection may carry orders of `mode`. Nothing, unless overridden."""
        del mode
        return False

    def permissions(self) -> dict[str, bool]:
        """What the API key is allowed to do, as the broker itself reports it."""
        raise BrokerUnavailable(self.name)

    def sellable(self, symbol: str, quantity: Decimal) -> Decimal:
        """How much of `quantity` the account can really sell now, in the broker's lot."""
        raise BrokerUnavailable(self.name)

    def submit(self, order: OrderRequest) -> BrokerOrder:
        raise BrokerUnavailable(self.name)

    def cancel(self, client_order_id: str, symbol: str = "") -> None:
        raise BrokerUnavailable(self.name)

    def fetch_order(
        self, client_order_id: str, symbol: str = "", known_filled: Decimal = Decimal(0)
    ) -> BrokerOrder | None:
        raise BrokerUnavailable(self.name)

    def build(self, order: OrderRequest) -> dict:
        return self.preview(order)

    def balances(self) -> dict[str, Decimal]:
        raise BrokerUnavailable(self.name)

    def open_orders(self, symbols: Sequence[str] = ()) -> list[BrokerOrder]:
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
