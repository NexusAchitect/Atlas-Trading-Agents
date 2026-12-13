import json
import re
from datetime import timedelta
from decimal import Decimal

import ccxt
import pytest
from conftest import signup
from fake_binance import FakeBinance, paper_broker
from paper_kit import (
    SYMBOL,
    account,
    agent_row,
    audits,
    connect,
    mark,
    order,
    paper_agent,
    place,
    publish,
    round_trip,
    set_ticker,
)
from sqlalchemy import func, select, text

from app.adapters.brokers import (
    BrokerRejected,
    BrokerUnavailable,
    DuplicateOrder,
    OrderRequest,
)
from app.config import settings
from app.db import SessionLocal
from app.domain.backtest import run
from app.domain.client_id import client_order_id
from app.models import (
    Agent,
    Execution,
    Lesson,
    Order,
    Position,
    SignalEmission,
    StrategyVersion,
    User,
    now,
)
from app.services.drift import MIN_CLOSED_TRADES, measure
from app.services.generator import prompt
from app.services.reconcile import CASH_FLOOR
from app.services.review import SLIPPAGE_LIMIT_BPS, loss_limit
from app.worker import maintain, tick
from app.workers import execution as paper_worker

ACCEPTED = re.compile(r"^[a-zA-Z0-9_-]{1,36}$")


class Clock:
    """Wall clock the tests can move forward."""

    def __init__(self):
        self.ahead = timedelta(0)

    def __call__(self):
        return now() + self.ahead

    def advance(self, seconds: int) -> None:
        self.ahead += timedelta(seconds=seconds)


@pytest.fixture
def clock(monkeypatch):
    moving = Clock()
    monkeypatch.setattr("app.services.order_sync.now", moving)
    return moving


def _desk(client, monkeypatch, email: str, balances: dict[str, str] | None = None):
    signup(client, email)
    exchange = connect(monkeypatch, balances)
    agent = paper_agent(client)
    mark(client, "100")
    return exchange, agent


def _executions(placed: Order) -> list[tuple[Decimal, Decimal]]:
    with SessionLocal() as db:
        rows = db.execute(
            select(Execution.quantity, Execution.price)
            .where(Execution.order_id == placed.id)
            .order_by(Execution.created_at)
        )
        return [(quantity, price) for quantity, price in rows]


def _lessons(origin: str = "live") -> list[Lesson]:
    with SessionLocal() as db:
        return list(
            db.scalars(select(Lesson).where(Lesson.origin == origin).order_by(Lesson.created_at))
        )


def _status(strategy_id: str) -> str:
    with SessionLocal() as db:
        return db.get(StrategyVersion, strategy_id).status


def _alert() -> str:
    path = settings().mail_dir.parent / "alerts" / "latest.json"
    return json.loads(path.read_text())["message"]


def test_client_order_id_is_short_accepted_and_stable(client):
    tenant = "0b1c2d3e-4f50-4a61-8b72-9c83a4d5e6f7"
    key = "sig-0b1c2d3e-4f50-4a61-8b72-9c83a4d5e6f7-2026-12-12T10:00:00+00:00-SELL"[:80]
    first = client_order_id(tenant, key)
    assert len(key) > 36
    assert len(first) == 36
    assert ACCEPTED.match(first)
    assert client_order_id(tenant, key) == first
    assert client_order_id(tenant, key + "x") != first
    assert client_order_id("other-tenant", key) != first
    with SessionLocal() as db:
        migrated = db.scalar(
            text(
                "SELECT 'atlas-' || substr(encode(sha256(convert_to("
                "CAST(:tenant AS text) || ':' || CAST(:key AS text), 'UTF8')), 'hex'), 1, 30)"
            ),
            {"tenant": tenant, "key": key},
        )
    assert migrated == first
    signup(client, "client-id@example.com")
    agent = paper_agent(client, mode="SIMULATION")
    mark(client, "100")
    placed = place(client, agent, "client-id-order-1")
    assert placed.client_order_id == client_order_id(placed.tenant_id, "client-id-order-1")
    assert ACCEPTED.match(placed.client_order_id)
    assert placed.submitted_at is None


def test_paper_order_lifecycle(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "lifecycle@example.com")
    placed = place(client, agent, "lifecycle-buy-1")
    assert placed.mode == "PAPER"
    assert tick() == 0
    assert order("lifecycle-buy-1").state == "QUEUED"
    assert exchange.requests == []

    assert maintain() == 1
    sent = order("lifecycle-buy-1")
    assert sent.state == "SUBMITTED"
    assert sent.submitted_at is not None
    assert sent.filled_quantity == 0
    posts = [
        params for verb, path, params in exchange.requests if (verb, path) == ("POST", "/order")
    ]
    assert len(posts) == 1
    assert posts[0]["newClientOrderId"] == sent.client_order_id != sent.idempotency_key
    assert posts[0]["symbol"] == "BTCUSDT"
    assert posts[0]["side"] == "BUY"
    assert posts[0]["type"] == "LIMIT"
    assert (posts[0]["quantity"], posts[0]["price"]) == ("1", "100")
    assert account().paper_cash == Decimal("10000")
    assert account().paper_currency == "USDT"
    assert audits("broker.balance_synced") == [
        {"currency": "USDT", "previous": "100000.00000000", "paper_cash": "10000"}
    ]

    exchange.fill(sent.client_order_id, "0.4", commission="0.04")
    assert maintain() == 0
    partial = order("lifecycle-buy-1")
    assert partial.state == "PARTIAL"
    assert partial.filled_quantity == Decimal("0.4")
    assert partial.fee == Decimal("0.04")
    assert account().paper_cash == Decimal("9959.96")
    assert maintain() == 0
    assert maintain() == 0
    assert _executions(placed) == [(Decimal("0.4"), Decimal("100"))]
    assert account().paper_cash == Decimal("9959.96")

    exchange.fill(sent.client_order_id, "0.6", price="99.5", commission="0.06")
    assert maintain() == 0
    assert maintain() == 0
    done = order("lifecycle-buy-1")
    assert done.state == "FILLED"
    assert done.filled_quantity == Decimal("1")
    assert done.fee == Decimal("0.10")
    # Filled 30 bps below the limit of a BUY: better than expected, so the sign is negative.
    assert done.slippage_bps == Decimal("-30")
    assert done.broker_fees == {"USDT": "0.10"}
    assert _executions(placed) == [
        (Decimal("0.4"), Decimal("100")),
        (Decimal("0.6"), Decimal("99.5")),
    ]
    book = account()
    assert book.paper_cash == Decimal("9900.20")
    assert book.paper_cash == exchange.wallet["USDT"]
    assert book.cash == Decimal("100000")
    assert (book.paper_reconcile_status, book.paper_reconcile_reasons) == ("ok", [])
    with SessionLocal() as db:
        position = db.scalars(select(Position)).one()
        assert (position.quantity, position.cost) == (Decimal("1"), Decimal("99.80"))
    assert exchange.count("POST", "/order") == 1
    assert exchange.count("DELETE", "/order") == 0
    assert agent_row(agent).state == "MONITORING"
    assert set(exchange.asked_modes) == {"PAPER"}
    assert [Decimal(item["quantity"]) for item in audits("order.partial")] == [Decimal("0.4")]
    assert [
        (Decimal(item["quantity"]), Decimal(item["price"]), Decimal(item["fee"]))
        for item in audits("order.filled")
    ] == [(Decimal("0.6"), Decimal("99.5"), Decimal("0.06"))]


