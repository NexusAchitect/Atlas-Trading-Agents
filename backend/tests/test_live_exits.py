"""Protective exits on a real position, including after the strategy has retreated.

Nothing here reaches a real broker or the network: the exchange is `FakeBinance`.
"""

from datetime import timedelta
from decimal import Decimal

from live_kit import STRATEGY, agent_mode, go_live, trade
from paper_kit import mark, order
from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.models import Agent, Execution, Order, Position, now
from app.worker import autonomous, maintain


def _quantities() -> list[Decimal]:
    with SessionLocal() as db:
        return list(db.scalars(select(Position.quantity).where(Position.mode == "LIVE")))


def _exits(state: str | None = None) -> list[Order]:
    with SessionLocal() as db:
        found = select(Order).where(Order.purpose == "EXIT").order_by(Order.created_at)
        if state is not None:
            found = found.where(Order.state == state)
        return list(db.scalars(found))


def _arm(client, agent: dict, **fields) -> None:
    updated = client.put(f"/api/agents/{agent['id']}", json=fields)
    assert updated.status_code == 200, updated.text


def _retreat(client) -> None:
    closed = client.post("/api/approvals", json={"strategy_id": STRATEGY, "confirm": "REJECT_LIVE"})
    assert closed.status_code == 200, closed.text


def _buy(client, desk, agent: dict, key: str = "held-buy") -> None:
    maintain()
    trade(client, desk.live, agent, key, "BUY", "100", "0.5")


def _signal(monkeypatch) -> int:
    monkeypatch.setattr(settings(), "autonomous_signals", True)
    return autonomous()


def _queue(agent: dict, key: str, **fields) -> None:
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
                side=fields.get("side", "SELL"),
                quantity=Decimal(str(fields.get("quantity", "0.5"))),
                price=Decimal(str(fields.get("price", "90"))),
                mode="LIVE",
                purpose=fields.get("purpose", "EXIT"),
            )
        )


def _sell_at(client, desk, agent: dict, price: str) -> None:
    mark(client, price)
    desk.live.last["BTCUSDT"] = price


def _assert_market_exit(desk, posted: int, quantity: str = "0.5") -> None:
    sold = desk.posts(desk.live)[-1]
    assert (sold["side"], sold["type"]) == ("SELL", "MARKET")
    assert Decimal(sold["quantity"]) == Decimal(quantity)
    assert "price" not in sold
    assert len(desk.posts(desk.live)) == posted + 1
    filled = _exits("FILLED")
    assert len(filled) == 1
    assert (filled[0].side, filled[0].filled_quantity) == ("SELL", Decimal(quantity))
    assert _quantities() == [Decimal(0)]


