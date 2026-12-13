"""Each lock of the LIVE send, alone. Every case starts from a strategy really trading at
step 0 with an anchored real book, breaks one thing, and shows that the queued order is closed
with that reason and that no order request reached the production exchange."""

from datetime import timedelta
from decimal import Decimal

import ccxt
import pytest
from fake_binance import live_broker, paper_broker
from live_kit import (
    STRATEGY,
    account,
    go_live,
    open_desk,
    queue_live,
    save_key,
    switch,
    tenant,
    trade,
    trader,
)
from paper_kit import audits, mark, order, place, publish
from sqlalchemy import delete, select, update

from app.adapters.base import BrokerRejected, OrderRequest
from app.config import settings
from app.db import SessionLocal
from app.models import (
    Account,
    Agent,
    Approval,
    BrokerCredential,
    Experiment,
    Order,
    StrategyVersion,
    now,
)
from app.services.dispatch import process_order
from app.worker import maintain, tick
from app.workers import execution


def _change(statement) -> None:
    with SessionLocal.begin() as db:
        db.execute(statement)


def _flag_off(desk, agent, monkeypatch):
    monkeypatch.setattr(settings(), "live_trading_enabled", False)


def _paused(desk, agent, monkeypatch):
    _change(update(Account).values(killed=True))


def _approval_revoked(desk, agent, monkeypatch):
    _change(update(Approval).where(Approval.decision == "APPROVE_LIVE").values(status="REVOKED"))


def _approval_rejected(desk, agent, monkeypatch):
    with SessionLocal.begin() as db:
        db.add(
            Approval(
                tenant_id=tenant(),
                strategy_id=STRATEGY,
                actor_id="owner",
                decision="REJECT_LIVE",
                status="CONFIRMED",
                created_at=now() + timedelta(seconds=1),
            )
        )


def _status_candidate(desk, agent, monkeypatch):
    _change(
        update(StrategyVersion).where(StrategyVersion.id == STRATEGY).values(status="candidate")
    )


def _status_demoted(desk, agent, monkeypatch):
    _change(update(StrategyVersion).where(StrategyVersion.id == STRATEGY).values(status="demoted"))


def _alerts_off(desk, agent, monkeypatch):
    monkeypatch.setattr(settings(), "telegram_bot_token", "")


def _key_can_withdraw(desk, agent, monkeypatch):
    _change(
        update(BrokerCredential)
        .where(BrokerCredential.mode == "LIVE")
        .values(withdraw_enabled=True)
    )


def _book_diverged(desk, agent, monkeypatch):
    _change(update(Account).values(live_reconcile_status="diverged"))


def _paper_slipped(desk, agent, monkeypatch):
    _change(
        update(Order)
        .where(Order.idempotency_key == "paper-evidence-03")
        .values(slippage_bps=Decimal("30"))
    )


def _paper_trades_gone(desk, agent, monkeypatch):
    _change(
        update(Order)
        .where(Order.idempotency_key.in_(["paper-evidence-04", "paper-evidence-05"]))
        .values(state="CANCELLED")
    )


def _no_key(desk, agent, monkeypatch):
    _change(delete(BrokerCredential).where(BrokerCredential.mode == "LIVE"))


def _paper_connection(desk, agent, monkeypatch):
    broker = paper_broker(desk.paper)
    monkeypatch.setattr(
        "app.services.broker_access.BROKER_FACTORY", lambda db, tenant, mode: broker
    )


def _agent_back_to_paper(desk, agent, monkeypatch):
    _change(update(Agent).where(Agent.id == agent["id"]).values(mode="PAPER"))


def _agent_paused(desk, agent, monkeypatch):
    _change(update(Agent).where(Agent.id == agent["id"]).values(state="PAUSED"))


def _no_baseline(desk, agent, monkeypatch):
    _change(delete(Experiment).where(Experiment.strategy_id == STRATEGY))


def _step_closed(desk, agent, monkeypatch):
    _change(update(Account).values(live_step_started_at=None))


