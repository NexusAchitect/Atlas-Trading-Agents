"""Real capital in steps, proven against an emulated production exchange.

`test_live_lifecycle` walks the whole road once. The smaller tests below take one lock at a
time. Nothing here reaches a real broker or the network: see `live_kit`.
"""

from decimal import Decimal

from live_kit import (
    RETURNS,
    STRATEGY,
    account,
    agent_mode,
    approvals,
    monitor,
    open_desk,
    queue_live,
    round_trip,
    save_key,
    status,
    switch,
    trade,
    trader,
)
from paper_kit import mark, order, place, publish
from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.models import Lesson, Order, Position
from app.services.broker_access import resolve_broker
from app.worker import autonomous, maintain


def _capital(client) -> dict:
    shown = client.get("/api/capital")
    assert shown.status_code == 200, shown.text
    return shown.json()


def _gate(client, strategy_id: str = STRATEGY) -> dict:
    return next(row for row in _capital(client)["strategies"] if row["strategy_id"] == strategy_id)


def test_live_lifecycle(client, monkeypatch):
    desk = open_desk(client, monkeypatch)
    cfg = settings()

    # (a) robust -> paper with 30 trades and 30 days -> candidate -> approval -> LIVE, step 0.
    publish(STRATEGY, RETURNS)
    agent = trader(client)
    assert save_key(client, "PAPER").status_code == 201
    assert switch(client, agent, "PAPER").status_code == 200
    assert status() == "robust"
    for index in range(15):
        round_trip(client, desk.paper, agent, f"paper-{index:02d}")
    assert status() == "paper"
    assert _gate(client)["approval_blockers"] == ["PAPER_WINDOW"]
    early = client.post("/api/approvals", json={"strategy_id": STRATEGY, "confirm": "APPROVE_LIVE"})
    assert (early.status_code, early.json()["detail"]) == (409, "PAPER_WINDOW")
    desk.shift["paper"] = 31
    maintain()
    assert status() == "candidate"
    assert _gate(client)["approval_blockers"] == []
    assert switch(client, agent, "LIVE").status_code == 409
    approved = client.post(
        "/api/approvals", json={"strategy_id": STRATEGY, "confirm": "APPROVE_LIVE"}
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "live_min"
    assert approved.json()["experiment"]["status"] == "robust"
    assert approved.json()["paper"] == {"filled_trades": 30, "window_met": True}
    assert save_key(client, "LIVE").status_code == 201
    assert switch(client, agent, "LIVE").status_code == 200
    shown = _capital(client)
    assert (shown["step"], shown["cap"]) == (0, "100")
    assert Decimal(shown["live_cash"]) == Decimal("100")
    assert shown["ladder"] == ["100", "500", "2000", "10000"]
    assert (shown["strategy_id"], shown["proposal"]) == (STRATEGY, None)
    assert _gate(client)["send_blockers"] == []
    assert desk.posts(desk.live) == []

    # (b) above USD 100 is refused at the send; within the cap it leaves for production
    #     (testnet=False) and is filled.
    mark(client, "100")
    offered = client.post(
        "/api/orders",
        json={"agent_id": agent["id"], "quantity": "1.5", "idempotency_key": "live-too-big-api"},
    )
    assert offered.json()["accepted"] is False
    assert "STEP_CAP" in offered.json()["reasons"]
    too_big = queue_live(agent, "live-too-big", quantity="1.5")
    for _ in range(3):
        maintain()
    refused = order("live-too-big")
    assert refused.state == "REJECTED"
    assert "STEP_CAP" in refused.reasons
    assert desk.posts(desk.live) == []
    assert desk.live_alerts(f"Order {too_big.id} rejected")
    first = trade(client, desk.live, agent, "live-00-buy", "BUY", "100", "0.5")
    with SessionLocal() as db:
        connection = resolve_broker(db, first.tenant_id, "LIVE")
    assert connection.testnet is False
    assert connection.production() is True
    sent = desk.posts(desk.live)
    assert [item["newClientOrderId"] for item in sent] == [first.client_order_id]
    assert (sent[0]["type"], sent[0]["quantity"], sent[0]["price"]) == ("LIMIT", "0.5", "100")
    assert first.client_order_id not in desk.paper.book
    assert too_big.client_order_id not in desk.live.book
    assert account().live_cash == Decimal("50")
    assert desk.live_alerts(f"Order {first.id} BUY")
    assert account().live_reconcile_status == "ok"

    # (c) the criteria make a proposal; only the owner's confirmation takes the cap to 500.
    trade(client, desk.live, agent, "live-00-sell", "SELL", "101", "0.5")
    for index in range(1, 20):
        round_trip(client, desk.live, agent, f"live-{index:02d}")
    progress = _capital(client)["progress"]
    assert (progress["closed_trades"], progress["missing"]) == (20, ["STEP_DAYS"])
    assert approvals("APPROVE_STEP") == []
    desk.shift["step"] = 15
    maintain()
    maintain()
    proposals = approvals("APPROVE_STEP")
    assert [(item.status, item.step, item.actor_id) for item in proposals] == [
        ("PENDING", 1, "worker")
    ]
    shown = _capital(client)
    assert shown["proposal"]["id"] == proposals[0].id
    evidence = shown["proposal"]["evidence"]
    assert (evidence["from_cap"], evidence["to_cap"]) == ("100", "500")
    assert (evidence["closed_trades"], evidence["days"]) == (20, 15)
    assert Decimal(evidence["pnl"]) == Decimal("10")
    assert (shown["step"], shown["cap"], status()) == (0, "100", "live_min")
    assert account().live_step == 0
    still_big = queue_live(agent, "live-still-too-big", quantity="1.5")
    maintain()
    assert "STEP_CAP" in order("live-still-too-big").reasons
    assert still_big.client_order_id not in desk.live.book
    confirmed = client.post(
        f"/api/approvals/{proposals[0].id}/decision", json={"confirm": "APPROVE_STEP"}
    )
    assert confirmed.status_code == 200, confirmed.text
    assert (confirmed.json()["step"], confirmed.json()["cap"]) == (1, "500")
    assert confirmed.json()["strategy_status"] == "live_scaled"
    assert confirmed.json()["proposal"]["status"] == "CONFIRMED"
    book = account()
    assert (book.live_step, book.live_cash) == (1, Decimal("510"))
    assert status() == "live_scaled"
    assert desk.live_alerts("Step raised")

    # (e) the emergency pause cancels what is open at the broker.
    mark(client, "100")
    resting = place(client, agent, "live-resting", "0.5")
    maintain()
    assert order("live-resting").state == "SUBMITTED"
    paused = client.post("/api/risk/kill", json={"confirm": "SUSPEND_NEW_ORDERS"})
    assert paused.status_code == 200, paused.text
    assert (paused.json()["orders_cancelled"], paused.json()["orders_pending"]) == (1, 0)
    assert desk.live.book[resting.client_order_id]["status"] == "CANCELED"
    assert order("live-resting").state == "CANCELLED"
    blocked = client.post(
        "/api/orders",
        json={"agent_id": agent["id"], "quantity": "0.5", "idempotency_key": "live-while-paused"},
    )
    assert "KILL_SWITCH" in blocked.json()["reasons"]
    assert client.post("/api/risk/resume", json={"confirm": "RESUME_ORDERS"}).status_code == 200
    monitor(client, agent)

    # (f) with live_trading_enabled=false nothing reaches the adapter.
    monkeypatch.setattr(cfg, "live_trading_enabled", False)
    mark(client, "100")
    off = client.post(
        "/api/orders",
        json={"agent_id": agent["id"], "quantity": "0.5", "idempotency_key": "live-flag-off-api"},
    )
    assert "LIVE_DISABLED" in off.json()["reasons"]
    queue_live(agent, "live-flag-off")
    before = len(desk.live.requests)
    maintain()
    maintain()
    switched_off = order("live-flag-off")
    assert (switched_off.state, switched_off.reasons) == ("REJECTED", ["LIVE_DISABLED"])
    assert len(desk.live.requests) == before
    monkeypatch.setattr(cfg, "live_trading_enabled", True)

    # (d) a drawdown above the limit takes the strategy back to PAPER by itself.
    trade(client, desk.live, agent, "live-last-buy", "BUY", "100", "1")
    mark(client, "45")
    maintain()
    book = account()
    assert (book.live_step, book.live_step_started_at) == (0, None)
    assert agent_mode(agent) == "PAPER"
    assert status() == "paper"
    assert [item.status for item in approvals("APPROVE_LIVE")] == ["REVOKED"]
    assert desk.live_alerts("retreated to PAPER: DRAWDOWN")
    with SessionLocal() as db:
        lesson = db.scalars(
            select(Lesson).where(Lesson.summary == "Capital real recuou para paper")
        ).one()
    assert (lesson.origin, lesson.context) == ("live", {"strategy_id": STRATEGY})
    assert "drawdown" in lesson.cause
    gate = _gate(client)
    assert "HUMAN_APPROVAL" in gate["send_blockers"]
    # The retreat left the real position open. A close under the stop still sells it.
    assert client.put(f"/api/agents/{agent['id']}", json={"stop_pct": "0.05"}).status_code == 200
    desk.live.last["BTCUSDT"] = "45"
    monkeypatch.setattr(cfg, "autonomous_signals", True)
    assert autonomous() == 1
    maintain()
    sold = desk.posts(desk.live)[-1]
    assert (sold["side"], sold["type"]) == ("SELL", "MARKET")
    assert Decimal(sold["quantity"]) == Decimal("1")
    assert "price" not in sold
    with SessionLocal() as db:
        protective = db.scalar(select(Order).where(Order.purpose == "EXIT"))
        left = db.scalar(select(Position.quantity).where(Position.mode == "LIVE"))
    assert (protective.state, protective.side, protective.filled_quantity) == (
        "FILLED",
        "SELL",
        Decimal("1"),
    )
    assert left == Decimal(0)
    monkeypatch.setattr(cfg, "autonomous_signals", False)
    after = queue_live(agent, "live-after-retreat")
    maintain()
    assert order("live-after-retreat").state == "REJECTED"
    assert after.client_order_id not in desk.live.book
