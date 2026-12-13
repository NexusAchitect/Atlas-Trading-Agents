import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from conftest import ANSWERS, agent_ready, signup
from sqlalchemy import select

from app.adapters.brokers import (
    AlpacaBroker,
    CcxtBroker,
    IbkrBroker,
    Mt5Broker,
    OrderRequest,
    SimulatorBroker,
)
from app.config import settings
from app.db import SessionLocal
from app.domain.approval import Policy, judge, monte_carlo, profit_factor
from app.domain.backtest import run
from app.domain.margin import initial_margin, liquidation_price
from app.domain.portfolio import allocation_ok
from app.domain.risk import RiskContext, evaluate
from app.domain.scenarios import matrix, perturb
from app.models import (
    Account,
    Execution,
    Experiment,
    Order,
    Position,
    SignalEmission,
    StrategySource,
    StrategyVersion,
    User,
    now,
)
from app.services.auditor import audit
from app.services.backup import drill
from app.services.drift import BAND_FLOOR, band
from app.services.generator import propose
from app.services.ingest import ingest
from app.services.lifecycle import live_blockers
from app.services.llm import SpendCap, charge
from app.services.market_data import assess, quote
from app.services.memory import relevant, violated_locks
from app.services.reconcile import compare, reconcile
from app.services.research import cycle
from app.services.review import slippage_bps
from app.services.roles import AUDITOR, GENERATOR
from app.services.sandbox import run_source
from app.services.signals import notional_cap
from app.services.trading import apply_fill, process_order
from app.worker import autonomous, tick


def _bars(prices):
    return [
        {"close": str(price), "open": str(price), "high": str(price), "low": str(price)}
        for price in prices
    ]


def _candle(symbol, opened):
    return {
        "symbol": symbol,
        "timeframe": "1h",
        "open_time": opened.isoformat(),
        "open": "100",
        "high": "110",
        "low": "90",
        "close": "105",
        "volume": "2",
    }


def test_candle_quality_blocks_bad_rows():
    opened = datetime(2026, 1, 1, tzinfo=UTC)
    reasons = assess(
        [
            {
                "open_time": opened,
                "timeframe": "1h",
                "open": "10",
                "high": "9",
                "low": "8",
                "close": "10",
                "complete": False,
            },
            {
                "open_time": opened,
                "timeframe": "1h",
                "open": "10",
                "high": "12",
                "low": "9",
                "close": "11",
                "complete": True,
            },
        ]
    )
    assert {"RANGE", "INCOMPLETE", "DUPLICATE"} <= set(reasons)


def test_real_quote_age_replaces_constant(client):
    signup(client)
    agent_ready(client)
    opened = datetime.now(UTC) - timedelta(days=3)
    stored = client.post("/api/market/candles", json={"candles": [_candle("BTC/USDT", opened)]})
    assert stored.status_code == 200, stored.text
    assert stored.json()["stored"] == 1
    again = client.post(
        "/api/market/candles",
        json={"candles": [_candle("BTC/USDT", opened), _candle("BTC/USDT", opened)]},
    )
    assert again.json()["stored"] == 0
    assert "DUPLICATE" in again.json()["issues"]
    with SessionLocal() as db:
        price, stamp, max_age = quote(db, "BTC/USDT")
        assert price == Decimal(105)
        assert max_age == 3630
        assert stamp < now() - timedelta(days=2)
        synth, _, synth_age = quote(db, "SYNTH-ETF")
        assert synth == Decimal(100)
        assert synth_age == 30


def test_stale_candle_blocks_order(client):
    signup(client)
    assert client.put("/api/profile", json=ANSWERS).status_code == 200
    created = client.post(
        "/api/agents",
        json={
            "name": "Btc",
            "strategy_id": "synthetic-trend-v1",
            "capital": "5000",
            "symbol": "BTC/USDT",
        },
    )
    assert created.status_code == 201, created.text
    agent = created.json()
    for state in ("READY", "MONITORING"):
        assert (
            client.post(f"/api/agents/{agent['id']}/state", json={"state": state}).status_code
            == 200
        )
    opened = datetime.now(UTC) - timedelta(days=3)
    assert (
        client.post(
            "/api/market/candles", json={"candles": [_candle("BTC/USDT", opened)]}
        ).status_code
        == 200
    )
    denied = client.post(
        "/api/orders",
        json={"agent_id": agent["id"], "quantity": "1", "idempotency_key": "stale-candle-1"},
    )
    assert denied.json()["accepted"] is False
    assert "STALE_MARKET_DATA" in denied.json()["reasons"]


