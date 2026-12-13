"""Shared steps for the live tests.

Real money is emulated end to end: the real `CcxtBroker` talks to a `FakeBinance` in production
mode, the alert goes to a captured Telegram call, and time is moved by two clocks. No socket is
opened, no real key exists, and `live_trading_enabled` is only switched on inside the test.
"""

import json
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from itertools import count

import paper_kit
from conftest import ANSWERS, signup
from fake_binance import FakeBinance
from paper_kit import SYMBOL, mark, order, place, publish, set_ticker
from sqlalchemy import select

from app.adapters.ccxt_broker import CcxtBroker
from app.config import settings
from app.db import SessionLocal
from app.models import (
    Account,
    Agent,
    Approval,
    Execution,
    Experiment,
    Order,
    StrategyVersion,
    User,
    now,
)
from app.worker import maintain

STRATEGY = "live-strat"
RETURNS = ["0.01", "0.01", "0.01", "0.01"]


@dataclass
class Desk:
    paper: FakeBinance
    live: FakeBinance
    alerts: list[str] = field(default_factory=list)
    shift: dict[str, int] = field(default_factory=lambda: {"paper": 0, "step": 0})

    def live_alerts(self, word: str) -> list[str]:
        return [text for text in self.alerts if text.startswith("[LIVE]") and word in text]

    def posts(self, exchange: FakeBinance) -> list[dict]:
        return [
            params for verb, path, params in exchange.requests if (verb, path) == ("POST", "/order")
        ]


def open_desk(client, monkeypatch, email: str = "owner@example.com", flag: bool = True) -> Desk:
    """Sign up and wire the emulated world: both exchanges, the alert channel, the clocks."""
    signup(client, email)
    cfg = settings()
    monkeypatch.setattr(cfg, "live_trading_enabled", flag)
    monkeypatch.setattr(cfg, "telegram_bot_token", "test-token")
    monkeypatch.setattr(cfg, "telegram_chat_id", "1")
    desk = Desk(FakeBinance(), FakeBinance({"USDT": "5000"}, sandbox=False))

    def urlopen(call, timeout=0):
        assert call.full_url == "https://api.telegram.org/bottest-token/sendMessage"
        desk.alerts.append(json.loads(call.data)["text"])

    monkeypatch.setattr("app.services.alerts.request.urlopen", urlopen)
    monkeypatch.setattr(
        CcxtBroker, "_connect", lambda self: desk.paper if self.testnet else desk.live
    )
    monkeypatch.setattr(
        "app.services.lifecycle.now", lambda: now() + timedelta(days=desk.shift["paper"])
    )
    monkeypatch.setattr(
        "app.services.capital_steps.clock", lambda: now() + timedelta(days=desk.shift["step"])
    )
    monkeypatch.setattr(paper_kit, "_step", count())
    return desk


def save_key(client, mode: str):
    return client.post(
        "/api/brokers/credentials",
        json={
            "venue": "binance",
            "mode": mode,
            "api_key": f"{mode.lower()}-key",
            "api_secret": f"{mode.lower()}-secret",
        },
    )


def trader(client, strategy_id: str = STRATEGY, capital: str = "100", name: str = "Trader") -> dict:
    assert client.put("/api/profile", json=ANSWERS).status_code == 200
    created = client.post(
        "/api/agents",
        json={"name": name, "strategy_id": strategy_id, "capital": capital, "symbol": SYMBOL},
    )
    assert created.status_code == 201, created.text
    agent = created.json()
    monitor(client, agent)
    return agent


def monitor(client, agent: dict) -> None:
    for state in ("READY", "MONITORING"):
        moved = client.post(f"/api/agents/{agent['id']}/state", json={"state": state})
        assert moved.status_code == 200, moved.text


def switch(client, agent: dict, mode: str):
    return client.post(
        f"/api/agents/{agent['id']}/mode", json={"mode": mode, "confirm": f"ENABLE_{mode}"}
    )


def tenant() -> str:
    with SessionLocal() as db:
        return db.scalars(select(User.tenant_id)).one()


def account() -> Account:
    with SessionLocal() as db:
        return db.scalars(select(Account)).one()


def status(strategy_id: str = STRATEGY) -> str:
    with SessionLocal() as db:
        return db.get(StrategyVersion, strategy_id).status


def agent_mode(agent: dict) -> str:
    with SessionLocal() as db:
        return db.get(Agent, agent["id"]).mode


def approvals(decision: str) -> list[Approval]:
    with SessionLocal() as db:
        return list(
            db.scalars(
                select(Approval).where(Approval.decision == decision).order_by(Approval.created_at)
            )
        )


def trade(
    client, exchange: FakeBinance, agent: dict, key: str, side: str, price: str, quantity: str
) -> Order:
    """Place through the API, let the worker send it and fill it in full at the exchange."""
    mark(client, price)
    # A market paper order leaves at the testnet ticker, not at the candle.
    set_ticker(exchange, price, agent.get("symbol", SYMBOL))
    placed = place(client, agent, key, quantity, side)
    for _ in range(3):
        maintain()
        if order(key).state != "QUEUED":
            break
    assert order(key).state == "SUBMITTED", (order(key).state, order(key).reasons)
    exchange.fill(placed.client_order_id, quantity)
    maintain()
    assert order(key).state == "FILLED"
    return order(key)