def test_stop_after_retreat_sells_the_real_position(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    _buy(client, desk, agent)
    _retreat(client)
    assert agent_mode(agent) == "PAPER"
    assert desk.live_alerts("Stop, target and max-hold exits stay active")
    _arm(client, agent, stop_pct="0.05")
    _sell_at(client, desk, agent, "90")
    posted = len(desk.posts(desk.live))
    assert _signal(monkeypatch) == 1
    maintain()
    _assert_market_exit(desk, posted)


def test_target_after_retreat_sells_the_real_position(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    _buy(client, desk, agent)
    _retreat(client)
    _arm(client, agent, target_pct="0.02")
    _sell_at(client, desk, agent, "103")
    posted = len(desk.posts(desk.live))
    assert _signal(monkeypatch) == 1
    maintain()
    _assert_market_exit(desk, posted)


def test_max_hold_after_retreat_sells_the_real_position(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    _buy(client, desk, agent, "held-time")
    _retreat(client)
    _arm(client, agent, max_hold_bars=1)
    with SessionLocal.begin() as db:
        opened = db.scalar(
            select(Execution)
            .join(Order, Order.id == Execution.order_id)
            .where(Order.idempotency_key == "held-time")
        )
        opened.created_at = now() - timedelta(hours=3)
    _sell_at(client, desk, agent, "100")
    posted = len(desk.posts(desk.live))
    assert _signal(monkeypatch) == 1
    maintain()
    _assert_market_exit(desk, posted)


def test_live_stop_exits_while_alerts_are_off(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    _buy(client, desk, agent)
    _arm(client, agent, stop_pct="0.05")
    _sell_at(client, desk, agent, "90")
    monkeypatch.setattr(settings(), "telegram_bot_token", "")
    monkeypatch.setattr(settings(), "telegram_chat_id", "")
    posted = len(desk.posts(desk.live))
    assert agent_mode(agent) == "LIVE"
    assert _signal(monkeypatch) == 1
    maintain()
    _assert_market_exit(desk, posted)
    assert agent_mode(agent) == "LIVE"


def test_pause_or_disabled_flag_reaches_no_adapter(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    _buy(client, desk, agent)
    _arm(client, agent, stop_pct="0.05")
    _sell_at(client, desk, agent, "90")

    assert client.post("/api/risk/kill", json={"confirm": "SUSPEND_NEW_ORDERS"}).status_code == 200
    posted = len(desk.posts(desk.live))
    assert _signal(monkeypatch) == 0
    maintain()
    assert len(desk.posts(desk.live)) == posted
    assert _exits() == []
    _queue(agent, "exit-while-paused")
    calls = len(desk.live.requests)
    maintain()
    refused = order("exit-while-paused")
    assert (refused.state, refused.reasons) == ("REJECTED", ["KILL_SWITCH"])
    assert refused.client_order_id not in desk.live.book
    assert not any(
        verb == "POST" and path == "/order" for verb, path, _params in desk.live.requests[calls:]
    )
    assert len(desk.posts(desk.live)) == posted
    assert _quantities() == [Decimal("0.5")]


def test_disabled_flag_reaches_no_adapter(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    _buy(client, desk, agent)
    _arm(client, agent, stop_pct="0.05")
    _sell_at(client, desk, agent, "90")
    cfg = settings()
    monkeypatch.setattr(cfg, "live_trading_enabled", False)
    calls = len(desk.live.requests)
    assert _signal(monkeypatch) == 0
    maintain()
    assert len(desk.live.requests) == calls
    assert _exits() == []

    monkeypatch.setattr(cfg, "live_trading_enabled", True)
    assert _signal(monkeypatch) == 1
    monkeypatch.setattr(cfg, "live_trading_enabled", False)
    calls = len(desk.live.requests)
    maintain()
    assert len(desk.live.requests) == calls
    refused = _exits()
    assert len(refused) == 1
    assert (refused[0].state, refused[0].reasons) == ("REJECTED", ["LIVE_DISABLED"])
    assert refused[0].client_order_id not in desk.live.book
    assert _quantities() == [Decimal("0.5")]


def test_exit_never_buys_oversells_or_repeats(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    _buy(client, desk, agent)
    _arm(client, agent, stop_pct="0.05")
    _sell_at(client, desk, agent, "90")
    _queue(agent, "exit-buy", side="BUY")
    _queue(agent, "exit-too-much", quantity="5")
    posted = len(desk.posts(desk.live))
    maintain()
    assert (order("exit-buy").state, order("exit-buy").reasons) == ("REJECTED", ["EXIT_SELL_ONLY"])
    assert (order("exit-too-much").state, order("exit-too-much").reasons) == (
        "REJECTED",
        ["NO_POSITION"],
    )
    assert order("exit-buy").client_order_id not in desk.live.book
    assert order("exit-too-much").client_order_id not in desk.live.book
    assert len(desk.posts(desk.live)) == posted
    assert _quantities() == [Decimal("0.5")]

    _queue(agent, "open-flatten", purpose="FLATTEN")
    assert _signal(monkeypatch) == 0
    assert _exits("QUEUED") == []
    with SessionLocal.begin() as db:
        flatten = db.scalar(select(Order).where(Order.idempotency_key == "open-flatten"))
        flatten.state = "CANCELLED"
    assert _signal(monkeypatch) == 1
    assert len(_exits("QUEUED")) == 1
    assert _signal(monkeypatch) == 0
    assert len(_exits("QUEUED")) == 1
    maintain()
    _assert_market_exit(desk, posted)