def test_market_candles_come_from_the_public_production_api():
    from app.adapters.market import CcxtMarket

    urls = CcxtMarket("binance")._exchange().urls["api"]
    assert "api.binance.com" in urls["public"]
    assert "testnet" not in urls["public"]
    assert not CcxtMarket("binance")._exchange().apiKey


def test_ingest_pages_past_the_exchange_cap():
    hour = 3_600_000

    class Feed:
        def __init__(self):
            self.calls = []

        def fetch_ohlcv(self, symbol, timeframe, limit, since=None):
            self.calls.append((since, limit))
            stop = int(datetime.now(UTC).timestamp() * 1000) - hour
            start = since - since % hour + hour
            stamps = range(start, stop, hour)
            return [[t, 10, 11, 9, 10, 1] for t in list(stamps)[: min(limit, 1000)]]

    feed = Feed()
    with SessionLocal.begin() as db:
        report = ingest(db, feed, "ETH/USDT", "1h", 1500)
    assert [limit for _, limit in feed.calls[:2]] == [1000, 500]
    assert feed.calls[1][0] > feed.calls[0][0]
    assert report["stored"] >= 1497


def test_ingest_marks_open_candle_incomplete():
    class Feed:
        def fetch_ohlcv(self, symbol, timeframe, limit):
            stamp = int(datetime.now(UTC).timestamp() * 1000)
            return [[stamp, 10, 11, 9, 10.5, 3]]

    with SessionLocal.begin() as db:
        report = ingest(db, Feed(), "ETH/USDT", "1h", 10)
    assert report["stored"] == 0
    assert "INCOMPLETE" in report["issues"]


def test_sandbox_blocks_network_and_runs_strategy():
    with pytest.raises(RuntimeError):
        run_source(
            "import socket\ndef on_bar(bars, position):\n    socket.socket()\n    return []\n",
            [],
            {},
        )
    result = run_source(
        "def on_bar(bars, position):\n    return [{'side': 'BUY', 'quantity': '1'}]\n",
        [{"close": "1"}],
        {"quantity": "0"},
    )
    assert result == [{"side": "BUY", "quantity": "1"}]


def test_backtest_prefixes_and_policy():
    seen = []

    def spy(window, position):
        seen.append(len(window))
        if len(window) == 2 and Decimal(position["quantity"]) == 0:
            return [{"side": "BUY", "quantity": "1"}]
        if len(window) == 4 and Decimal(position["quantity"]) > 0:
            return [{"side": "SELL", "quantity": "1"}]
        return []

    report = run(_bars([10, 10, 12, 14, 16]), strategy=spy)
    assert seen == [1, 2, 3, 4, 5]
    assert report["had_exit"] is True
    loose = Policy(
        min_trades=1,
        min_profit_factor=Decimal("0.1"),
        max_drawdown=Decimal(1),
        require_doubled_cost=False,
    )
    assert judge(report["pnls"], report["drawdown"], Decimal(1), loose) == []
    assert profit_factor(report["pnls"]) > 0
    assert monte_carlo(report["pnls"]) == sum(report["pnls"], Decimal(0))
    assert perturb(3, 6)[1] == (3, 6)
    covered = matrix({"BTC": _bars([10, 11, 12, 13])}, loose, lambda window, position: [])
    assert covered["BTC"]["passed"] is False