def round_trip(
    client,
    exchange: FakeBinance,
    agent: dict,
    key: str,
    entry: str = "100",
    leave: str = "101",
    quantity: str = "0.5",
) -> None:
    trade(client, exchange, agent, f"{key}-buy", "BUY", entry, quantity)
    trade(client, exchange, agent, f"{key}-sell", "SELL", leave, quantity)


def queue_live(
    agent: dict, key: str, quantity: str = "0.5", price: str = "100", side: str = "BUY"
) -> Order:
    """A LIVE order put straight into the queue, as if it had been accepted earlier. It lets a
    test show what the send itself refuses, whatever the API would have said."""
    with SessionLocal.begin() as db:
        row = db.get(Agent, agent["id"])
        db.add(
            Order(
                tenant_id=row.tenant_id,
                account_id=row.account_id,
                agent_id=row.id,
                idempotency_key=key,
                request_hash=key,
                symbol=row.symbol,
                side=side,
                quantity=Decimal(quantity),
                price=Decimal(price),
                mode="LIVE",
            )
        )
    return order(key)


def seed_paper_evidence(
    agent: dict, strategy_id: str = STRATEGY, prefix: str = "paper-evidence"
) -> None:
    """Thirty filled paper orders, the first one 31 days old: what the approval asks for."""
    with SessionLocal.begin() as db:
        row = db.get(Agent, agent["id"])
        for index in range(30):
            db.add(
                Order(
                    tenant_id=row.tenant_id,
                    account_id=row.account_id,
                    agent_id=row.id,
                    idempotency_key=f"{prefix}-{index:02d}",
                    request_hash="paper",
                    symbol=row.symbol,
                    side="BUY" if index % 2 == 0 else "SELL",
                    quantity=Decimal("0.5"),
                    filled_quantity=Decimal("0.5"),
                    price=Decimal("100"),
                    state="FILLED",
                    mode="PAPER",
                )
            )
        db.flush()
        first = db.scalar(select(Order).where(Order.idempotency_key == f"{prefix}-00"))
        db.add(
            Execution(
                tenant_id=row.tenant_id,
                order_id=first.id,
                quantity=Decimal("0.5"),
                price=Decimal("100"),
                created_at=now() - timedelta(days=31),
            )
        )
        db.get(StrategyVersion, strategy_id).status = "candidate"


def seed_live_trips(
    agent: dict, trips: int, entry: str = "100", leave: str = "101", prefix: str = "seed"
) -> None:
    """Closed real round trips written straight to the ledger, flat at the end."""
    with SessionLocal.begin() as db:
        row = db.get(Agent, agent["id"])
        moment = now()
        for index in range(trips):
            for side, price in (("BUY", entry), ("SELL", leave)):
                moment += timedelta(milliseconds=1)
                item = Order(
                    tenant_id=row.tenant_id,
                    account_id=row.account_id,
                    agent_id=row.id,
                    idempotency_key=f"{prefix}-{index:03d}-{side.lower()}",
                    request_hash=prefix,
                    symbol=row.symbol,
                    side=side,
                    quantity=Decimal("0.5"),
                    filled_quantity=Decimal("0.5"),
                    price=Decimal(price),
                    state="FILLED",
                    mode="LIVE",
                    created_at=moment,
                )
                db.add(item)
                db.flush()
                db.add(
                    Execution(
                        tenant_id=row.tenant_id,
                        order_id=item.id,
                        quantity=Decimal("0.5"),
                        price=Decimal(price),
                        created_at=moment,
                    )
                )


def go_live(client, monkeypatch, email: str = "owner@example.com") -> tuple[Desk, dict]:
    """The short way to a strategy trading real money at step 0: evidence written to the
    database, then the approval, the LIVE key and the mode switch through the real routes."""
    desk = open_desk(client, monkeypatch, email)
    publish(STRATEGY, RETURNS)
    agent = trader(client)
    assert save_key(client, "PAPER").status_code == 201
    assert switch(client, agent, "PAPER").status_code == 200
    seed_paper_evidence(agent)
    approved = client.post(
        "/api/approvals", json={"strategy_id": STRATEGY, "confirm": "APPROVE_LIVE"}
    )
    assert approved.status_code == 200, approved.text
    saved = save_key(client, "LIVE")
    assert saved.status_code == 201, saved.text
    switched = switch(client, agent, "LIVE")
    assert switched.status_code == 200, switched.text
    mark(client, "100")
    return desk, agent


def experiment_of(strategy_id: str = STRATEGY) -> Experiment | None:
    with SessionLocal() as db:
        return db.scalar(select(Experiment).where(Experiment.strategy_id == strategy_id))