def test_stuck_order_is_cancelled_at_the_broker_and_expires(client, monkeypatch, clock):
    exchange, agent = _desk(client, monkeypatch, "expiry@example.com")
    placed = place(client, agent, "expiry-buy-1")
    assert maintain() == 1
    clock.advance(settings().order_ttl_seconds - 30)
    assert maintain() == 0
    assert order("expiry-buy-1").state == "SUBMITTED"
    assert exchange.count("DELETE", "/order") == 0

    clock.advance(60)
    exchange.fail("DELETE", "/order", ccxt.RequestTimeout("cancel timed out"))
    assert maintain() == 0
    assert order("expiry-buy-1").state == "SUBMITTED"
    assert exchange.book[placed.client_order_id]["status"] == "NEW"

    assert maintain() == 0
    expired = order("expiry-buy-1")
    assert expired.state == "EXPIRED"
    assert expired.filled_quantity == 0
    assert exchange.book[placed.client_order_id]["status"] == "CANCELED"
    assert exchange.count("DELETE", "/order") == 2
    assert account().paper_cash == Decimal("10000")
    assert audits("order.expired") == [{"order_id": placed.id, "filled_quantity": "0E-8"}]
    assert maintain() == 0
    assert exchange.count("DELETE", "/order") == 2


def test_partial_fill_is_kept_when_the_rest_expires(client, monkeypatch, clock):
    exchange, agent = _desk(client, monkeypatch, "partial-expiry@example.com")
    placed = place(client, agent, "partial-expiry-1")
    assert maintain() == 1
    exchange.fill(placed.client_order_id, "0.25", commission="0.025")
    clock.advance(settings().order_ttl_seconds + 1)
    exchange.fail("DELETE", "/order", ccxt.NetworkError("connection reset"))
    assert maintain() == 0
    untouched = order("partial-expiry-1")
    assert (untouched.state, untouched.filled_quantity) == ("SUBMITTED", Decimal(0))
    assert account().paper_cash == Decimal("10000")
    assert _executions(placed) == []

    assert maintain() == 0
    expired = order("partial-expiry-1")
    assert (expired.state, expired.filled_quantity) == ("EXPIRED", Decimal("0.25"))
    assert expired.fee == Decimal("0.025")
    assert _executions(placed) == [(Decimal("0.25"), Decimal("100"))]
    assert account().paper_cash == Decimal("9974.975")
    assert account().paper_reconcile_status == "ok"


def test_order_filled_while_expiring_is_booked_not_expired(client, monkeypatch, clock):
    exchange, agent = _desk(client, monkeypatch, "race@example.com")
    placed = place(client, agent, "race-buy-1")
    assert maintain() == 1
    clock.advance(settings().order_ttl_seconds + 1)
    exchange.before(
        "DELETE", "/order", lambda: exchange.fill(placed.client_order_id, "1", commission="0.1")
    )
    assert maintain() == 0
    filled = order("race-buy-1")
    assert (filled.state, filled.filled_quantity, filled.fee) == (
        "FILLED",
        Decimal("1"),
        Decimal("0.1"),
    )
    assert account().paper_cash == Decimal("9899.9")
    assert audits("order.expired") == []


def test_send_with_unknown_outcome_is_queried_before_resending(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "timeout@example.com")
    placed = place(client, agent, "timeout-buy-1")
    exchange.fail("POST", "/order", ccxt.RequestTimeout("no reply"), after=True)
    assert maintain() == 0
    waiting = order("timeout-buy-1")
    assert waiting.state == "QUEUED"
    assert waiting.submitted_at is not None
    assert list(exchange.book) == [placed.client_order_id]
    assert audits("order.rejected") == []

    assert maintain() == 1
    adopted = order("timeout-buy-1")
    assert adopted.state == "SUBMITTED"
    assert exchange.count("POST", "/order") == 1
    assert list(exchange.book) == [placed.client_order_id]
    exchange.fill(placed.client_order_id, "1", commission="0.1")
    assert maintain() == 0
    assert order("timeout-buy-1").state == "FILLED"
    assert account().paper_cash == Decimal("9899.9")


def test_send_that_never_arrived_is_sent_once(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "lost@example.com")
    placed = place(client, agent, "lost-buy-1")
    exchange.fail("POST", "/order", ccxt.NetworkError("connection refused"))
    assert maintain() == 0
    assert order("lost-buy-1").state == "QUEUED"
    assert exchange.book == {}
    assert agent_row(agent).state == "MONITORING"

    assert maintain() == 1
    assert order("lost-buy-1").state == "SUBMITTED"
    assert list(exchange.book) == [placed.client_order_id]
    assert exchange.count("POST", "/order") == 2
    assert exchange.count("GET", "/order") >= 1