def test_exit_lock_and_hypothesis_dedup(client):
    signup(client, "memory@example.com")
    assert "EXIT_REQUIRED" in violated_locks("def on_bar(bars, position):\n    return []\n", [])
    code = "def on_bar(bars, position):\n    return [{'side': 'SELL', 'quantity': '1'}]\n"
    with SessionLocal.begin() as db:
        tenant = db.scalar(select(User.tenant_id).where(User.email == "memory@example.com"))
        first = cycle(
            db,
            tenant,
            "same moving average idea",
            code,
            _bars([1, 2, 3]),
            policy=Policy(min_trades=99),
        )
        assert first.status == "rejected"
        second = cycle(db, tenant, "same moving average idea", code, _bars([1, 2, 3]))
        assert second.id == first.id


def test_spend_cap_and_roles(client):
    signup(client, "llm@example.com")
    cfg = settings()
    original = cfg.llm_daily_usd
    cfg.llm_daily_usd = Decimal("0.02")
    try:
        with SessionLocal.begin() as db:
            tenant = db.scalar(select(User.tenant_id).where(User.email == "llm@example.com"))
            calls = []
            code = "def on_bar(bars, position):\n    return [{'side': 'SELL', 'quantity': '1'}]\n"
            proposal = {
                "hypothesis": "Selling after every completed bar loses to costs",
                "code": code,
                "stop_pct": None,
                "target_pct": None,
                "max_hold_bars": None,
            }

            def transport(system, user):
                calls.append(system)
                if system == GENERATOR:
                    return json.dumps(proposal)
                return '{"verdict": "approve", "defects": []}'

            assert propose(db, tenant, {"symbol": "BTC/USDT"}, transport).code == code
            assert audit(db, tenant, code, transport).verdict == "approve"
            assert calls == [GENERATOR, AUDITOR]
            with pytest.raises(SpendCap):
                charge(db, tenant)
    finally:
        cfg.llm_daily_usd = original


def test_partial_fill_sell_fee_and_kill(client):
    signup(client, "ledger@example.com")
    agent = agent_ready(client)
    placed = client.post(
        "/api/orders",
        json={"agent_id": agent["id"], "quantity": "1", "idempotency_key": "partial-fill-01"},
    )
    assert placed.status_code == 200, placed.text
    with SessionLocal.begin() as db:
        order = db.scalar(select(Order).where(Order.idempotency_key == "partial-fill-01"))
        assert process_order(db, order.id, order.tenant_id, Decimal("0.4"))
        db.refresh(order)
        assert order.state == "PARTIAL"
        user = db.scalar(select(User).where(User.email == "ledger@example.com"))
        cash = db.scalar(select(Account.cash).where(Account.tenant_id == user.tenant_id))
        assert cash == Decimal("99960.00000000")
    assert tick() == 1
    sold = client.post(
        "/api/orders",
        json={
            "agent_id": agent["id"],
            "quantity": "1",
            "side": "SELL",
            "idempotency_key": "sell-fill-0001",
        },
    )
    assert sold.json()["state"] == "QUEUED"
    assert tick() == 1
    assert Decimal(client.get("/api/dashboard").json()["account"]["cash"]) == Decimal(100000)
    naked = client.post(
        "/api/orders",
        json={
            "agent_id": agent["id"],
            "quantity": "1",
            "side": "SELL",
            "idempotency_key": "sell-empty-001",
        },
    )
    assert naked.json()["state"] == "QUEUED"
    assert tick() == 1
    states = {row["state"] for row in client.get("/api/dashboard").json()["orders"]}
    assert "REJECTED" in states
    with SessionLocal.begin() as db:
        user = db.scalar(select(User).where(User.email == "ledger@example.com"))
        account = db.scalar(select(Account).where(Account.tenant_id == user.tenant_id))
        held = db.scalar(select(Position).where(Position.agent_id == agent["id"]))
        held.quantity = Decimal(2)
        held.cost = Decimal(200)
        closing = Order(
            tenant_id=user.tenant_id,
            account_id=account.id,
            agent_id=agent["id"],
            idempotency_key="fee-sell-0001",
            request_hash="fee",
            symbol="SYNTH-ETF",
            side="SELL",
            quantity=Decimal(2),
            price=Decimal(110),
        )
        db.add(closing)
        db.flush()
        from app.models import Agent

        agent_row = db.get(Agent, agent["id"])
        assert apply_fill(db, account, closing, agent_row, Decimal(2), Decimal(110), Decimal(1))
        assert held.realized == Decimal(19)
        held.quantity = Decimal(1)
        held.cost = Decimal(100)
    closed = client.post(
        "/api/risk/kill", json={"confirm": "SUSPEND_NEW_ORDERS", "close_positions": True}
    )
    assert closed.json()["positions_closed"] is True
    resumed = client.post("/api/risk/resume", json={"confirm": "RESUME_ORDERS"})
    assert resumed.json()["killed"] is False


