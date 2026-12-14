import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from conftest import ANSWERS, agent_ready, signup
from paper_kit import connect, mark, paper_agent, place, publish, round_trip, set_ticker
from sqlalchemy import select

from app.adapters.brokers import (
    AlpacaBroker,
    BrokerUnavailable,
    CcxtBroker,
    IbkrBroker,
    Mt5Broker,
    OrderRequest,
)
from app.config import settings
from app.db import SessionLocal
from app.domain.approval import Policy
from app.domain.backtest import run, stable_under_shuffle, walk_forward
from app.domain.portfolio import allocation_ok, as_returns, pearson
from app.domain.risk import RiskContext, evaluate
from app.domain.strategy import on_bar
from app.models import (
    Account,
    Agent,
    AuditEvent,
    Execution,
    Instrument,
    Lesson,
    LlmSpend,
    Order,
    Position,
    StrategySource,
    StrategyVersion,
    User,
    now,
)
from app.services.backup import drill, run_drill
from app.services.drift import MIN_CLOSED_TRADES
from app.services.lifecycle import live_blockers, promote_candidate, step_advances
from app.services.llm import SpendCap, complete
from app.services.research import cycle
from app.services.roles import AUDITOR
from app.services.sandbox import run_series, run_source
from app.worker import autonomous, maintain, tick
from app.workers.ingest import sync_symbol


def _bars(prices):
    return [
        {"close": str(price), "open": str(price), "high": str(price), "low": str(price)}
        for price in prices
    ]


def _candle(symbol, opened, close="100"):
    return {
        "symbol": symbol,
        "timeframe": "1h",
        "open_time": opened.isoformat(),
        "open": close,
        "high": close,
        "low": close,
        "close": close,
        "volume": "1",
    }