def test_duplicate_order_error_becomes_a_query(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "duplicate@example.com")
    placed = place(client, agent, "duplicate-buy-1")
    earlier = paper_broker(exchange).submit(
        OrderRequest(placed.client_order_id, SYMBOL, "BUY", Decimal("1"), Decimal("100"), "PAPER")
    )
    assert earlier.state == "SUBMITTED"
    exchange.fill(placed.client_order_id, "0.5", commission="0.05")
    with pytest.raises(DuplicateOrder):
        paper_broker(exchange).submit(
            OrderRequest(
                placed.client_order_id, SYMBOL, "BUY", Decimal("1"), Decimal("100"), "PAPER"
            )
        )

    assert maintain() == 1
    adopted = order("duplicate-buy-1")
    assert (adopted.state, adopted.filled_quantity) == ("PARTIAL", Decimal("0.5"))
    assert adopted.fee == Decimal("0.05")
    assert list(exchange.book) == [placed.client_order_id]
    assert audits("order.rejected") == []
    assert _executions(placed) == [(Decimal("0.5"), Decimal("100"))]


def test_exchange_filter_violation_is_rejected(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "filter@example.com")
    small = place(client, agent, "filter-lot-1", quantity="0.000001")
    assert maintain() == 1
    assert order("filter-lot-1").state == "REJECTED"
    assert exchange.count("POST", "/order") == 0
    assert audits("order.rejected")[-1] == {
        "order_id": small.id,
        "reasons": ["EXCHANGE_FILTER"],
        "detail": "LOT_SIZE,NOTIONAL",
    }
    assert "EXCHANGE_FILTER" in _alert()
    assert order("filter-lot-1").submitted_at is None

    naked = place(client, agent, "filter-naked-sell-1", side="SELL")
    assert maintain() == 1
    assert order("filter-naked-sell-1").state == "REJECTED"
    assert exchange.count("POST", "/order") == 0
    assert audits("order.rejected")[-1] == {"order_id": naked.id, "reasons": ["NO_POSITION"]}

    mark(client, "100.005")
    set_ticker(exchange, "100.005")
    off_tick = place(client, agent, "filter-tick-1")
    assert maintain() == 1
    assert order("filter-tick-1").state == "REJECTED"
    assert exchange.count("POST", "/order") == 0
    assert audits("order.rejected")[-1]["detail"] == "PRICE_FILTER"
    assert audits("order.rejected")[-1]["order_id"] == off_tick.id

    mark(client, "100")
    set_ticker(exchange, "100")
    refused = place(client, agent, "filter-exchange-1")
    exchange.refuse("POST", "/order", -1013, "Filter failure: NOTIONAL")
    assert maintain() == 1
    assert order("filter-exchange-1").state == "REJECTED"
    assert order("filter-exchange-1").submitted_at is not None
    assert audits("order.rejected")[-1]["order_id"] == refused.id
    assert audits("order.rejected")[-1]["reasons"] == ["EXCHANGE_FILTER"]
    assert exchange.book == {}
    assert account().paper_cash == Decimal("10000")

    unlisted = paper_agent(client, name="Unlisted", symbol="DOGE/USDT")
    mark(client, "100", "DOGE/USDT")
    place(client, unlisted, "filter-symbol-1")
    assert maintain() == 1
    assert order("filter-symbol-1").state == "REJECTED"
    assert audits("order.rejected")[-1]["reasons"] == ["UNKNOWN_SYMBOL"]
    assert account().paper_reconcile_status == "ok"


def test_adapter_maps_states_fees_and_errors():
    exchange = FakeBinance({"USDT": "1000.5", "BTC": "0", "BNB": "2", "XRP": "0"})
    broker = paper_broker(exchange)

    def send(client_id: str, side: str = "BUY"):
        return broker.submit(
            OrderRequest(client_id, SYMBOL, side, Decimal("2"), Decimal("100"), "PAPER")
        )

    opened = send("atlas-states-1")
    assert (opened.state, opened.filled, opened.fee) == ("SUBMITTED", Decimal(0), Decimal(0))
    assert broker.fetch_order("atlas-missing", SYMBOL) is None
    assert [item.client_order_id for item in broker.open_orders([SYMBOL])] == ["atlas-states-1"]

    exchange.fill("atlas-states-1", "1", commission="0.1")
    quote_fee = broker.fetch_order("atlas-states-1", SYMBOL)
    assert (quote_fee.state, quote_fee.filled) == ("PARTIAL", Decimal("1"))
    assert (quote_fee.fee, quote_fee.fees, quote_fee.unpriced) == (
        Decimal("0.1"),
        {"USDT": Decimal("0.1")},
        (),
    )
    exchange.fill("atlas-states-1", "1", price="98", commission="0.001", asset="BTC")
    base_fee = broker.fetch_order("atlas-states-1", SYMBOL, Decimal("1"))
    assert (base_fee.state, base_fee.filled, base_fee.price) == (
        "FILLED",
        Decimal("2"),
        Decimal("99"),
    )
    assert base_fee.fee == Decimal("0.1") + Decimal("0.001") * Decimal("99")
    assert base_fee.fees == {"USDT": Decimal("0.1"), "BTC": Decimal("0.001")}
    assert base_fee.cost == Decimal("198")

    send("atlas-states-2")
    exchange.fill("atlas-states-2", "2", commission="0.0003", asset="BNB")
    other_fee = broker.fetch_order("atlas-states-2", SYMBOL)
    assert (other_fee.state, other_fee.fee) == ("FILLED", Decimal(0))
    assert other_fee.fees == {"BNB": Decimal("0.0003")}
    assert other_fee.unpriced == ("BNB",)

    for client_id, status, state in (
        ("atlas-states-3", "CANCELED", "CANCELLED"),
        ("atlas-states-4", "EXPIRED", "EXPIRED"),
        ("atlas-states-5", "REJECTED", "REJECTED"),
    ):
        send(client_id)
        exchange.end(client_id, status)
        assert broker.fetch_order(client_id, SYMBOL).state == state
    send("atlas-states-6")
    broker.cancel("atlas-states-6", SYMBOL)
    assert broker.fetch_order("atlas-states-6", SYMBOL).state == "CANCELLED"
    broker.cancel("atlas-states-6", SYMBOL)
    broker.cancel("atlas-never-sent", SYMBOL)

    assert broker.balances() == {
        "USDT": exchange.wallet["USDT"],
        "BTC": exchange.wallet["BTC"],
        "BNB": Decimal("1.9997"),
    }
    assert broker.open_orders([SYMBOL, "ETH/USDT", "SYNTH-ETF"]) == []
    assert broker.open_orders() == []

    for error in (
        ccxt.RequestTimeout("slow"),
        ccxt.ExchangeNotAvailable("down"),
        ccxt.RateLimitExceeded("429"),
        ConnectionResetError("reset"),
    ):
        exchange.fail("GET", "/order", error)
        with pytest.raises(BrokerUnavailable):
            broker.fetch_order("atlas-states-1", SYMBOL)
    for code, message, reason in (
        (-2010, "Account has insufficient balance for requested action.", "INSUFFICIENT_FUNDS"),
        (-1013, "Filter failure: LOT_SIZE", "EXCHANGE_FILTER"),
        (-1013, "Filter failure: PRICE_FILTER", "EXCHANGE_FILTER"),
        (-2010, "This symbol is not permitted for this account.", "BROKER_REJECTED"),
    ):
        exchange.refuse("POST", "/order", code, message)
        with pytest.raises(BrokerRejected) as refused:
            send("atlas-states-7")
        assert refused.value.reason == reason
    assert "atlas-states-7" not in exchange.book

    production = FakeBinance()
    production.set_sandbox_mode(False)
    assert paper_broker(exchange).sandboxed() is True
    assert paper_broker(production).sandboxed() is False
    with pytest.raises(BrokerRejected) as blocked:
        paper_broker(production).submit(
            OrderRequest("atlas-states-8", SYMBOL, "BUY", Decimal("2"), Decimal("100"), "PAPER")
        )
    assert (blocked.value.reason, blocked.value.sent) == ("NOT_TESTNET", False)
    assert production.requests == []
    assert all(isinstance(params.get("quantity", ""), str) for _, _, params in exchange.requests)