def test_hash_checked_on_dispatch(client):
    signup(client, "hash@example.com")
    agent = agent_ready(client)
    placed = client.post(
        "/api/orders",
        json={"agent_id": agent["id"], "quantity": "1", "idempotency_key": "hash-check-001"},
    )
    assert placed.json()["state"] == "QUEUED"
    with SessionLocal.begin() as db:
        source = db.get(StrategySource, "synthetic-trend-v1")
        source.source += "\n# tampered\n"
    assert tick() == 1
    order = client.get("/api/dashboard").json()["orders"][0]
    assert order["state"] == "REJECTED"


def test_expanded_risk_rules():
    stamp = now()
    reasons = evaluate(
        RiskContext(
            quantity=Decimal(1),
            price=Decimal(100),
            cash=Decimal(10000),
            reserved=Decimal(0),
            exposure=Decimal(0),
            agent_exposure=Decimal(0),
            agent_capital=Decimal(5000),
            max_order=Decimal(1000),
            max_exposure=Decimal(5000),
            killed=False,
            monitoring=True,
            strategy_available=True,
            eligible=True,
            quote_time=stamp,
            now=stamp,
            day_pnl=Decimal(-50),
            max_daily_loss=Decimal(40),
            drawdown=Decimal("0.3"),
            max_drawdown=Decimal("0.2"),
            orders_in_window=5,
            max_orders_in_window=5,
            symbol_exposure=Decimal(90),
            max_symbol_exposure=Decimal(100),
        )
    )
    assert {"DAILY_LOSS", "DRAWDOWN", "ORDER_RATE", "CONCENTRATION"} <= set(reasons)
    band = evaluate(
        RiskContext(
            quantity=Decimal(1),
            price=Decimal(120),
            cash=Decimal(10000),
            reserved=Decimal(0),
            exposure=Decimal(0),
            agent_exposure=Decimal(0),
            agent_capital=Decimal(5000),
            max_order=Decimal(1000),
            max_exposure=Decimal(5000),
            killed=False,
            monitoring=True,
            strategy_available=True,
            eligible=True,
            quote_time=stamp,
            now=stamp,
            reference_price=Decimal(100),
            price_band=Decimal(1),
        )
    )
    assert "PRICE_BAND" in band