LOCKS = [
    ("LIVE_DISABLED", _flag_off),
    ("KILL_SWITCH", _paused),
    ("HUMAN_APPROVAL", _approval_revoked),
    ("HUMAN_APPROVAL", _approval_rejected),
    ("STRATEGY_NOT_LIVE", _status_candidate),
    ("STRATEGY_NOT_READY", _status_demoted),
    ("ALERTS_OFF", _alerts_off),
    ("WITHDRAW_ENABLED", _key_can_withdraw),
    ("RECONCILIATION", _book_diverged),
    ("SLIPPAGE", _paper_slipped),
    ("PAPER_TRADES", _paper_trades_gone),
    ("NO_BROKER", _no_key),
    ("BROKER_MODE", _paper_connection),
    ("AGENT_NOT_LIVE", _agent_back_to_paper),
    ("AGENT_NOT_MONITORING", _agent_paused),
    ("NO_BASELINE", _no_baseline),
    ("STEP_NOT_OPEN", _step_closed),
]


@pytest.mark.parametrize(("reason", "breaker"), LOCKS, ids=[f"{r}-{b.__name__}" for r, b in LOCKS])
def test_each_lock_refuses_the_live_send(client, monkeypatch, reason, breaker):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    assert account().live_synced_at is not None
    assert account().live_reconcile_status == "ok"
    breaker(desk, agent, monkeypatch)
    queued = queue_live(agent, "locked")
    posts = (desk.posts(desk.live), desk.posts(desk.paper))
    maintain()
    maintain()
    refused = order("locked")
    assert refused.state == "REJECTED"
    assert reason in refused.reasons
    assert refused.submitted_at is None
    assert (desk.posts(desk.live), desk.posts(desk.paper)) == posts == ([], [])
    assert queued.client_order_id not in desk.live.book
    assert {"order_id": queued.id, "reasons": refused.reasons} in audits("order.rejected")
    if reason != "ALERTS_OFF":
        assert desk.live_alerts(f"Order {queued.id} rejected: ")


def test_the_same_order_leaves_when_every_lock_holds(client, monkeypatch):
    """The control of the cases above: nothing broken, the same queued order is sent."""
    desk, agent = go_live(client, monkeypatch)
    maintain()
    queued = queue_live(agent, "locked")
    maintain()
    assert order("locked").state == "SUBMITTED"
    assert [item["newClientOrderId"] for item in desk.posts(desk.live)] == [queued.client_order_id]
    assert desk.posts(desk.paper) == []


