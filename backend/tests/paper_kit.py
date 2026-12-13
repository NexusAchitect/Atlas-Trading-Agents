"""Shared steps for the paper tests: a PAPER agent trading on the emulated Binance."""

import hashlib
import inspect
from datetime import UTC, datetime, timedelta
from itertools import count

from conftest import ANSWERS
from fake_binance import FakeBinance, paper_broker
from sqlalchemy import select

from app.db import SessionLocal
from app.domain.strategy import on_bar
from app.models import (
    Account,
    Agent,
    AuditEvent,
    Experiment,
    Order,
    StrategySource,
    StrategyVersion,
    User,
)
from app.worker import maintain

SYMBOL = "BTC/USDT"
_step = count()


def connect(monkeypatch, balances: dict[str, str] | None = None) -> FakeBinance:
    """Put the emulated exchange inside the real CcxtBroker, through the dispatch hook."""
    exchange = FakeBinance(balances)
    broker = paper_broker(exchange)
    asked: list[str] = []

    def factory(db, tenant, mode):
        asked.append(mode)
        return broker

    exchange.asked_modes = asked
    monkeypatch.setattr("app.services.broker_access.BROKER_FACTORY", factory)
    return exchange


def mark(client, price: str = "100", symbol: str = SYMBOL) -> None:
    """Publish a fresh closed candle, so `price` is the quote new orders are placed at."""
    opened = datetime.now(UTC) - timedelta(minutes=29) + timedelta(seconds=next(_step))
    candle = {
        "symbol": symbol,
        "timeframe": "15m",
        "open_time": opened.isoformat(),
        "open": price,
        "high": price,
        "low": price,
        "close": price,
        "volume": "1",
    }
    stored = client.post("/api/market/candles", json={"candles": [candle]})
    assert stored.status_code == 200, stored.text


def publish(
    strategy_id: str, returns: list[str] | None, status: str = "robust", source: str = ""
) -> None:
    """A published strategy and, with `returns`, the experiment that is its drift baseline."""
    source = source or inspect.getsource(on_bar)
    digest = hashlib.sha256(source.encode()).hexdigest()
    with SessionLocal.begin() as db:
        user = db.scalar(select(User))
        db.add(
            StrategyVersion(
                id=strategy_id,
                name=f"Strategy {strategy_id}",
                version="1",
                code_hash=digest,
                status=status,
                simulation_only=True,
                description="Paper fixture",
            )
        )
        db.flush()
        db.add(StrategySource(strategy_id=strategy_id, source=source))
        db.flush()
        if returns is not None:
            db.add(
                Experiment(
                    tenant_id=user.tenant_id,
                    hypothesis=f"baseline of {strategy_id}",
                    hypothesis_fp=f"fp-{strategy_id}",
                    code=source,
                    code_hash=digest,
                    params={},
                    result={"equity": "100000", "pnls": [], "returns": returns, "drawdown": "0"},
                    status="robust",
                    strategy_id=strategy_id,
                )
            )


def paper_agent(
    client,
    name: str = "Paper",
    strategy_id: str = "synthetic-trend-v1",
    symbol: str = SYMBOL,
    mode: str = "PAPER",
) -> dict:
    assert client.put("/api/profile", json=ANSWERS).status_code == 200
    created = client.post(
        "/api/agents",
        json={"name": name, "strategy_id": strategy_id, "capital": "5000", "symbol": symbol},
    )
    assert created.status_code == 201, created.text
    agent = created.json()
    for state in ("READY", "MONITORING"):
        moved = client.post(f"/api/agents/{agent['id']}/state", json={"state": state})
        assert moved.status_code == 200, moved.text
    if mode == "PAPER":
        saved = client.post(
            "/api/brokers/credentials",
            json={
                "venue": "binance",
                "mode": "PAPER",
                "api_key": "paper-key",
                "api_secret": "paper-secret",
            },
        )
        assert saved.status_code == 201, saved.text
        switched = client.post(
            f"/api/agents/{agent['id']}/mode", json={"mode": "PAPER", "confirm": "ENABLE_PAPER"}
        )
        assert switched.status_code == 200, switched.text
    return agent


def set_ticker(exchange: FakeBinance, price: str | None, symbol: str = SYMBOL) -> None:
    """Last price the emulated testnet reports. A market paper order leaves at this price."""
    exchange.quotes[symbol.split(":")[0].replace("/", "")] = price


def place(
    client, agent: dict, key: str, quantity: str = "1", side: str = "BUY", price: str | None = None
) -> Order:
    body = {"agent_id": agent["id"], "quantity": quantity, "side": side, "idempotency_key": key}
    if price is not None:
        body["price"] = price
    placed = client.post("/api/orders", json=body)
    assert placed.status_code == 200, placed.text
    assert placed.json().get("state") == "QUEUED", placed.text
    return order(key)


def order(key: str) -> Order:
    with SessionLocal() as db:
        return db.scalars(select(Order).where(Order.idempotency_key == key)).one()


def account() -> Account:
    with SessionLocal() as db:
        return db.scalars(select(Account)).one()


def agent_row(agent: dict) -> Agent:
    with SessionLocal() as db:
        return db.get(Agent, agent["id"])


def audits(kind: str) -> list[dict]:
    with SessionLocal() as db:
        rows = db.scalars(
            select(AuditEvent).where(AuditEvent.kind == kind).order_by(AuditEvent.sequence)
        )
        return [row.payload for row in rows]


def round_trip(
    client, exchange: FakeBinance, agent: dict, key: str, entry: str = "100", leave: str = "100"
) -> None:
    """Buy one unit at `entry` and sell it at `leave`, both filled in full at the broker."""
    for side, price in (("BUY", entry), ("SELL", leave)):
        mark(client, price)
        set_ticker(exchange, price, agent.get("symbol", SYMBOL))
        placed = place(client, agent, f"{key}-{side.lower()}", side=side)
        assert maintain() == 1
        exchange.fill(placed.client_order_id, "1")
        maintain()
        assert order(placed.idempotency_key).state == "FILLED"