def test_paper_live_gates_and_adapters(client, monkeypatch):
    signup(client, "live@example.com")
    agent = agent_ready(client, capital="100")
    blocked = client.post(
        f"/api/agents/{agent['id']}/mode", json={"mode": "PAPER", "confirm": "ENABLE_PAPER"}
    )
    assert blocked.status_code == 409
    saved = client.post(
        "/api/brokers/credentials",
        json={
            "venue": "binance",
            "mode": "PAPER",
            "api_key": "paper-key",
            "api_secret": "paper-secret",
        },
    )
    assert saved.json()["withdraw_enabled"] is False
    paper = client.post(
        f"/api/agents/{agent['id']}/mode", json={"mode": "PAPER", "confirm": "ENABLE_PAPER"}
    )
    assert paper.json()["mode"] == "PAPER"
    monkeypatch.setattr(settings(), "live_trading_enabled", True)
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "live@example.com"))
        assert "HUMAN_APPROVAL" in live_blockers(db, user.tenant_id, "synthetic-trend-v1")
    assert (
        client.post(
            "/api/approvals", json={"strategy_id": "synthetic-trend-v1", "confirm": "APPROVE_LIVE"}
        ).status_code
        == 409
    )
    with SessionLocal.begin() as db:
        version = db.get(StrategyVersion, "synthetic-trend-v1")
        version.status = "candidate"
        user = db.scalar(select(User).where(User.email == "live@example.com"))
        account = db.scalar(select(Account).where(Account.tenant_id == user.tenant_id))
        for index in range(30):
            db.add(
                Order(
                    tenant_id=user.tenant_id,
                    account_id=account.id,
                    agent_id=agent["id"],
                    idempotency_key=f"paper-history-{index:02d}",
                    request_hash="paper",
                    symbol="SYNTH-ETF",
                    side="BUY",
                    quantity=Decimal(1),
                    price=Decimal(100),
                    state="FILLED",
                    mode="PAPER",
                )
            )
        db.flush()
        order = db.scalar(select(Order).where(Order.idempotency_key == "paper-history-00"))
        db.add(
            Execution(
                tenant_id=user.tenant_id,
                order_id=order.id,
                quantity=Decimal(1),
                price=Decimal(100),
                created_at=now() - timedelta(days=31),
            )
        )
    # Real money needs the strategy's own backtest: without it the drift that takes the money
    # back cannot be measured, so the approval is refused until that experiment exists.
    unmeasured = client.post(
        "/api/approvals", json={"strategy_id": "synthetic-trend-v1", "confirm": "APPROVE_LIVE"}
    )
    assert (unmeasured.status_code, unmeasured.json()["detail"]) == (409, "NO_BASELINE")
    with SessionLocal.begin() as db:
        user = db.scalar(select(User).where(User.email == "live@example.com"))
        db.add(
            Experiment(
                tenant_id=user.tenant_id,
                hypothesis="baseline of the fixture",
                hypothesis_fp="fp-live-fixture",
                code="",
                code_hash="",
                params={},
                result={"equity": "1100", "drawdown": "0.01", "returns": ["0.01", "0.02"]},
                status="robust",
                strategy_id="synthetic-trend-v1",
            )
        )
    approved = client.post(
        "/api/approvals", json={"strategy_id": "synthetic-trend-v1", "confirm": "APPROVE_LIVE"}
    )
    assert approved.status_code == 200, approved.text
    evidence = approved.json()
    assert evidence["strategy_id"] == "synthetic-trend-v1"
    assert evidence["status"] == "live_min"
    assert evidence["experiment"] == {
        "status": "robust",
        "equity": "1100",
        "drawdown": "0.01",
        "reasons": [],
    }
    assert evidence["paper"]["filled_trades"] == 30
    assert evidence["paper"]["window_met"] is True
    promoted = client.post(
        f"/api/agents/{agent['id']}/mode", json={"mode": "LIVE", "confirm": "ENABLE_LIVE"}
    )
    assert promoted.status_code == 200, promoted.text
    sample = OrderRequest("idem-1", "BTC/USDT", "BUY", Decimal("0.01"), Decimal(100), "PAPER")
    assert CcxtBroker().preview(sample)["params"]["clientOrderId"] == "idem-1"
    assert AlpacaBroker().preview(sample)["client_order_id"] == "idem-1"
    assert IbkrBroker().preview(sample)["orders"][0]["cOID"] == "idem-1"
    assert Mt5Broker().preview(sample)["action"] == "TRADE_ACTION_DEAL"
    broker = SimulatorBroker(Decimal(100))
    with SessionLocal.begin() as db:
        user = db.scalar(select(User).where(User.email == "live@example.com"))
        assert "BALANCE" in reconcile(db, user.tenant_id, broker)
    assert compare(Decimal(1), Decimal(1), {"a"}, {"a"}) == []
    assert initial_margin(Decimal(1000), "future", Decimal("0.1")) == Decimal(100)
    assert liquidation_price(Decimal(100), "future", "BUY", Decimal("0.1")) == Decimal(90)
    assert allocation_ok({"AAA": Decimal("0.6"), "BBB": Decimal("0.5")}, {}, Decimal("0.8")) == [
        "WEIGHTS"
    ]
    assert notional_cap(0) == Decimal(100)
    assert slippage_bps(Decimal(100), Decimal(101)) == Decimal(100)
    assert band(Decimal("0.01")) == (Decimal("0.005"), Decimal("0.015"))
    assert band(Decimal(0)) == (-BAND_FLOOR, BAND_FLOOR)
    plan = drill()
    assert plan["backup"][0] == "pg_dump"
    assert "experiments" in plan["tables"]
    assert autonomous() == 0