def test_step_cap_and_step_exposure(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    queue_live(agent, "one-cent-over", quantity="1", price="100.01")
    maintain()
    # The order carries 100.01. Cash, agent capital and the step cap are all 100, so the
    # notional checks refuse it together with the step cap. The candle close is 100.
    assert order("one-cent-over").reasons == ["INSUFFICIENT_CASH", "AGENT_CAPITAL", "STEP_CAP"]
    assert desk.posts(desk.live) == []
    trade(client, desk.live, agent, "held-position", "BUY", "100", "0.6")
    resting = place(client, agent, "resting-buy", "0.3")
    maintain()
    assert order("resting-buy").state == "SUBMITTED"
    sent = len(desk.posts(desk.live))
    # 60 held and 30 resting leave 10 of the 100: a buy of 20 is within the cap but not the room.
    offered = client.post(
        "/api/orders",
        json={"agent_id": agent["id"], "quantity": "0.2", "idempotency_key": "no-room-api"},
    )
    assert offered.json()["accepted"] is False
    assert "STEP_EXPOSURE" in offered.json()["reasons"]
    queue_live(agent, "no-room", quantity="0.2")
    maintain()
    assert "STEP_EXPOSURE" in order("no-room").reasons
    queue_live(agent, "fits", quantity="0.1")
    maintain()
    assert order("fits").state == "SUBMITTED"
    assert len(desk.posts(desk.live)) == sent + 1
    assert resting.client_order_id in desk.live.book


def test_a_fee_taken_from_the_asset_bought_stops_new_buys(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    bought = place(client, agent, "fee-in-btc", "0.2")
    maintain()
    desk.live.fill(bought.client_order_id, "0.2", commission="0.0002", asset="BTC")
    maintain()
    booked = order("fee-in-btc")
    assert (booked.state, booked.broker_fees) == ("FILLED", {"BTC": "0.0002"})
    assert booked.fee == Decimal("0.02")
    sent = len(desk.posts(desk.live))
    queue_live(agent, "after-fee", quantity="0.2")
    maintain()
    refused = order("after-fee")
    assert refused.state == "REJECTED"
    assert "FEE_IN_BASE" in refused.reasons
    assert len(desk.posts(desk.live)) == sent


def test_a_live_order_too_long_in_the_queue_expires_unsent(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    queued = queue_live(agent, "stale")
    age = timedelta(seconds=settings().order_ttl_seconds + 5)
    _change(update(Order).where(Order.id == queued.id).values(created_at=now() - age))
    maintain()
    expired = order("stale")
    assert (expired.state, expired.reasons) == ("EXPIRED", ["QUEUE_TIMEOUT"])
    assert desk.posts(desk.live) == []
    assert desk.live_alerts("EXPIRED: QUEUE_TIMEOUT")


def test_live_sell_needs_a_real_position(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    queue_live(agent, "naked-sell", side="SELL")
    maintain()
    refused = order("naked-sell")
    assert (refused.state, refused.reasons) == ("REJECTED", ["NO_POSITION"])
    assert desk.posts(desk.live) == []


def test_a_position_close_can_only_sell_what_the_real_book_holds(client, monkeypatch):
    """Orders marked as a position close skip the strategy locks, so they are held to the
    only thing they exist for: selling a real position."""
    desk, agent = go_live(client, monkeypatch)
    maintain()
    buy = queue_live(agent, "flatten-buy")
    sell = queue_live(agent, "flatten-sell", side="SELL")
    _change(update(Order).where(Order.id.in_([buy.id, sell.id])).values(purpose="FLATTEN"))
    maintain()
    assert (order("flatten-buy").state, order("flatten-buy").reasons) == (
        "REJECTED",
        ["FLATTEN_SELL_ONLY"],
    )
    assert (order("flatten-sell").state, order("flatten-sell").reasons) == (
        "REJECTED",
        ["NO_POSITION"],
    )
    assert desk.posts(desk.live) == []


def test_live_send_waits_for_the_book_to_be_anchored(client, monkeypatch):
    """A real order never anchors the book on its way out: with no anchor it stays queued,
    untouched, until the reconciliation pass has read the account."""
    desk, agent = go_live(client, monkeypatch)
    assert account().live_synced_at is None
    monkeypatch.setattr(settings(), "reconcile_interval_seconds", 3600)
    execution._next["reconcile"] = execution.clock() + 3600
    queued = queue_live(agent, "early")
    maintain()
    maintain()
    waiting = order("early")
    assert (waiting.state, waiting.submitted_at) == ("QUEUED", None)
    assert desk.posts(desk.live) == []
    execution.reset()
    maintain()
    assert account().live_synced_at is not None
    assert account().live_baseline == {"USDT": "5000"}
    assert account().live_cash == Decimal("100")
    maintain()
    assert order("early").state == "SUBMITTED"
    assert [item["newClientOrderId"] for item in desk.posts(desk.live)] == [queued.client_order_id]


def test_a_new_live_key_anchors_the_book_again(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    assert account().live_synced_at is not None
    assert save_key(client, "LIVE").status_code == 201
    assert account().live_synced_at is None
    assert account().paper_synced_at is not None


def test_live_reply_lost_is_adopted_and_never_sent_twice(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    desk.live.fail("POST", "/order", ccxt.RequestTimeout("lost reply"), after=True)
    queued = queue_live(agent, "lost-reply")
    maintain()
    assert order("lost-reply").state == "QUEUED"
    assert order("lost-reply").submitted_at is not None
    maintain()
    assert order("lost-reply").state == "SUBMITTED"
    assert len(desk.posts(desk.live)) == 1
    assert queued.client_order_id in desk.live.book


def test_live_send_with_unknown_outcome_is_never_repeated(client, monkeypatch):
    """The request was lost before the exchange saw it. PAPER would send again; LIVE waits
    and then closes the order, because the exchange may still register the first attempt."""
    desk, agent = go_live(client, monkeypatch)
    maintain()
    desk.live.fail("POST", "/order", ccxt.RequestTimeout("lost request"))
    queued = queue_live(agent, "unknown")
    maintain()
    for _ in range(3):
        maintain()
    waiting = order("unknown")
    assert waiting.state == "QUEUED"
    assert len(desk.posts(desk.live)) == 1
    late = timedelta(seconds=settings().order_ttl_seconds + 5)
    _change(update(Order).where(Order.id == queued.id).values(submitted_at=now() - late))
    maintain()
    closed = order("unknown")
    assert (closed.state, closed.reasons) == ("EXPIRED", ["SEND_UNCONFIRMED"])
    assert len(desk.posts(desk.live)) == 1
    assert queued.client_order_id not in desk.live.book
    assert desk.live_alerts("EXPIRED: SEND_UNCONFIRMED")


def test_live_orders_only_leave_through_the_execution_worker(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    queued = queue_live(agent, "direct")
    with SessionLocal.begin() as db:
        assert process_order(db, queued.id, queued.tenant_id) is False
    assert tick() == 0
    assert order("direct").state == "QUEUED"
    assert desk.posts(desk.live) == []


def test_the_adapter_never_crosses_paper_and_live(client, monkeypatch):
    desk = open_desk(client, monkeypatch)
    live, paper = live_broker(desk.live), paper_broker(desk.paper)
    price, quantity = Decimal("100"), Decimal("0.5")
    with pytest.raises(BrokerRejected) as crossed:
        live.submit(OrderRequest("cross-1", "BTC/USDT", "BUY", quantity, price, "PAPER"))
    assert (crossed.value.reason, crossed.value.sent) == ("BROKER_MODE", False)
    with pytest.raises(BrokerRejected) as crossed:
        paper.submit(OrderRequest("cross-2", "BTC/USDT", "BUY", quantity, price, "LIVE"))
    assert (crossed.value.reason, crossed.value.sent) == ("BROKER_MODE", False)
    # A connection that says LIVE over a sandbox client, and one that says PAPER over a
    # production client, are refused by where the client really points.
    with pytest.raises(BrokerRejected) as wrong:
        live_broker(desk.paper).submit(
            OrderRequest("cross-3", "BTC/USDT", "BUY", quantity, price, "LIVE")
        )
    assert (wrong.value.reason, wrong.value.sent) == ("NOT_PRODUCTION", False)
    with pytest.raises(BrokerRejected) as wrong:
        paper_broker(desk.live).submit(
            OrderRequest("cross-4", "BTC/USDT", "BUY", quantity, price, "PAPER")
        )
    assert (wrong.value.reason, wrong.value.sent) == ("NOT_TESTNET", False)
    with pytest.raises(BrokerRejected) as wrong:
        paper.permissions()
    assert wrong.value.reason == "NOT_PRODUCTION"
    assert desk.live.requests == desk.paper.requests == []
    assert (live.environment(), paper.environment()) == ("LIVE", "PAPER")


def test_a_venue_atlas_does_not_send_to_rejects_instead_of_waiting(client, monkeypatch):
    desk = open_desk(client, monkeypatch)
    publish("alpaca-strat", None)
    agent = trader(client, "alpaca-strat")
    saved = client.post(
        "/api/brokers/credentials",
        json={
            "venue": "alpaca",
            "mode": "PAPER",
            "api_key": "some-key",
            "api_secret": "some-secret",
        },
    )
    assert saved.status_code == 201
    assert switch(client, agent, "PAPER").status_code == 200
    mark(client, "100")
    place(client, agent, "alpaca-order", "0.5")
    maintain()
    refused = order("alpaca-order")
    assert (refused.state, refused.reasons) == ("REJECTED", ["VENUE_UNSUPPORTED"])
    assert desk.paper.requests == desk.live.requests == []


def test_paper_and_live_books_use_their_own_connection(client, monkeypatch):
    """One agent history, two books: the paper order went to the testnet with the paper key,
    the real one to production with the live key, and neither exchange saw the other's."""
    desk, agent = go_live(client, monkeypatch)
    maintain()
    real = trade(client, desk.live, agent, "real-order", "BUY", "100", "0.5")
    with SessionLocal.begin() as db:
        db.execute(update(Agent).where(Agent.id == agent["id"]).values(mode="PAPER"))
    mark(client, "100")
    practice = place(client, agent, "practice", "0.5")
    maintain()
    assert order("practice").state == "SUBMITTED"
    assert (order("practice").mode, real.mode) == ("PAPER", "LIVE")
    assert set(desk.live.book) == {real.client_order_id}
    assert set(desk.paper.book) == {practice.client_order_id}
    with SessionLocal() as db:
        modes = sorted(
            db.scalars(select(BrokerCredential.mode).where(BrokerCredential.tenant_id == tenant()))
        )
    assert modes == ["LIVE", "PAPER"]
