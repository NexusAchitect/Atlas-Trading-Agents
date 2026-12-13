class MarketAdapter:
    def fetch_ohlcv(
        self, symbol: str, timeframe: str, limit: int = 500, since: int | None = None
    ) -> list[list]:
        raise NotImplementedError


class CcxtMarket(MarketAdapter):
    """Public candles only, no keys. The testnet keeps about eleven days of synthetic bars,
    fewer than the approval policy needs, so research reads the production market."""

    def __init__(self, exchange_id: str = "binance", testnet: bool = False, client=None):
        self.exchange_id = exchange_id
        self.testnet = testnet
        self.client = client

    def _exchange(self):
        """Built once: ccxt keeps the market list on the instance, and loading it costs
        three exchangeInfo calls."""
        if self.client is not None:
            return self.client
        import ccxt

        exchange = getattr(ccxt, self.exchange_id)({"enableRateLimit": True})
        if self.testnet and hasattr(exchange, "set_sandbox_mode"):
            exchange.set_sandbox_mode(True)
        self.client = exchange
        return exchange

    def fetch_ohlcv(
        self, symbol: str, timeframe: str, limit: int = 500, since: int | None = None
    ) -> list[list]:
        return self._exchange().fetch_ohlcv(symbol, timeframe, since=since, limit=limit)