def _monitor(client, name, symbol):
    created = client.post(
        "/api/agents",
        json={
            "name": name,
            "strategy_id": "synthetic-trend-v1",
            "capital": "5000",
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


def _passing_report():
    return {
        "reasons": [],
        "passed": True,
        "test": {"equity": Decimal("1100"), "pnls": [Decimal("10")], "drawdown": Decimal("0.01")},
        "policy": "test",
        "windows": 2,
        "regime": "up",
        "monte_carlo": "1",
        "perturbation": [[2, 6]],
    }


CODE = "def on_bar(bars, position):\n    return [{'side': 'SELL', 'quantity': '1'}]\n"


def test_default_flags_gate_worker_jobs(monkeypatch):
    cfg = settings()
    assert cfg.market_ingest is False
    assert cfg.autonomous_signals is False
    assert cfg.research_worker is False
    assert cfg.live_trading_enabled is False
    called = {"ingest": 0, "research": 0}

    def ingest(db, adapter):
        called["ingest"] += 1
        return 0

    def research(db):
        called["research"] += 1
        return 0

    monkeypatch.setattr("app.workers.ingest.sync_known", ingest)
    monkeypatch.setattr("app.workers.research.run_queued", research)
    assert maintain() == 0
    assert called == {"ingest": 0, "research": 0}
    monkeypatch.setattr(cfg, "market_ingest", True)
    monkeypatch.setattr(cfg, "research_worker", True)
    maintain()
    assert called == {"ingest": 1, "research": 1}


def test_ingest_keeps_one_market_client_between_passes(monkeypatch):
    seen = []
    monkeypatch.setattr("app.workers.ingest.sync_known", lambda db, adapter: seen.append(adapter))
    monkeypatch.setattr(settings(), "market_ingest", True)
    maintain()
    maintain()
    assert len(seen) == 2
    assert seen[0] is seen[1]
    assert seen[0]._exchange() is seen[1]._exchange()


def test_ingest_paginates_without_network():
    class Feed:
        def __init__(self):
            self.calls = []

        def fetch_ohlcv(self, symbol, timeframe, limit, since=None):
            self.calls.append(since)
            base = 1_700_000_000_000
            if since is None:
                return [[base + i * 3_600_000, 10, 11, 9, 10, 1] for i in range(limit)]
            return [[since + 3_600_000, 10, 13, 9, 12, 1]]

    feed = Feed()
    with SessionLocal.begin() as db:
        report = sync_symbol(db, feed, "ETH/USDT", limit=2)
    assert report["stored"] == 3
    assert feed.calls[0] is None
    assert feed.calls[1] is not None
    assert len(feed.calls) == 2


def test_sandbox_applies_rlimit_and_one_process_series():
    source = (
        "import resource\n"
        "def on_bar(bars, position):\n"
        "    return [{'cpu': resource.getrlimit(resource.RLIMIT_CPU)[0]}]\n"
    )
    found = run_source(source, [{"close": "1"}], {"quantity": "0"})
    assert found[0]["cpu"] == 3
    series = run_series(source, [{"close": "1"}, {"close": "2"}])
    assert len(series) == 2
    assert series[0][0]["cpu"] == 3


def test_non_synth_fill_charges_fee_and_slippage(client):
    signup(client, "fees@example.com")
    assert client.put("/api/profile", json=ANSWERS).status_code == 200
    agent = _monitor(client, "Fee", "BTC/USDT")
    opened = datetime.now(UTC) - timedelta(hours=1, seconds=20)
    assert (
        client.post(
            "/api/market/candles", json={"candles": [_candle("BTC/USDT", opened, "100")]}
        ).status_code
        == 200
    )
    placed = client.post(
        "/api/orders",
        json={"agent_id": agent["id"], "quantity": "1", "idempotency_key": "fee-order-1"},
    )
    assert placed.status_code == 200, placed.text
    assert tick() == 1
    with SessionLocal() as db:
        order = db.scalar(select(Order).where(Order.idempotency_key == "fee-order-1"))
        assert order.fee > 0
        assert order.slippage_bps == 5
        account = db.scalar(select(Account))
        assert account.cash != Decimal("99900")
        assert account.cash < Decimal("100000")


def test_synth_quantity_one_still_leaves_99900(client):
    signup(client, "cash@example.com")
    agent = agent_ready(client)
    placed = client.post(
        "/api/orders",
        json={"agent_id": agent["id"], "quantity": "1", "idempotency_key": "synth-qty-one"},
    )
    assert placed.status_code == 200, placed.text
    assert tick() == 1
    cash = Decimal(client.get("/api/dashboard").json()["account"]["cash"])
    assert cash == Decimal("99900")
    assert client.get("/api/dashboard").json()["orders"][0]["state"] == "FILLED"


def test_exits_lookahead_and_verdict_fields():
    def hold(window, position):
        if Decimal(position["quantity"]) == 0 and len(window) == 1:
            return [{"side": "BUY", "quantity": "1"}]
        return []

    stopped = run(
        _bars([10, 10, 9]), strategy=hold, stop_pct=Decimal("0.05"), fee_bps=0, slippage_bps=0
    )
    assert stopped["had_exit"] is True
    assert stopped["open_quantity"] == 0
    held = run(
        _bars([10, 10, 10, 10]),
        strategy=hold,
        max_hold_bars=2,
        fee_bps=0,
        slippage_bps=0,
    )
    assert held["had_exit"] is True

    def opener(window, position):
        del window
        if Decimal(position["quantity"]) == 0:
            return [{"side": "SELL", "quantity": "1"}]
        return []

    spot = run(_bars([10, 11, 12]), strategy=opener, fee_bps=0, slippage_bps=0)
    future = run(
        _bars([10, 11, 12]),
        strategy=opener,
        fee_bps=0,
        slippage_bps=0,
        kind="future",
        margin_rate=Decimal("0.1"),
    )
    assert spot["open_quantity"] == 0
    assert future["open_quantity"] < 0
    prices = [str(item) for item in range(1, 13)]
    assert stable_under_shuffle(on_bar, _bars(prices), 6)
    verdict = walk_forward(
        _bars(prices),
        Policy(
            min_trades=1,
            min_profit_factor=Decimal("0.1"),
            max_drawdown=Decimal("1"),
            require_doubled_cost=False,
        ),
    )
    assert verdict["windows"] == 2
    assert verdict["regime"] in {"up", "down", "range"}
    assert verdict["monte_carlo"]
    assert verdict["perturbation"]


def test_future_margin_and_spot_short_blocked(client):
    fresh = evaluate(
        RiskContext(
            quantity=Decimal("1"),
            price=Decimal("100"),
            cash=Decimal("20"),
            reserved=Decimal(0),
            exposure=Decimal(0),
            agent_exposure=Decimal(0),
            agent_capital=Decimal("1000"),
            max_order=Decimal("5000"),
            max_exposure=Decimal("20000"),
            killed=False,
            monitoring=True,
            strategy_available=True,
            eligible=True,
            quote_time=now(),
            now=now(),
            kind="future",
            margin_rate=Decimal("0.1"),
        )
    )
    assert "INSUFFICIENT_CASH" not in fresh
    spot = evaluate(
        RiskContext(
            quantity=Decimal("1"),
            price=Decimal("100"),
            cash=Decimal("20"),
            reserved=Decimal(0),
            exposure=Decimal(0),
            agent_exposure=Decimal(0),
            agent_capital=Decimal("1000"),
            max_order=Decimal("5000"),
            max_exposure=Decimal("20000"),
            killed=False,
            monitoring=True,
            strategy_available=True,
            eligible=True,
            quote_time=now(),
            now=now(),
        )
    )
    assert "INSUFFICIENT_CASH" in spot
    liquidated = evaluate(
        RiskContext(
            quantity=Decimal("1"),
            price=Decimal("80"),
            cash=Decimal("1000"),
            reserved=Decimal(0),
            exposure=Decimal(0),
            agent_exposure=Decimal(0),
            agent_capital=Decimal("1000"),
            max_order=Decimal("5000"),
            max_exposure=Decimal("20000"),
            killed=False,
            monitoring=True,
            strategy_available=True,
            eligible=True,
            quote_time=now(),
            now=now(),
            kind="future",
            margin_rate=Decimal("0.1"),
            liquidation=Decimal("90"),
            mark=Decimal("80"),
            position_side="BUY",
        )
    )
    assert "LIQUIDATION" in liquidated
    signup(client, "short@example.com")
    agent = agent_ready(client)
    with SessionLocal.begin() as db:
        account = db.scalar(select(Account))
        row = db.get(Agent, agent["id"])
        db.add(
            Instrument(
                venue="binance",
                symbol="BTC-PERP",
                kind="future",
                tick=Decimal("0.1"),
                lot=Decimal("0.001"),
                min_notional=Decimal("1"),
                margin_rate=Decimal("0.1"),
            )
        )
        db.flush()
        future_order = Order(
            tenant_id=account.tenant_id,
            account_id=account.id,
            agent_id=row.id,
            idempotency_key="future-short-1",
            request_hash="future-short",
            symbol="BTC-PERP",
            side="SELL",
            quantity=Decimal("1"),
            price=Decimal("100"),
            mode="SIMULATION",
        )
        spot_order = Order(
            tenant_id=account.tenant_id,
            account_id=account.id,
            agent_id=row.id,
            idempotency_key="spot-short-1",
            request_hash="spot-short",
            symbol="SYNTH-ETF",
            side="SELL",
            quantity=Decimal("1"),
            price=Decimal("100"),
            mode="SIMULATION",
        )
        db.add_all([future_order, spot_order])
        db.flush()
        from app.services.ledger import apply_fill

        assert (
            apply_fill(db, account, spot_order, row, Decimal("1"), Decimal("100"), Decimal(0))
            is False
        )
        assert apply_fill(db, account, future_order, row, Decimal("1"), Decimal("100"), Decimal(0))
        position = db.scalar(select(Position).where(Position.symbol == "BTC-PERP"))
        assert position.quantity < 0


def test_correlation_uses_returns_not_raw_prices():
    left = [Decimal(item) for item in ("10", "20", "30", "40", "50")]
    right = [Decimal(item) for item in ("10", "11", "12", "40", "41")]
    assert pearson(left, right) > Decimal("0.8")
    assert pearson(as_returns(left), as_returns(right)) <= Decimal("0.8")
    reasons = allocation_ok(
        {"AAA": Decimal("0.4"), "BBB": Decimal("0.4")},
        {"AAA": left, "BBB": right},
        Decimal("0.8"),
    )
    assert reasons == []


def test_cycle_auditor_spend_publish_and_attempts(client, monkeypatch):
    signup(client, "lab@example.com")
    monkeypatch.setattr(
        "app.services.research.walk_forward", lambda *args, **kwargs: _passing_report()
    )
    monkeypatch.setattr("app.services.research._screen", lambda *args: None)

    def transport(system, user):
        assert system == AUDITOR, "cycle must only call the auditor"
        return ('{"verdict": "reject", "defects": ["future leakage"]}', {"usd": "0.8"})

    with SessionLocal.begin() as db:
        tenant = db.scalar(select(User)).tenant_id
        rejected = cycle(db, tenant, "audited hypothesis", CODE, _bars([1, 2]), transport=transport)
        assert rejected.status == "rejected"
        assert rejected.result["reasons"] == ["AUDIT"]
        assert rejected.result["auditor"] == {"verdict": "reject", "defects": ["future leakage"]}
        assert "equity" not in rejected.result
        spend = db.scalar(select(LlmSpend))
        assert spend.usd == Decimal("0.8")
        assert spend.calls == 1
    monkeypatch.setattr(settings(), "llm_daily_usd", Decimal("0.80"))
    with SessionLocal.begin() as db:
        tenant = db.scalar(select(User)).tenant_id
        try:
            complete(db, tenant, "Audit", "again", lambda system, user: "ok")
            raised = False
        except SpendCap:
            raised = True
        assert raised
    with SessionLocal.begin() as db:
        tenant = db.scalar(select(User)).tenant_id
        first = cycle(db, tenant, "published hypothesis", CODE, _bars([1, 2]))
        assert first.status == "robust"
        assert first.result["equity"] == "1100"
        assert first.result["pnls"] == ["10"]
        published = db.get(StrategyVersion, first.result["strategy_id"])
        assert published.simulation_only is True
        assert published.status == "robust"
        assert db.get(StrategySource, published.id).source == CODE
        last = first
        for index in range(3):
            last = cycle(
                db,
                tenant,
                "published hypothesis",
                CODE,
                _bars([1, 2]),
                change_note=f"attempt {index}",
            )
        assert last.result["attempts"] == 4
        assert "ATTEMPT_PENALTY" in last.result["reasons"]
        assert last.status == "rejected"
        assert db.get(StrategyVersion, published.id).simulation_only is True


def test_lesson_lock_and_approval_reason(client, monkeypatch):
    signup(client, "memory@example.com")
    monkeypatch.setattr(
        "app.services.research.walk_forward", lambda *args, **kwargs: _passing_report()
    )
    monkeypatch.setattr("app.services.research._screen", lambda *args: None)
    created = client.post(
        "/api/memory/lessons",
        json={
            "kind": "lock",
            "summary": "Não usar lookahead",
            "cause": "vazamento",
            "rule": "bars[:]",
            "context": {"symbol": "BTC/USDT"},
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["kind"] == "lock"
    edited = client.put(
        f"/api/memory/lessons/{created.json()['id']}",
        json={"summary": "Não usar barras futuras"},
    )
    assert edited.status_code == 200
    with SessionLocal() as db:
        lesson = db.get(Lesson, created.json()["id"])
        assert lesson.kind == "lock"
        assert lesson.summary == "Não usar barras futuras"
        tenant = db.scalar(select(User)).tenant_id
        published = cycle(db, tenant, "reason hypothesis", CODE, _bars([1]))
        strategy_id = published.result["strategy_id"]
        db.commit()
    # The evidence shown is the experiment of the strategy being decided, never another one:
    # the built-in fixture has no experiment of its own.
    unrelated = client.post(
        "/api/approvals",
        json={"strategy_id": "synthetic-trend-v1", "confirm": "REJECT_LIVE"},
    )
    assert unrelated.status_code == 200, unrelated.text
    assert unrelated.json()["status"] == "SIMULATION_ONLY"
    assert unrelated.json()["experiment"] is None
    decision = client.post(
        "/api/approvals",
        json={"strategy_id": strategy_id, "confirm": "REJECT_LIVE"},
    )
    assert decision.status_code == 200, decision.text
    body = decision.json()
    assert body["strategy_id"] == strategy_id
    assert body["status"] == "robust"
    assert body["experiment"]["status"] == "robust"
    assert Decimal(body["experiment"]["equity"]) == Decimal("1100")
    assert Decimal(body["experiment"]["drawdown"]) == Decimal("0.01")
    assert body["experiment"]["reasons"] == []
    assert body["paper"]["filled_trades"] == 0
    assert body["paper"]["window_met"] is False
    with SessionLocal() as db:
        events = {
            event.payload["strategy_id"]: event.payload
            for event in db.scalars(
                select(AuditEvent).where(AuditEvent.kind == "strategy.approval")
            )
        }
        assert events[strategy_id]["experiment"]["equity"] == "1100"
        assert events["synthetic-trend-v1"]["experiment"] is None


def test_price_band_concentration_and_day_roll(client):
    signup(client, "riskband@example.com")
    assert client.put("/api/profile", json=ANSWERS).status_code == 200
    agent = _monitor(client, "Band", "BTC/USDT")
    stamp = datetime.now(UTC)
    older = _candle("BTC/USDT", stamp - timedelta(hours=2, seconds=10), "100")
    newer = _candle("BTC/USDT", stamp - timedelta(hours=1, seconds=10), "130")
    assert client.post("/api/market/candles", json={"candles": [older, newer]}).status_code == 200
    policy = client.put(
        "/api/risk/policy",
        json={"max_order": "5000", "max_exposure": "20000", "price_band": "1"},
    )
    assert policy.status_code == 200, policy.text
    denied = client.post(
        "/api/orders",
        json={"agent_id": agent["id"], "quantity": "1", "idempotency_key": "band-order-1"},
    )
    assert denied.json()["accepted"] is False
    assert "PRICE_BAND" in denied.json()["reasons"]
    tight = client.put(
        "/api/risk/policy",
        json={"max_order": "5000", "max_exposure": "20000", "max_symbol_exposure": "10"},
    )
    assert tight.status_code == 200
    concentrated = client.post(
        "/api/orders",
        json={"agent_id": agent["id"], "quantity": "1", "idempotency_key": "conc-order-1"},
    )
    assert "CONCENTRATION" in concentrated.json()["reasons"]
    with SessionLocal.begin() as db:
        account = db.scalar(select(Account))
        account.pnl_day = "2000-01-01"
        account.day_pnl = Decimal("-50")
        account.max_daily_loss = Decimal("1")
        account.price_band = None
        account.max_symbol_exposure = None
    synth = agent_ready(client, name="Synth roll")
    accepted = client.post(
        "/api/orders",
        json={"agent_id": synth["id"], "quantity": "1", "idempotency_key": "day-roll-order"},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["state"] == "QUEUED"
    with SessionLocal() as db:
        account = db.scalar(select(Account))
        assert account.day_pnl == 0
        assert account.pnl_day == now().date().isoformat()


def test_paper_dispatch_reconcile_and_drift(client, monkeypatch):
    signup(client, "paper@example.com")
    exchange = connect(monkeypatch)
    publish("paper-demo", ["0.01", "0.01"])
    publish("robust-demo", ["0.01", "0.01"])
    agent = paper_agent(client, strategy_id="paper-demo")
    mark(client, "100")
    placed = client.post(
        "/api/orders",
        json={"agent_id": agent["id"], "quantity": "1", "idempotency_key": "paper-order-1"},
    )
    assert placed.status_code == 200, placed.text
    assert placed.json()["mode"] == "PAPER"
    assert tick() == 0
    assert Decimal(client.get("/api/dashboard").json()["account"]["cash"]) == Decimal("100000")

    seen = {"reconcile": 0}
    from app.services.reconcile import reconcile as real_reconcile

    def wrapped(db, tenant, broker):
        seen["reconcile"] += 1
        return real_reconcile(db, tenant, broker)

    monkeypatch.setattr("app.workers.execution.reconcile", wrapped)
    assert maintain() == 1
    assert seen["reconcile"] == 1
    with SessionLocal() as db:
        order = db.scalar(select(Order).where(Order.idempotency_key == "paper-order-1"))
        assert order.state == "SUBMITTED"
        assert order.client_order_id != "paper-order-1"
        assert list(exchange.book) == [order.client_order_id]
    exchange.fill(order.client_order_id, "1")
    assert maintain() == 0
    assert seen["reconcile"] == 2
    with SessionLocal() as db:
        order = db.scalar(select(Order).where(Order.idempotency_key == "paper-order-1"))
        account = db.scalar(select(Account))
        assert order.state == "FILLED"
        assert account.cash == Decimal("100000")
        # Testnet charged zero, so the book adds the 0.1% taker on the 100 fill.
        assert account.paper_cash == Decimal("9899.9")
        assert order.fee == Decimal("0.1")
        assert account.paper_reconcile_status == "ok"
        assert db.get(StrategyVersion, "paper-demo").status == "robust"
        assert db.get(StrategyVersion, "robust-demo").status == "robust"
        assert list(db.scalars(select(Lesson))) == []
        assert db.get(Agent, agent["id"]).state == "MONITORING"

    mark(client, "98")
    set_ticker(exchange, "98")
    closing = place(client, agent, "paper-order-1-close", side="SELL")
    assert maintain() == 1
    exchange.fill(closing.client_order_id, "1")
    assert maintain() == 0
    for index in range(MIN_CLOSED_TRADES - 2):
        round_trip(client, exchange, agent, f"paper-trip-{index}", "100", "98")
    with SessionLocal() as db:
        assert db.get(StrategyVersion, "paper-demo").status == "robust"
    round_trip(client, exchange, agent, "paper-trip-last", "100", "98")
    with SessionLocal() as db:
        account = db.scalar(select(Account))
        lessons = list(db.scalars(select(Lesson)))
        assert db.get(StrategyVersion, "paper-demo").status == "demoted"
        assert db.get(StrategyVersion, "robust-demo").status == "robust"
        assert db.get(Agent, agent["id"]).state == "SUSPENDED"
        assert account.cash == Decimal("100000")
        # Ten round trips of 100 to 98, each paying taker on both legs (2.198).
        assert account.paper_cash == Decimal("9978.02")
        assert account.paper_reconcile_status == "ok"
        assert [item.origin for item in lessons if item.cause.startswith("drift")] == ["live"]
    alert = json.loads((settings().mail_dir.parent / "alerts" / "latest.json").read_text())
    assert "demoted" in alert["message"]


def test_quote_drives_signal_and_stop(client, monkeypatch):
    signup(client, "signal@example.com")
    assert client.put("/api/profile", json=ANSWERS).status_code == 200
    agent = _monitor(client, "Signal", "BTC/USDT")
    opened = datetime.now(UTC) - timedelta(minutes=20)
    first = _candle("BTC/USDT", opened, "105")
    first["timeframe"] = "15m"
    assert client.post("/api/market/candles", json={"candles": [first]}).status_code == 200
    bought = client.post(
        "/api/orders",
        json={"agent_id": agent["id"], "quantity": "1", "idempotency_key": "signal-buy-1"},
    )
    assert bought.status_code == 200, bought.text
    assert tick() == 1
    updated = client.put(
        f"/api/agents/{agent['id']}",
        json={"stop_pct": "0.05"},
    )
    assert updated.status_code == 200, updated.text
    later = datetime.now(UTC) - timedelta(minutes=16)
    second = _candle("BTC/USDT", later, "90")
    second["timeframe"] = "15m"
    assert client.post("/api/market/candles", json={"candles": [second]}).status_code == 200
    monkeypatch.setattr(settings(), "autonomous_signals", True)
    assert settings().autonomous_signals is True
    assert autonomous() == 1
    with SessionLocal() as db:
        sell = db.scalar(select(Order).where(Order.side == "SELL"))
        assert sell.price == Decimal("90")
        assert sell.mode == "SIMULATION"
    monkeypatch.setattr(settings(), "autonomous_signals", False)
    assert autonomous() == 0


def test_candidate_needs_thirty_paper_days(client):
    assert step_advances(Decimal("1"), Decimal("0.10")) is True
    assert step_advances(Decimal("1"), Decimal("0.11")) is False
    assert step_advances(Decimal("-1"), Decimal("0")) is False
    signup(client, "gate@example.com")
    agent = agent_ready(client)
    old = now() - timedelta(days=31)
    with SessionLocal.begin() as db:
        user = db.scalar(select(User))
        version = db.get(StrategyVersion, "synthetic-trend-v1")
        version.status = "robust"
        account = db.scalar(select(Account))
        for index in range(30):
            order = Order(
                tenant_id=user.tenant_id,
                account_id=account.id,
                agent_id=agent["id"],
                idempotency_key=f"paper-hist-{index:02d}",
                request_hash=f"paper-hist-{index}",
                symbol="SYNTH-ETF",
                side="BUY",
                quantity=Decimal("1"),
                price=Decimal("100"),
                state="FILLED",
                mode="PAPER",
                slippage_bps=Decimal(0),
            )
            db.add(order)
            db.flush()
            db.add(
                Execution(
                    tenant_id=user.tenant_id,
                    order_id=order.id,
                    quantity=Decimal("1"),
                    price=Decimal("100"),
                    created_at=old,
                )
            )
        blocked = promote_candidate(db, user.tenant_id, version.id)
        assert blocked == "candidate"
        assert "HUMAN_APPROVAL" in live_blockers(db, user.tenant_id, version.id)
        assert "LIVE_DISABLED" in live_blockers(db, user.tenant_id, version.id)


def test_slippage_blocks_candidate(client):
    signup(client, "slipgate@example.com")
    agent = agent_ready(client)
    old = now() - timedelta(days=31)
    with SessionLocal.begin() as db:
        user = db.scalar(select(User))
        version = db.get(StrategyVersion, "synthetic-trend-v1")
        version.status = "robust"
        account = db.scalar(select(Account))
        for index in range(30):
            order = Order(
                tenant_id=user.tenant_id,
                account_id=account.id,
                agent_id=agent["id"],
                idempotency_key=f"slip-hist-{index:02d}",
                request_hash=f"slip-hist-{index}",
                symbol="SYNTH-ETF",
                side="BUY",
                quantity=Decimal("1"),
                price=Decimal("100"),
                state="FILLED",
                mode="PAPER",
                slippage_bps=Decimal(40),
            )
            db.add(order)
            db.flush()
            db.add(
                Execution(
                    tenant_id=user.tenant_id,
                    order_id=order.id,
                    quantity=Decimal("1"),
                    price=Decimal("100"),
                    created_at=old,
                )
            )
        status = promote_candidate(db, user.tenant_id, version.id)
        assert status == "paper"
        assert "SLIPPAGE" in live_blockers(db, user.tenant_id, version.id)


def test_kill_and_rejected_order_alert(client):
    signup(client, "alert@example.com")
    agent = agent_ready(client)
    placed = client.post(
        "/api/orders",
        json={"agent_id": agent["id"], "quantity": "1", "idempotency_key": "alert-order-1"},
    )
    assert placed.status_code == 200
    killed = client.post(
        "/api/risk/kill",
        json={"confirm": "SUSPEND_NEW_ORDERS", "cancel_pending": False, "close_positions": False},
    )
    assert killed.json()["positions_closed"] is False
    kill_alert = json.loads((settings().mail_dir.parent / "alerts" / "latest.json").read_text())
    assert "Kill switch" in kill_alert["message"]
    assert tick() == 1
    with SessionLocal() as db:
        order = db.scalar(select(Order).where(Order.idempotency_key == "alert-order-1"))
        assert order.state == "REJECTED"
    rejected = json.loads((settings().mail_dir.parent / "alerts" / "latest.json").read_text())
    assert "rejected" in rejected["message"]


def test_backup_plan_does_not_execute():
    plan = drill("postgresql://atlas@localhost/atlas")
    assert plan["backup"][0] == "pg_dump"
    assert plan["restore"][0] == "pg_restore"
    assert "experiments" in plan["tables"]
    assert plan["executed"] is False
    drilled = run_drill("postgresql://atlas@localhost/atlas")
    assert drilled["executed"] is False


def test_external_broker_builders_do_not_send():
    order = OrderRequest("cid-1", "BTC/USDT", "BUY", Decimal("1"), Decimal("100"), "PAPER")
    alpaca = AlpacaBroker()
    built = alpaca.build(order)
    assert built["path"] == "/v2/orders"
    assert built["client_order_id"] == "cid-1"
    try:
        alpaca.submit(order)
        missing = False
    except BrokerUnavailable as exc:
        missing = "missing" in str(exc)
    assert missing
    try:
        AlpacaBroker("key", "secret").submit(order)
        withheld = False
    except BrokerUnavailable as exc:
        withheld = "not sent" in str(exc)
    assert withheld
    ibkr = IbkrBroker("desk")
    assert ibkr.build(order)["path"] == "/iserver/account/orders"
    try:
        ibkr.submit(order)
        ib_withheld = False
    except BrokerUnavailable as exc:
        ib_withheld = "not sent" in str(exc)
    assert ib_withheld
    try:
        Mt5Broker().submit(order)
        windows = False
    except BrokerUnavailable as exc:
        windows = "Windows" in str(exc)
    assert windows

    class Client:
        def __init__(self):
            self.calls = []

        def cancel_order(self, *args, **kwargs):
            self.calls.append(args)

        def fetch_order(self, *args, **kwargs):
            return {"status": "closed", "filled": "1", "average": "100"}

    remote = Client()
    broker = CcxtBroker(client=remote)
    broker.cancel("cid-1", "BTC/USDT")
    fetched = broker.fetch_order("cid-1", "BTC/USDT")
    assert remote.calls[0][0] == "cid-1"
    assert remote.calls[0][1] == "BTC/USDT"
    assert remote.calls[0][2]["clientOrderId"] == "cid-1"
    assert fetched.client_order_id == "cid-1"


def test_agent_update_accepts_exit_rules(client):
    signup(client, "exits@example.com")
    assert client.put("/api/profile", json=ANSWERS).status_code == 200
    created = client.post(
        "/api/agents",
        json={
            "name": "Stops",
            "strategy_id": "synthetic-trend-v1",
            "capital": "5000",
            "stop_pct": "0.02",
            "target_pct": "0.04",
            "max_hold_bars": 6,
        },
    )
    assert created.status_code == 201, created.text
    with SessionLocal() as db:
        row = db.get(Agent, created.json()["id"])
        assert row.stop_pct == Decimal("0.02")
        assert row.target_pct == Decimal("0.04")
        assert row.max_hold_bars == 6