def test_reconciliation_tolerates_fees_and_residue(client, monkeypatch):
    exchange, agent = _desk(
        client, monkeypatch, "reconcile@example.com", {"USDT": "10000", "BTC": "0.5", "BNB": "1"}
    )
    simulated = paper_agent(client, name="Simulated", mode="SIMULATION")
    first = place(client, agent, "reconcile-buy-1")
    assert maintain() == 1
    exchange.fill(first.client_order_id, "1", commission="0.001", asset="BTC")
    assert maintain() == 0
    base_fee = order("reconcile-buy-1")
    assert (base_fee.state, base_fee.fee) == ("FILLED", Decimal("0.1"))
    assert base_fee.broker_fees == {"BTC": "0.001"}
    assert account().paper_cash == Decimal("9899.9")
    assert exchange.wallet == {
        "USDT": Decimal("9900"),
        "BTC": Decimal("1.499"),
        "BNB": Decimal("1"),
    }
    assert account().paper_reconcile_status == "ok"

    second = place(client, agent, "reconcile-buy-2")
    assert maintain() == 1
    exchange.fill(second.client_order_id, "1", commission="0.0002", asset="BNB")
    assert maintain() == 0
    other_fee = order("reconcile-buy-2")
    # A fee charged in BNB has no price here: the ledger books the taker fee over the notional
    # (100 x 0.1%) instead of zero, so the result is never flattered.
    assert (other_fee.state, other_fee.fee) == ("FILLED", Decimal("0.1"))
    assert other_fee.broker_fees == {"BNB": "0.0002"}
    assert audits("order.filled")[-1]["unpriced_fees"] == ["BNB"]
    book = account()
    assert (book.paper_reconcile_status, book.paper_reconcile_reasons) == ("ok", [])
    assert book.paper_reconciled_at is not None
    assert book.paper_baseline == {"BNB": "1", "BTC": "0.5"}

    exchange.wallet["USDT"] -= CASH_FLOOR / 2
    assert maintain() == 0
    assert account().paper_reconcile_status == "ok"
    assert agent_row(agent).state == "MONITORING"
    assert agent_row(simulated).state == "MONITORING"
    assert audits("broker.diverged") == []


@pytest.mark.parametrize(
    ("tamper", "reasons"),
    [
        (lambda exchange: exchange.wallet.update(USDT=exchange.wallet["USDT"] - 50), ["BALANCE"]),
        (lambda exchange: exchange.wallet.update(BTC=exchange.wallet["BTC"] + 1), ["POSITIONS"]),
        (
            lambda exchange: paper_broker(exchange).submit(
                OrderRequest("manual-1", SYMBOL, "BUY", Decimal("1"), Decimal("90"), "PAPER")
            ),
            ["ORDERS"],
        ),
    ],
)
def test_real_divergence_suspends_only_paper_agents(client, monkeypatch, tamper, reasons):
    exchange, agent = _desk(client, monkeypatch, "diverged@example.com")
    simulated = paper_agent(client, name="Simulated", mode="SIMULATION")
    placed = place(client, agent, "diverged-buy-1")
    assert maintain() == 1
    exchange.fill(placed.client_order_id, "1", commission="0.1")
    assert maintain() == 0
    assert account().paper_reconcile_status == "ok"

    tamper(exchange)
    assert maintain() == 0
    book = account()
    assert (book.paper_reconcile_status, book.paper_reconcile_reasons) == ("diverged", reasons)
    assert agent_row(agent).state == "SUSPENDED"
    assert agent_row(simulated).state == "MONITORING"
    assert audits("broker.diverged") == [{"reasons": reasons}]
    assert _alert() == f"Divergence: {reasons[0]}"
    assert maintain() == 0
    assert audits("broker.diverged") == [{"reasons": reasons}]
    shown = client.get("/api/operation/paper").json()["reconciliation"]
    assert (shown["status"], shown["reasons"]) == ("diverged", reasons)


def test_fill_landing_during_reconciliation_is_not_a_divergence(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "landing@example.com")
    placed = place(client, agent, "landing-buy-1")
    assert maintain() == 1
    assert account().paper_reconcile_status == "ok"
    exchange.before(
        "GET", "/account", lambda: exchange.fill(placed.client_order_id, "1", commission="0.1")
    )
    assert maintain() == 0
    landed = order("landing-buy-1")
    assert (landed.state, landed.filled_quantity, landed.fee) == (
        "FILLED",
        Decimal("1"),
        Decimal("0.1"),
    )
    book = account()
    assert (book.paper_reconcile_status, book.paper_reconcile_reasons) == ("ok", [])
    assert book.paper_cash == Decimal("9899.9")
    assert agent_row(agent).state == "MONITORING"
    assert audits("broker.diverged") == []


