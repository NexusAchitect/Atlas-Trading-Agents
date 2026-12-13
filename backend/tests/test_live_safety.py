"""The safety locks around real money: the key, the emergency pause, closing positions, the
alert channel and what the screens are told."""

from decimal import Decimal

import pytest
from live_kit import (
    STRATEGY,
    account,
    agent_mode,
    go_live,
    open_desk,
    queue_live,
    save_key,
    switch,
    trade,
    trader,
)
from paper_kit import audits, mark, order, place, publish
from sqlalchemy import delete, select

from app.config import settings
from app.db import SessionLocal
from app.models import Agent, BrokerCredential, Position
from app.worker import maintain


def _credentials(mode: str = "LIVE") -> list[BrokerCredential]:
    with SessionLocal() as db:
        return list(db.scalars(select(BrokerCredential).where(BrokerCredential.mode == mode)))


def _live_positions() -> list[tuple[Decimal, Decimal]]:
    with SessionLocal() as db:
        rows = db.scalars(select(Position).where(Position.mode == "LIVE"))
        return [(row.quantity, row.cost) for row in rows]


def _state(agent: dict) -> str:
    with SessionLocal() as db:
        return db.get(Agent, agent["id"]).state


KEYS = [
    ({"enableWithdrawals": True}, "WITHDRAWALS"),
    ({"enableInternalTransfer": True}, "INTERNAL_TRANSFER"),
    ({"enableWithdrawals": True, "enableInternalTransfer": True}, "WITHDRAWALS,INTERNAL_TRANSFER"),
    ({"enableWithdrawals": None}, "WITHDRAWALS"),
    ({"enableWithdrawals": "false"}, "WITHDRAWALS"),
]


@pytest.mark.parametrize(("permissions", "named"), KEYS)
def test_live_key_that_can_move_money_out_is_refused(client, monkeypatch, permissions, named):
    desk = open_desk(client, monkeypatch)
    for name, value in permissions.items():
        if value is None:
            del desk.live.restrictions[name]
        else:
            desk.live.restrictions[name] = value
    refused = save_key(client, "LIVE")
    assert (refused.status_code, refused.json()["detail"]) == (
        422,
        f"Live key must be trade-only: {named}",
    )
    assert _credentials() == []
    assert audits("broker.credential") == []
    assert desk.posts(desk.live) == []


def test_live_key_whose_permissions_cannot_be_read_is_refused(client, monkeypatch):
    desk = open_desk(client, monkeypatch)
    desk.live.down = True
    unreachable = save_key(client, "LIVE")
    assert (unreachable.status_code, unreachable.json()["detail"]) == (
        502,
        "Broker permissions could not be read",
    )
    desk.live.down = False
    desk.live.refuse("GET", "/apiRestrictions", -2015, "Invalid API-key, IP, or permissions.")
    denied = save_key(client, "LIVE")
    assert (denied.status_code, denied.json()["detail"]) == (
        502,
        "Broker permissions could not be read",
    )
    desk.live.restrictions = ["not", "a", "permission", "map"]
    garbled = save_key(client, "LIVE")
    assert (garbled.status_code, garbled.json()["detail"]) == (
        502,
        "Broker permissions could not be read",
    )
    elsewhere = client.post(
        "/api/brokers/credentials",
        json={
            "venue": "alpaca",
            "mode": "LIVE",
            "api_key": "some-key",
            "api_secret": "some-secret",
        },
    )
    assert (elsewhere.status_code, elsewhere.json()["detail"]) == (
        422,
        "Live keys are only accepted for binance",
    )
    assert _credentials() == []
    assert audits("broker.credential") == []


def test_trade_only_live_key_is_stored_and_paper_keys_are_not_asked(client, monkeypatch):
    desk = open_desk(client, monkeypatch)
    assert save_key(client, "PAPER").status_code == 201
    assert desk.live.requests == desk.paper.requests == []
    saved = save_key(client, "LIVE")
    assert saved.status_code == 201
    assert saved.json() == {"venue": "binance", "mode": "LIVE", "withdraw_enabled": False}
    assert [(verb, path) for verb, path, _ in desk.live.requests] == [("GET", "/apiRestrictions")]
    assert desk.paper.requests == []
    stored = _credentials()
    assert len(stored) == 1
    assert "live-key" not in stored[0].key_cipher
    assert "live-secret" not in stored[0].secret_cipher