def _monitor(client, name: str, symbol: str, capital: str = "5000") -> dict:
    created = client.post(
        "/api/agents",
        json={
            "name": name,
            "strategy_id": "synthetic-trend-v1",
            "capital": capital,
            "symbol": symbol,
        },
    )
    assert created.status_code == 201, created.text
    agent = created.json()
    for state in ("READY", "MONITORING"):
        assert (
            client.post(f"/api/agents/{agent['id']}/state", json={"state": state}).status_code
            == 200
        )
    return agent


def test_close_time_lets_fresh_candle_trade_and_rejects_two_periods(client):
    signup(client, "fresh-quote@example.com")
    assert client.put("/api/profile", json=ANSWERS).status_code == 200
    fresh = _monitor(client, "Fresh", "ETH/USDT")
    stale = _monitor(client, "Stale", "SOL/USDT")
    stamp = datetime.now(UTC)
    frame = timedelta(hours=1)
    just_closed = _candle("ETH/USDT", stamp - frame - timedelta(seconds=45))
    two_periods = _candle("SOL/USDT", stamp - (frame * 3))
    assert (
        client.post("/api/market/candles", json={"candles": [just_closed, two_periods]}).status_code
        == 200
    )
    allowed = client.post(
        "/api/orders",
        json={"agent_id": fresh["id"], "quantity": "1", "idempotency_key": "fresh-close-01"},
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["state"] == "QUEUED"
    assert "STALE_MARKET_DATA" not in allowed.json()
    denied = client.post(
        "/api/orders",
        json={"agent_id": stale["id"], "quantity": "1", "idempotency_key": "two-period-01"},
    )
    assert denied.json()["accepted"] is False
    assert "STALE_MARKET_DATA" in denied.json()["reasons"]
    with SessionLocal() as db:
        _price, quoted_at, max_age = quote(db, "ETH/USDT")
        age = (now() - quoted_at).total_seconds()
        assert max_age == 3630
        assert age < max_age


def test_signal_preview_does_not_remember(client):
    signup(client, "preview@example.com")
    assert client.put("/api/profile", json=ANSWERS).status_code == 200
    agent = _monitor(client, "Preview", "BTC/USDT")
    stamp = datetime.now(UTC) - timedelta(hours=8)
    prices = ["1", "1", "1", "1", "1", "1", "2", "3"]
    candles = []
    for index, price in enumerate(prices):
        row = _candle("BTC/USDT", stamp + timedelta(hours=index))
        row["open"] = row["high"] = row["low"] = row["close"] = price
        candles.append(row)
    assert client.post("/api/market/candles", json={"candles": candles}).status_code == 200
    first = client.get("/api/signals/preview", params={"agent_id": agent["id"]})
    second = client.get("/api/signals/preview", params={"agent_id": agent["id"]})
    assert first.status_code == 200, first.text
    assert first.json()["intents"]
    assert second.json()["intents"] == first.json()["intents"]
    with SessionLocal() as db:
        stored = list(db.scalars(select(SignalEmission)))
    assert stored == []


def test_kill_closes_at_symbol_quote(client):
    signup(client, "kill-quote@example.com")
    assert client.put("/api/profile", json=ANSWERS).status_code == 200
    agent = _monitor(client, "Quoted", "BTC/USDT")
    stamp = datetime.now(UTC)
    first = _candle("BTC/USDT", stamp - timedelta(hours=1, seconds=20))
    assert client.post("/api/market/candles", json={"candles": [first]}).status_code == 200
    placed = client.post(
        "/api/orders",
        json={"agent_id": agent["id"], "quantity": "1", "idempotency_key": "kill-quote-buy"},
    )
    assert placed.json()["state"] == "QUEUED"
    assert tick() == 1
    later = _candle("BTC/USDT", stamp - timedelta(minutes=50))
    later["open"] = later["high"] = later["low"] = later["close"] = "130"
    assert client.post("/api/market/candles", json={"candles": [later]}).status_code == 200
    closed = client.post(
        "/api/risk/kill", json={"confirm": "SUSPEND_NEW_ORDERS", "close_positions": True}
    )
    assert closed.json()["positions_closed"] is True
    sell = next(
        row for row in client.get("/api/dashboard").json()["orders"] if row["side"] == "SELL"
    )
    assert Decimal(sell["price"]) == Decimal(130)


def test_backtest_returns_are_the_drift_baseline(client):
    signup(client, "drift@example.com")
    stamp = datetime.now(UTC) - timedelta(hours=20)
    candles = [_candle("BTC/USDT", stamp + timedelta(hours=index)) for index in range(12)]
    assert client.post("/api/market/candles", json={"candles": candles}).status_code == 200
    ran = client.post("/api/research/run", json={"context": {"symbol": "BTC/USDT"}})
    assert ran.status_code == 200, ran.text
    listed = client.get("/api/research/experiments").json()
    result = listed[0]["result"]
    assert isinstance(result["pnls"], list)
    assert all(isinstance(item, str) for item in result["pnls"])
    assert isinstance(result["returns"], list)
    assert all(isinstance(item, str) for item in result["returns"])
    assert Decimal(result["equity"]) > 1000
    assert Decimal(result["drawdown"]) >= 0
    with SessionLocal.begin() as db:
        experiment = db.get(Experiment, listed[0]["id"])
        experiment.status = "robust"
    unlinked = client.post("/api/reviews/drift", params={"strategy_id": "synthetic-trend-v1"})
    assert unlinked.status_code == 200, unlinked.text
    assert unlinked.json()["baseline"] is None
    assert unlinked.json()["low"] is None
    assert unlinked.json()["high"] is None
    assert unlinked.json()["status"] == "SIMULATION_ONLY"
    with SessionLocal.begin() as db:
        experiment = db.get(Experiment, listed[0]["id"])
        experiment.strategy_id = "synthetic-trend-v1"
        experiment.result = {**experiment.result, "returns": ["0.03", "0.01"]}
    reviewed = client.post("/api/reviews/drift", params={"strategy_id": "synthetic-trend-v1"})
    assert reviewed.status_code == 200, reviewed.text
    body = reviewed.json()
    low, high = band(Decimal("0.02"))
    assert Decimal(body["baseline"]) == Decimal("0.02")
    assert Decimal(body["low"]) == low
    assert Decimal(body["high"]) == high
    assert body["closed_trades"] == 0
    assert body["realized"] is None
    assert body["drifted"] is False
    assert body["status"] == "SIMULATION_ONLY"


def test_lesson_list_includes_inactive(client):
    signup(client, "lessons@example.com")
    stamp = datetime.now(UTC) - timedelta(hours=20)
    candles = [_candle("BTC/USDT", stamp + timedelta(hours=index)) for index in range(12)]
    assert client.post("/api/market/candles", json={"candles": candles}).status_code == 200
    assert (
        client.post("/api/research/run", json={"context": {"symbol": "BTC/USDT"}}).status_code
        == 200
    )
    listed = client.get("/api/memory/lessons").json()
    assert listed
    lesson = listed[0]
    updated = client.put(f"/api/memory/lessons/{lesson['id']}", json={"active": False})
    assert updated.json()["active"] is False
    again = client.get("/api/memory/lessons").json()
    match = next(row for row in again if row["id"] == lesson["id"])
    assert match["active"] is False
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "lessons@example.com"))
        active = relevant(db, user.tenant_id, {}, "")
    assert lesson["id"] not in {row.id for row in active}