def test_kill_switch_withdraws_working_paper_orders(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "kill-paper@example.com")
    held = place(client, agent, "kill-paper-held")
    assert maintain() == 1
    exchange.fill(held.client_order_id, "1")
    assert maintain() == 0
    working = place(client, agent, "kill-paper-working")
    assert maintain() == 1
    unsent = place(client, agent, "kill-paper-unsent")
    killed = client.post(
        "/api/risk/kill", json={"confirm": "SUSPEND_NEW_ORDERS", "close_positions": True}
    )
    assert killed.status_code == 200, killed.text
    assert killed.json()["positions_closed"] is False
    assert (killed.json()["orders_cancelled"], killed.json()["orders_pending"]) == (1, 0)
    assert order("kill-paper-unsent").state == "CANCELLED"
    # The pause itself cancels at the broker; it no longer waits for the next worker pass.
    assert order("kill-paper-working").state == "CANCELLED"
    assert exchange.book[working.client_order_id]["status"] == "CANCELED"
    assert maintain() == 0
    assert order("kill-paper-working").state == "CANCELLED"
    assert exchange.book[working.client_order_id]["status"] == "CANCELED"
    assert unsent.client_order_id not in exchange.book
    book = account()
    assert book.cash == Decimal("100000")
    # The testnet charged nothing, so the book adds the instrument taker (0.1% of 100).
    assert book.paper_cash == Decimal("9899.9")
    assert order("kill-paper-held").fee == Decimal("0.1")
    assert book.paper_reconcile_status == "ok"
    with SessionLocal() as db:
        assert db.scalars(select(Position.quantity)).one() == Decimal("1")
    assert exchange.wallet["BTC"] == Decimal("1")


def test_paper_broker_is_built_once_per_credential(client):
    signup(client, "broker-cache@example.com")
    paper_agent(client)
    from app.services.broker_access import resolve_broker

    with SessionLocal() as db:
        tenant = db.scalars(select(User.tenant_id)).one()
        first = resolve_broker(db, tenant, "PAPER")
        assert resolve_broker(db, tenant, "PAPER") is first
        assert (first.name, first.testnet, first.key) == ("binance", True, "paper-key")
        assert first.client is None
        assert resolve_broker(db, tenant, "LIVE") is None
    saved = client.post(
        "/api/brokers/credentials",
        json={"venue": "binance", "mode": "PAPER", "api_key": "rotated", "api_secret": "secret-2"},
    )
    assert saved.status_code == 201, saved.text
    with SessionLocal() as db:
        rotated = resolve_broker(db, tenant, "PAPER")
        assert rotated is not first
        assert rotated.key == "rotated"
    assert account().paper_synced_at is None


def test_unreachable_broker_is_not_a_divergence(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "unreachable@example.com")
    assert client.get("/api/operation/paper").json()["reconciliation"] == {
        "status": "pending",
        "reasons": [],
        "checked_at": None,
    }
    placed = place(client, agent, "unreachable-buy-1")
    assert maintain() == 1
    exchange.fill(placed.client_order_id, "0.5", commission="0.05")
    exchange.down = True
    assert maintain() == 0
    assert maintain() == 0
    stuck = order("unreachable-buy-1")
    assert (stuck.state, stuck.filled_quantity) == ("SUBMITTED", Decimal(0))
    book = account()
    assert book.paper_reconcile_status == "pending"
    assert book.paper_reconcile_reasons == ["BROKER_UNREACHABLE"]
    assert book.paper_cash == Decimal("10000")
    assert agent_row(agent).state == "MONITORING"
    assert audits("broker.diverged") == []
    shown = client.get("/api/operation/paper").json()["reconciliation"]
    assert (shown["status"], shown["reasons"]) == ("pending", ["BROKER_UNREACHABLE"])
    assert shown["checked_at"] is not None

    queued = place(client, agent, "unreachable-buy-2")
    assert maintain() == 0
    assert order("unreachable-buy-2").state == "QUEUED"

    exchange.down = False
    assert maintain() == 1
    assert order("unreachable-buy-1").state == "PARTIAL"
    assert order("unreachable-buy-2").state == "SUBMITTED"
    assert sorted(exchange.book) == sorted([placed.client_order_id, queued.client_order_id])
    assert account().paper_reconcile_status == "ok"
    assert agent_row(agent).state == "MONITORING"


def test_worker_talks_to_the_broker_on_its_intervals(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "intervals@example.com")
    monkeypatch.setattr(settings(), "paper_poll_seconds", 5)
    monkeypatch.setattr(settings(), "reconcile_interval_seconds", 60)
    moment = {"value": 1000.0}
    monkeypatch.setattr(paper_worker, "clock", lambda: moment["value"])
    paper_worker.reset()

    def calls() -> tuple[int, int, int]:
        return (
            exchange.count("POST", "/order"),
            exchange.count("GET", "/order"),
            exchange.count("GET", "/account"),
        )

    place(client, agent, "intervals-buy-1")
    assert maintain() == 1
    assert calls() == (1, 1, 2)
    for _ in range(4):
        moment["value"] += 1
        assert maintain() == 0
    assert calls() == (1, 1, 2)

    place(client, agent, "intervals-buy-2")
    assert maintain() == 1
    assert calls() == (2, 1, 2)
    moment["value"] += 1
    assert maintain() == 0
    assert calls() == (2, 3, 2)
    moment["value"] += 54
    assert maintain() == 0
    assert calls() == (2, 5, 2)
    moment["value"] += 1
    assert maintain() == 0
    assert calls() == (2, 5, 3)
    moment["value"] += 4
    assert maintain() == 0
    assert calls() == (2, 7, 3)


def test_backtest_reports_the_return_of_each_round_trip():
    script = iter(["BUY", "", "SELL", "BUY", "SELL", "BUY"])

    def scripted(window, position):
        side = next(script)
        return [{"side": side, "quantity": "2"}] if side else []

    bars = [
        {"close": price, "open": price, "high": price, "low": price}
        for price in ("100", "105", "110", "100", "90", "95")
    ]
    report = run(bars, fee_bps=Decimal(0), slippage_bps=Decimal(0), strategy=scripted)
    assert report["pnls"] == [Decimal("20"), Decimal("-20")]
    assert report["returns"] == [Decimal("0.1"), Decimal("-0.1")]
    assert report["open_quantity"] == Decimal("2")
    costly = run(
        bars[:3],
        fee_bps=Decimal(10),
        slippage_bps=Decimal(0),
        strategy=lambda window, position: (
            [{"side": "BUY" if len(window) == 1 else "SELL", "quantity": "1"}]
            if len(window) != 2
            else []
        ),
    )
    assert costly["returns"] == [(Decimal("110") - Decimal("100") - Decimal("0.21")) / Decimal(100)]
    assert loss_limit([Decimal("0.02"), Decimal("-0.01")]) == Decimal("-0.015")
    assert loss_limit([Decimal("0.02")]) == Decimal("-0.005")
    assert loss_limit([]) is None