def test_a_key_that_gains_withdrawal_later_closes_the_live_send(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    desk.live.restrictions["enableWithdrawals"] = True
    maintain()
    assert [item.withdraw_enabled for item in _credentials()] == [True]
    assert audits("broker.key_unsafe") == [{"reasons": ["WITHDRAWALS"]}]
    assert len(desk.live_alerts("Live key is no longer trade-only: WITHDRAWALS")) == 1
    gate = client.get("/api/capital").json()["strategies"][0]
    assert gate["send_blockers"] == ["WITHDRAW_ENABLED"]
    queue_live(agent, "unsafe-key")
    maintain()
    assert "WITHDRAW_ENABLED" in order("unsafe-key").reasons
    assert desk.posts(desk.live) == []
    assert len(audits("broker.key_unsafe")) == 1
    # Saving the same unsafe key again is refused; a trade-only one opens the send again.
    assert save_key(client, "LIVE").status_code == 422
    assert [item.withdraw_enabled for item in _credentials()] == [True]
    desk.live.restrictions["enableWithdrawals"] = False
    assert save_key(client, "LIVE").status_code == 201
    assert client.get("/api/capital").json()["strategies"][0]["send_blockers"] == []


def test_a_key_whose_permissions_stop_being_readable_closes_the_live_send(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    # An exchange that cannot be reached decides nothing about the key.
    desk.live.down = True
    maintain()
    desk.live.down = False
    assert [item.withdraw_enabled for item in _credentials()] == [False]
    desk.live.restrictions = ["not", "a", "permission", "map"]
    maintain()
    assert [item.withdraw_enabled for item in _credentials()] == [True]
    assert audits("broker.key_unsafe") == [{"reasons": ["PERMISSIONS_UNREADABLE"]}]
    queue_live(agent, "unreadable-key")
    maintain()
    assert "WITHDRAW_ENABLED" in order("unreadable-key").reasons
    assert desk.posts(desk.live) == []


def test_emergency_pause_cancels_paper_and_live_orders_and_keeps_real_positions(
    client, monkeypatch
):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    trade(client, desk.live, agent, "real-position", "BUY", "100", "0.2")
    publish("paper-strat", None)
    practice = trader(client, "paper-strat", capital="100", name="Practice")
    assert switch(client, practice, "PAPER").status_code == 200
    mark(client, "100")
    real = place(client, agent, "real-resting", "0.5")
    paper = place(client, practice, "paper-resting", "0.5")
    maintain()
    assert (order("real-resting").state, order("paper-resting").state) == ("SUBMITTED", "SUBMITTED")
    unsent = queue_live(agent, "real-unsent", quantity="0.1")
    paused = client.post("/api/risk/kill", json={"confirm": "SUSPEND_NEW_ORDERS"})
    assert paused.status_code == 200, paused.text
    assert paused.json() == {
        "killed": True,
        "positions_closed": False,
        "orders_cancelled": 2,
        "orders_pending": 0,
    }
    assert desk.live.book[real.client_order_id]["status"] == "CANCELED"
    assert desk.paper.book[paper.client_order_id]["status"] == "CANCELED"
    states = [order(key).state for key in ("real-resting", "paper-resting", "real-unsent")]
    assert states == ["CANCELLED", "CANCELLED", "CANCELLED"]
    assert unsent.client_order_id not in desk.live.book
    assert audits("kill.orders_withdrawn") == [{"closed": 2, "waiting": 0}]
    assert desk.live_alerts(f"Order {real.id} BUY BTC/USDT CANCELLED")
    # The real position is not sold by the pause.
    assert _live_positions() == [(Decimal("0.2"), Decimal("20"))]
    assert [item["side"] for item in desk.posts(desk.live)] == ["BUY", "BUY"]
    assert (_state(agent), _state(practice)) == ("SUSPENDED", "SUSPENDED")
    queue_live(agent, "while-paused", quantity="0.1")
    maintain()
    assert "KILL_SWITCH" in order("while-paused").reasons
    assert len(desk.posts(desk.live)) == 2


def test_pause_holds_even_when_the_broker_and_the_alert_fail(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    resting = place(client, agent, "real-resting", "0.5")
    maintain()

    def no_telegram(call, timeout=0):
        raise OSError("telegram is down")

    monkeypatch.setattr("app.services.alerts.request.urlopen", no_telegram)
    desk.live.down = True
    paused = client.post("/api/risk/kill", json={"confirm": "SUSPEND_NEW_ORDERS"})
    assert paused.status_code == 200, paused.text
    assert (paused.json()["orders_cancelled"], paused.json()["orders_pending"]) == (0, 1)
    assert account().killed is True
    assert order("real-resting").state == "SUBMITTED"
    assert audits("kill.orders_withdrawn") == [{"closed": 0, "waiting": 1}]
    # The follow-up keeps trying while the pause lasts.
    desk.live.down = False
    maintain()
    assert order("real-resting").state == "CANCELLED"
    assert desk.live.book[resting.client_order_id]["status"] == "CANCELED"
    assert len(desk.posts(desk.live)) == 1


def test_flag_off_pulls_resting_live_orders_back_and_sends_nothing(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    resting = place(client, agent, "real-resting", "0.5")
    maintain()
    monkeypatch.setattr(settings(), "live_trading_enabled", False)
    maintain()
    assert order("real-resting").state == "CANCELLED"
    assert desk.live.book[resting.client_order_id]["status"] == "CANCELED"
    assert len(desk.posts(desk.live)) == 1
    quiet = len(desk.live.requests)
    for _ in range(3):
        maintain()
    assert len(desk.live.requests) == quiet


def test_closing_real_positions_needs_the_typed_confirmation(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    trade(client, desk.live, agent, "real-position", "BUY", "100", "0.5")
    sent = len(desk.posts(desk.live))
    for body in ({}, {"confirm": "yes"}, {"confirm": "SUSPEND_NEW_ORDERS"}, {"confirm": ""}):
        assert client.post("/api/risk/flatten", json=body).status_code == 422
    # The pause, even asked to close positions, never sells the real ones.
    paused = client.post(
        "/api/risk/kill", json={"confirm": "SUSPEND_NEW_ORDERS", "close_positions": True}
    )
    assert paused.json()["positions_closed"] is False
    maintain()
    assert _live_positions() == [(Decimal("0.5"), Decimal("50"))]
    assert len(desk.posts(desk.live)) == sent
    assert audits("risk.flatten") == []


def test_owner_closes_real_positions_with_every_strategy_lock_closed(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    trade(client, desk.live, agent, "real-position", "BUY", "100", "0.5")
    assert (
        client.post(
            "/api/approvals", json={"strategy_id": STRATEGY, "confirm": "REJECT_LIVE"}
        ).status_code
        == 200
    )
    assert client.post("/api/risk/kill", json={"confirm": "SUSPEND_NEW_ORDERS"}).status_code == 200
    assert (agent_mode(agent), account().killed) == ("PAPER", True)
    # The retreat and the pause left the real position where it was.
    assert _live_positions() == [(Decimal("0.5"), Decimal("50"))]
    shown = client.get("/api/capital").json()
    assert [(row["symbol"], Decimal(row["quantity"])) for row in shown["positions"]] == [
        ("BTC/USDT", Decimal("0.5"))
    ]
    desk.live.last["BTCUSDT"] = "98"
    closing = client.post("/api/risk/flatten", json={"confirm": "CLOSE_LIVE_POSITIONS"})
    assert closing.status_code == 200, closing.text
    body = closing.json()
    assert body["skipped"] == []
    assert [(row["purpose"], row["side"], row["mode"], row["state"]) for row in body["orders"]] == [
        ("FLATTEN", "SELL", "LIVE", "QUEUED")
    ]
    assert Decimal(body["orders"][0]["quantity"]) == Decimal("0.5")
    # Asking twice does not sell twice.
    again = client.post("/api/risk/flatten", json={"confirm": "CLOSE_LIVE_POSITIONS"})
    assert again.json() == {"orders": [], "skipped": []}
    maintain()
    sold = desk.posts(desk.live)[-1]
    assert (sold["side"], sold["type"], sold["quantity"]) == ("SELL", "MARKET", "0.5")
    assert "price" not in sold
    assert len(desk.posts(desk.live)) == 2
    assert desk.posts(desk.paper) == []
    with SessionLocal() as db:
        closed = db.get(type(order("real-position")), body["orders"][0]["id"])
    assert (closed.state, closed.filled_quantity) == ("FILLED", Decimal("0.5"))
    assert _live_positions() == [(Decimal(0), Decimal(0))]
    assert account().live_cash == Decimal("99")
    assert client.get("/api/capital").json()["positions"] == []
    assert audits("risk.flatten") == [
        {"orders": [body["orders"][0]["id"]], "skipped": []},
        {"orders": [], "skipped": []},
    ]
    assert desk.live_alerts("Owner asked to close real positions: 1 market sell(s)")
    assert desk.live_alerts(f"Order {closed.id} SELL BTC/USDT filled")
    maintain()
    assert account().live_reconcile_status == "ok"


def test_closing_real_positions_fails_closed(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    empty = client.post("/api/risk/flatten", json={"confirm": "CLOSE_LIVE_POSITIONS"})
    assert empty.json() == {"orders": [], "skipped": []}
    trade(client, desk.live, agent, "real-position", "BUY", "100", "0.5")
    sent = len(desk.posts(desk.live))
    desk.live.down = True
    unreachable = client.post("/api/risk/flatten", json={"confirm": "CLOSE_LIVE_POSITIONS"})
    assert (unreachable.status_code, unreachable.json()["detail"]) == (502, "Broker request failed")
    desk.live.down = False
    monkeypatch.setattr(settings(), "live_trading_enabled", False)
    off = client.post("/api/risk/flatten", json={"confirm": "CLOSE_LIVE_POSITIONS"})
    assert (off.status_code, off.json()["detail"]) == (409, "Live trading is disabled")
    monkeypatch.setattr(settings(), "live_trading_enabled", True)
    # Queued while the flag was on and switched off before the send: closed without a call.
    queued = client.post("/api/risk/flatten", json={"confirm": "CLOSE_LIVE_POSITIONS"}).json()
    monkeypatch.setattr(settings(), "live_trading_enabled", False)
    calls = len(desk.live.requests)
    maintain()
    with SessionLocal() as db:
        refused = db.get(type(order("real-position")), queued["orders"][0]["id"])
    assert (refused.state, refused.reasons) == ("REJECTED", ["LIVE_DISABLED"])
    assert len(desk.live.requests) == calls
    monkeypatch.setattr(settings(), "live_trading_enabled", True)
    with SessionLocal.begin() as db:
        db.execute(delete(BrokerCredential).where(BrokerCredential.mode == "LIVE"))
    keyless = client.post("/api/risk/flatten", json={"confirm": "CLOSE_LIVE_POSITIONS"})
    assert (keyless.status_code, keyless.json()["detail"]) == (409, "Live credentials are required")
    assert len(desk.posts(desk.live)) == sent
    assert _live_positions() == [(Decimal("0.5"), Decimal("50"))]


def test_closing_sells_only_what_the_account_really_holds(client, monkeypatch):
    """The exchange took the buy's fee in BTC, so the account holds less than the book."""
    desk, agent = go_live(client, monkeypatch)
    maintain()
    bought = place(client, agent, "fee-in-btc", "0.2")
    maintain()
    desk.live.fill(bought.client_order_id, "0.2", commission="0.0002", asset="BTC")
    maintain()
    closing = client.post("/api/risk/flatten", json={"confirm": "CLOSE_LIVE_POSITIONS"}).json()
    assert Decimal(closing["orders"][0]["quantity"]) == Decimal("0.1998")
    maintain()
    assert desk.posts(desk.live)[-1]["quantity"] == "0.1998"
    assert desk.live.wallet["BTC"] == Decimal(0)
    assert [quantity for quantity, _cost in _live_positions()] == [Decimal("0.0002")]
    # What is left only exists in the book: there is nothing to sell at the exchange.
    dust = client.post("/api/risk/flatten", json={"confirm": "CLOSE_LIVE_POSITIONS"}).json()
    assert dust == {"orders": [], "skipped": ["BTC/USDT"]}


def test_live_order_is_cancelled_at_the_broker_through_the_api(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    resting = place(client, agent, "real-resting", "0.5")
    maintain()
    desk.live.down = True
    failed = client.post(f"/api/orders/{resting.id}/cancel")
    assert (failed.status_code, failed.json()["detail"]) == (502, "Broker request failed")
    desk.live.down = False
    with SessionLocal.begin() as db:
        db.execute(delete(BrokerCredential).where(BrokerCredential.mode == "LIVE"))
    keyless = client.post(f"/api/orders/{resting.id}/cancel")
    assert (keyless.status_code, keyless.json()["detail"]) == (
        409,
        "Broker credentials are missing",
    )
    assert order("real-resting").state == "SUBMITTED"
    assert save_key(client, "LIVE").status_code == 201
    cancelled = client.post(f"/api/orders/{resting.id}/cancel")
    assert cancelled.status_code == 200, cancelled.text
    assert order("real-resting").state == "CANCELLED"
    assert desk.live.book[resting.client_order_id]["status"] == "CANCELED"
    assert desk.paper.requests == [] or all(
        path != "/order" for _verb, path, _params in desk.paper.requests
    )


def test_order_rows_say_why_an_order_was_refused(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    queue_live(agent, "over-the-cap", quantity="1.5")
    maintain()
    desk.live.refuse(
        "POST", "/order", -2010, "Account has insufficient balance for requested action."
    )
    place(client, agent, "broker-says-no", "0.5")
    maintain()
    rows = {row["id"]: row for row in client.get("/api/orders").json()}
    capped = rows[order("over-the-cap").id]
    assert (capped["state"], capped["purpose"], capped["reason_detail"]) == (
        "REJECTED",
        "STRATEGY",
        None,
    )
    assert "STEP_CAP" in capped["reasons"]
    refused = rows[order("broker-says-no").id]
    assert (refused["state"], refused["reasons"]) == ("REJECTED", ["INSUFFICIENT_FUNDS"])
    assert "insufficient balance" in refused["reason_detail"]
    assert desk.live_alerts(f"Order {refused['id']} rejected: INSUFFICIENT_FUNDS")
    placed = place(client, agent, "accepted-one", "0.5")
    assert (placed.reasons, placed.reason_detail, placed.purpose) == (None, None, "STRATEGY")


def test_live_divergence_stops_the_real_book_only(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    before = client.get("/api/operation/live").json()
    assert (before["reconciliation"]["status"], before["anchored"]) == ("pending", False)
    maintain()
    shown = client.get("/api/operation/live").json()
    assert (shown["reconciliation"]["status"], shown["anchored"]) == ("ok", True)
    assert [(row["strategy_id"], row["agents"], row["drifted"]) for row in shown["strategies"]] == [
        (STRATEGY, 1, False)
    ]
    # Money left the account without an Atlas order explaining it.
    desk.live.wallet["USDT"] -= Decimal("300")
    maintain()
    book = account()
    assert (book.live_reconcile_status, book.live_reconcile_reasons) == ("diverged", ["BALANCE"])
    assert book.paper_reconcile_status == "ok"
    assert _state(agent) == "SUSPENDED"
    assert audits("broker.diverged") == [{"reasons": ["BALANCE"], "mode": "LIVE"}]
    assert desk.live_alerts("Divergence: BALANCE")
    shown = client.get("/api/operation/live").json()
    assert shown["reconciliation"]["reasons"] == ["BALANCE"]
    assert client.get("/api/capital").json()["strategies"][0]["send_blockers"] == ["RECONCILIATION"]
    queue_live(agent, "after-divergence")
    maintain()
    assert "RECONCILIATION" in order("after-divergence").reasons
    assert desk.posts(desk.live) == []