def test_drift_waits_for_closed_trades_and_demotes_only_its_strategy(client, monkeypatch):
    signup(client, "drift-paper@example.com")
    exchange = connect(monkeypatch)
    publish("paper-strat", ["0.01", "0.02", "0.00", "0.01"])
    publish("other-strat", ["0.01"])
    agent = paper_agent(client, strategy_id="paper-strat")
    other = paper_agent(client, name="Other", strategy_id="other-strat", symbol="ETH/USDT")
    simulated = paper_agent(client, name="Simulated", strategy_id="paper-strat", mode="SIMULATION")
    mark(client, "100")

    opening = place(client, agent, "drift-open-buy")
    assert maintain() == 1
    exchange.fill(opening.client_order_id, "1")
    maintain()
    assert order("drift-open-buy").state == "FILLED"
    assert _status("paper-strat") == "robust"
    assert _lessons() == []
    with SessionLocal() as db:
        tenant = db.scalars(select(User.tenant_id)).one()
        first = measure(db, tenant, "paper-strat")
    assert (first.closed_trades, first.realized, first.drifted) == (0, None, False)
    assert (first.baseline, first.low, first.high) == (
        Decimal("0.01"),
        Decimal("0.005"),
        Decimal("0.015"),
    )

    mark(client, "98")
    set_ticker(exchange, "98")
    closing = place(client, agent, "drift-open-sell", side="SELL")
    assert maintain() == 1
    exchange.fill(closing.client_order_id, "1")
    maintain()
    with SessionLocal() as db:
        one = measure(db, tenant, "paper-strat")
    # Buy 100 and sell 98, plus the taker on each leg (0.1 and 0.098): return -0.02198.
    assert (one.closed_trades, one.realized, one.drifted) == (1, Decimal("-0.02198"), False)
    assert _status("paper-strat") == "robust"
    assert agent_row(agent).state == "MONITORING"

    for index in range(2, MIN_CLOSED_TRADES):
        round_trip(client, exchange, agent, f"drift-trip-{index:02d}", "100", "98")
    assert _status("paper-strat") == "robust"
    row = next(
        item
        for item in client.get("/api/operation/paper").json()["strategies"]
        if item["strategy_id"] == "paper-strat"
    )
    assert (row["closed_trades"], row["min_trades"], row["drifted"]) == (9, 10, False)
    assert Decimal(row["realized"]) == Decimal("-0.02198")

    mark(client, "100")
    set_ticker(exchange, "100")
    last_buy = place(client, agent, "drift-last-buy")
    assert maintain() == 1
    exchange.fill(last_buy.client_order_id, "1")
    maintain()
    mark(client, "98")
    set_ticker(exchange, "98")
    last_sell = place(client, agent, "drift-last-sell", side="SELL")
    resting = place(client, agent, "drift-resting-buy")
    assert maintain() == 2
    exchange.fill(last_sell.client_order_id, "1")
    maintain()

    assert _status("paper-strat") == "demoted"
    assert _status("other-strat") == "robust"
    assert _status("synthetic-trend-v1") == "SIMULATION_ONLY"
    assert agent_row(agent).state == "SUSPENDED"
    assert agent_row(other).state == "MONITORING"
    assert agent_row(simulated).state == "MONITORING"
    drift = [item for item in _lessons() if item.cause.startswith("drift")]
    assert len(drift) == 1
    assert drift[0].context == {"strategy_id": "paper-strat", "symbol": SYMBOL}
    assert drift[0].evidence_id == "paper-strat"
    demoted = audits("strategy.demoted")
    assert len(demoted) == 1
    assert (demoted[0]["strategy_id"], demoted[0]["closed_trades"]) == ("paper-strat", 10)
    assert "paper-strat demoted" in _alert()

    assert order("drift-resting-buy").state == "SUBMITTED"
    maintain()
    assert order("drift-resting-buy").state == "CANCELLED"
    assert exchange.book[resting.client_order_id]["status"] == "CANCELED"
    assert len(audits("strategy.demoted")) == 1
    assert len([item for item in _lessons() if item.cause.startswith("drift")]) == 1

    denied = client.post(
        "/api/orders",
        json={"agent_id": agent["id"], "quantity": "1", "idempotency_key": "drift-after-demotion"},
    )
    assert denied.json()["accepted"] is False
    assert "STRATEGY_UNAVAILABLE" in denied.json()["reasons"]
    shown = {
        item["strategy_id"]: item
        for item in client.get("/api/operation/paper").json()["strategies"]
    }
    assert (shown["paper-strat"]["status"], shown["paper-strat"]["drifted"]) == ("demoted", True)
    assert shown["paper-strat"]["closed_trades"] == 10
    assert (shown["other-strat"]["status"], shown["other-strat"]["drifted"]) == ("robust", False)
    reviewed = client.post("/api/reviews/drift", params={"strategy_id": "other-strat"})
    assert reviewed.json()["status"] == "robust"
    assert reviewed.json()["closed_trades"] == 0


def test_strategy_without_baseline_is_never_demoted(client, monkeypatch):
    signup(client, "no-baseline@example.com")
    exchange = connect(monkeypatch)
    publish("old-strat", None)
    agent = paper_agent(client, strategy_id="old-strat")
    for index in range(MIN_CLOSED_TRADES + 1):
        round_trip(client, exchange, agent, f"old-trip-{index:02d}", "100", "90")
    assert _status("old-strat") == "robust"
    assert agent_row(agent).state == "MONITORING"
    assert _lessons() == []
    row = client.get("/api/operation/paper").json()["strategies"][0]
    assert (row["closed_trades"], row["baseline"], row["low"], row["high"], row["drifted"]) == (
        MIN_CLOSED_TRADES + 1,
        None,
        None,
        None,
        False,
    )
    # 100 to 90, plus taker 0.1 and 0.09.
    assert Decimal(row["realized"]) == Decimal("-0.1019")


def test_live_lesson_is_written_once_and_reaches_the_generator(client, monkeypatch):
    signup(client, "lesson@example.com")
    exchange = connect(monkeypatch)
    publish("lesson-strat", ["0.01", "-0.01"])
    agent = paper_agent(client, strategy_id="lesson-strat")
    round_trip(client, exchange, agent, "lesson-flat", "100", "100")
    round_trip(client, exchange, agent, "lesson-small", "100", "99")
    assert _lessons() == []

    round_trip(client, exchange, agent, "lesson-loss", "100", "97")
    for _ in range(3):
        maintain()
    lessons = _lessons()
    assert len(lessons) == 1
    lesson = lessons[0]
    assert lesson.context == {"symbol": SYMBOL, "strategy_id": "lesson-strat"}
    assert lesson.origin == "live"
    assert "-0.03" in lesson.cause
    assert "-0.015" in lesson.cause
    with SessionLocal() as db:
        closing = db.scalars(
            select(Execution.id)
            .join(Order, Order.id == Execution.order_id)
            .where(Order.idempotency_key == "lesson-loss-sell")
        ).one()
        tenant = db.scalars(select(User.tenant_id)).one()
        same_symbol = prompt(db, tenant, {"symbol": SYMBOL})
        other_symbol = prompt(db, tenant, {"symbol": "ETH/USDT"})
    assert lesson.evidence_id == closing
    line = f"- [live/guidance] {lesson.summary}: {lesson.cause}"
    assert line in same_symbol
    assert line not in other_symbol

    mark(client, "100")
    set_ticker(exchange, "100")
    buy = place(client, agent, "lesson-slip-buy")
    assert maintain() == 1
    exchange.fill(buy.client_order_id, "1", price="100.3")
    maintain()
    assert order("lesson-slip-buy").slippage_bps == Decimal("30") > SLIPPAGE_LIMIT_BPS
    sell = place(client, agent, "lesson-slip-sell", side="SELL")
    assert maintain() == 1
    exchange.fill(sell.client_order_id, "1")
    for _ in range(3):
        maintain()
    lessons = _lessons()
    assert len(lessons) == 2
    assert "slippage de 30.00 bps" in lessons[1].cause
    assert _status("lesson-strat") == "robust"


def test_order_routes_list_and_cancel(client, monkeypatch):
    exchange, agent = _desk(client, monkeypatch, "routes@example.com")
    simulated = paper_agent(client, name="Simulated", mode="SIMULATION", symbol="SYNTH-ETF")
    place(client, simulated, "routes-sim-1")
    assert tick() == 1
    first = place(client, agent, "routes-paper-1")
    assert maintain() == 1
    exchange.fill(first.client_order_id, "0.5", commission="0.05")
    assert maintain() == 0
    second = place(client, agent, "routes-paper-2")

    listed = client.get("/api/orders", params={"mode": "PAPER"})
    assert listed.status_code == 200, listed.text
    rows = listed.json()
    assert [row["id"] for row in rows] == [second.id, first.id]
    assert set(rows[1]) == {
        "id",
        "agent_id",
        "symbol",
        "side",
        "mode",
        "state",
        "quantity",
        "filled_quantity",
        "price",
        "fee",
        "slippage_bps",
        "created_at",
        "submitted_at",
        "purpose",
        "reasons",
        "reason_detail",
    }
    assert (rows[1]["purpose"], rows[1]["reasons"], rows[1]["reason_detail"]) == (
        "STRATEGY",
        None,
        None,
    )
    assert rows[1]["agent_id"] == agent["id"]
    assert (rows[1]["symbol"], rows[1]["side"], rows[1]["mode"]) == (SYMBOL, "BUY", "PAPER")
    assert (rows[1]["state"], rows[0]["state"]) == ("PARTIAL", "QUEUED")
    assert all(
        isinstance(rows[1][name], str)
        for name in ("quantity", "filled_quantity", "price", "fee", "slippage_bps")
    )
    assert Decimal(rows[1]["filled_quantity"]) == Decimal("0.5")
    assert Decimal(rows[1]["fee"]) == Decimal("0.05")
    assert rows[1]["submitted_at"] is not None
    assert rows[0]["submitted_at"] is None
    everything = client.get("/api/orders").json()
    assert len(everything) == 3
    assert [row["mode"] for row in client.get("/api/orders?mode=SIMULATION").json()] == [
        "SIMULATION"
    ]
    assert client.get("/api/orders?mode=LIVE").json() == []
    assert client.get("/api/orders?mode=paper").status_code == 422

    requests = len(exchange.requests)
    local = client.post(f"/api/orders/{second.id}/cancel")
    assert local.status_code == 200, local.text
    assert local.json() == {"id": second.id, "state": "CANCELLED", "filled_quantity": "0E-8"}
    assert len(exchange.requests) == requests
    assert maintain() == 0
    assert second.client_order_id not in exchange.book

    exchange.down = True
    failed = client.post(f"/api/orders/{first.id}/cancel")
    assert failed.status_code == 502
    assert failed.json()["detail"] == "Broker request failed"
    assert order("routes-paper-1").state == "PARTIAL"
    exchange.down = False

    remote = client.post(f"/api/orders/{first.id}/cancel")
    assert remote.status_code == 200, remote.text
    assert remote.json()["id"] == first.id
    assert remote.json()["state"] == "CANCELLED"
    assert Decimal(remote.json()["filled_quantity"]) == Decimal("0.5")
    assert exchange.book[first.client_order_id]["status"] == "CANCELED"
    assert exchange.count("DELETE", "/order") == 2

    again = client.post(f"/api/orders/{first.id}/cancel")
    assert again.status_code == 409
    assert again.json()["detail"] == "Order is not open"
    missing = client.post("/api/orders/00000000-0000-0000-0000-000000000000/cancel")
    assert missing.status_code == 404
    assert missing.json()["detail"] == "Order not found"
    assert [item["state"] for item in audits("order.cancel")] == ["CANCELLED", "CANCELLED"]

    third = place(client, agent, "routes-paper-3")
    assert maintain() == 1
    exchange.before(
        "DELETE", "/order", lambda: exchange.fill(third.client_order_id, "1", commission="0.1")
    )
    raced = client.post(f"/api/orders/{third.id}/cancel")
    assert raced.status_code == 200, raced.text
    assert raced.json()["state"] == "FILLED"
    assert Decimal(raced.json()["filled_quantity"]) == Decimal("1")
    assert order("routes-paper-3").fee == Decimal("0.1")

    token = client.headers.pop("X-CSRF-Token")
    assert client.post(f"/api/orders/{third.id}/cancel").status_code == 403
    client.headers["X-CSRF-Token"] = token
    client.post("/api/auth/logout")
    client.cookies.clear()
    assert client.get("/api/orders").status_code == 401
    assert client.get("/api/operation/paper").status_code == 401
    signup(client, "routes-other@example.com")
    assert client.get("/api/orders").json() == []
    assert client.post(f"/api/orders/{first.id}/cancel").status_code == 404
    assert client.get("/api/operation/paper").json() == {
        "reconciliation": {"status": "pending", "reasons": [], "checked_at": None},
        "strategies": [],
    }


def test_operation_route_reports_reconciliation_and_strategies(client, monkeypatch):
    signup(client, "operation@example.com")
    exchange = connect(monkeypatch)
    publish("shown-strat", ["0.01", "0.03"])
    agent = paper_agent(client, strategy_id="shown-strat")
    paper_agent(client, name="Twin", strategy_id="shown-strat")
    paper_agent(client, name="Simulated", mode="SIMULATION")
    before = client.get("/api/operation/paper")
    assert before.status_code == 200, before.text
    assert before.json() == {
        "reconciliation": {"status": "pending", "reasons": [], "checked_at": None},
        "strategies": [
            {
                "strategy_id": "shown-strat",
                "name": "Strategy shown-strat",
                "status": "robust",
                "agents": 2,
                "closed_trades": 0,
                "min_trades": 10,
                "baseline": "0.02000000",
                "low": "0.01000000",
                "high": "0.03000000",
                "realized": None,
                "drifted": False,
            }
        ],
    }
    round_trip(client, exchange, agent, "operation-trip", "100", "102")
    after = client.get("/api/operation/paper").json()
    assert after["reconciliation"]["status"] == "ok"
    assert after["reconciliation"]["reasons"] == []
    assert after["reconciliation"]["checked_at"] is not None
    assert after["strategies"][0]["closed_trades"] == 1
    # 100 to 102, minus taker 0.1 and 0.102, over the entry of 100.
    assert after["strategies"][0]["realized"] == "0.01798000"
    assert after["strategies"][0]["drifted"] is False


def test_signal_preview_runs_the_strategy_of_the_agent(client, monkeypatch):
    signup(client, "preview@example.com")
    connect(monkeypatch)
    source = "def on_bar(bars, position):\n    return [{'side': 'SELL', 'quantity': '7'}]\n"
    publish("preview-strat", None, source=source)
    custom = paper_agent(client, name="Custom", strategy_id="preview-strat")
    builtin = paper_agent(client, name="Builtin")
    mark(client, "100")
    shown = client.get("/api/signals/preview", params={"agent_id": custom["id"]})
    assert shown.status_code == 200, shown.text
    assert shown.json()["intents"] == [{"side": "SELL", "quantity": "7"}]
    assert shown.json()["bar_time"]
    default = client.get("/api/signals/preview", params={"agent_id": builtin["id"]})
    assert default.status_code == 200, default.text
    assert default.json()["intents"] != shown.json()["intents"]
    with SessionLocal() as db:
        assert list(db.scalars(select(SignalEmission))) == []
        assert db.scalar(select(func.count()).select_from(Order)) == 0


def test_live_orders_never_reach_a_paper_connection(client, monkeypatch, clock):
    """With live trading off and only a testnet connection, a queued LIVE order is refused
    without any request, and LIVE orders marked as working are not asked about on the testnet."""
    exchange, agent = _desk(client, monkeypatch, "live-paper@example.com")
    live_agent = paper_agent(client, name="Live")
    working = place(client, agent, "live-desk-paper-1")
    with SessionLocal.begin() as db:
        row = db.get(Agent, live_agent["id"])
        row.mode = "LIVE"
        for key, state, sent in (
            ("live-queued-1", "QUEUED", None),
            ("live-sent-1", "SUBMITTED", now()),
            ("live-partial-1", "PARTIAL", now()),
        ):
            db.add(
                Order(
                    tenant_id=row.tenant_id,
                    account_id=row.account_id,
                    agent_id=row.id,
                    idempotency_key=key,
                    request_hash=key,
                    symbol=SYMBOL,
                    quantity=Decimal("1"),
                    price=Decimal("100"),
                    mode="LIVE",
                    state=state,
                    submitted_at=sent,
                )
            )
    live_ids = {order(key).client_order_id for key in ("live-queued-1", "live-sent-1")}
    live_ids.add(order("live-partial-1").client_order_id)

    assert tick() == 0
    assert maintain() == 2
    refused = order("live-queued-1")
    assert (refused.state, refused.reasons, refused.submitted_at) == (
        "REJECTED",
        ["LIVE_DISABLED"],
        None,
    )
    clock.advance(settings().order_ttl_seconds + 1)
    assert maintain() == 0
    assert maintain() == 0
    assert order("live-desk-paper-1").state == "EXPIRED"
    assert exchange.book[working.client_order_id]["status"] == "CANCELED"
    assert [order(key).state for key in ("live-sent-1", "live-partial-1")] == [
        "SUBMITTED",
        "PARTIAL",
    ]
    sent_ids = {
        params.get("newClientOrderId") or params.get("origClientOrderId")
        for _, path, params in exchange.requests
        if path == "/order"
    }
    assert sent_ids == {working.client_order_id}
    assert account().live_cash == Decimal(0)
    assert account().paper_reconcile_status == "ok"

    requests = len(exchange.requests)
    # A working LIVE order can only be cancelled through a LIVE connection, and there is none:
    # the answer says so instead of the generic broker failure.
    stuck = client.post(f"/api/orders/{order('live-sent-1').id}/cancel")
    assert (stuck.status_code, stuck.json()["detail"]) == (409, "Broker credentials are missing")
    closed = client.post(f"/api/orders/{order('live-queued-1').id}/cancel")
    assert (closed.status_code, closed.json()["detail"]) == (409, "Order is not open")
    assert len(exchange.requests) == requests
    rows = {row["state"]: row for row in client.get("/api/orders?mode=LIVE").json()}
    assert sorted(rows) == ["PARTIAL", "REJECTED", "SUBMITTED"]
    assert rows["REJECTED"]["reasons"] == ["LIVE_DISABLED"]
