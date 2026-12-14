import inspect
import json
import re
import urllib.error
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from conftest import signup
from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.domain.approval import DEFAULT_POLICY, Policy
from app.domain.backtest import (
    FEE_BPS,
    SLIPPAGE_BPS,
    final_run,
    final_window,
    required_bars,
    window_starts,
)
from app.domain.strategy import on_bar
from app.models import (
    Candle,
    Experiment,
    Instrument,
    Lesson,
    LlmSpend,
    StrategySource,
    StrategyVersion,
    User,
)
from app.services import llm, sandbox
from app.services.auditor import audit
from app.services.bars import load_bars
from app.services.generator import ProposalError, prompt, propose
from app.services.llm import LlmError
from app.services.market_data import store_candles
from app.services.memory import REPEAT_RULE, add_lesson, fingerprint, is_repeat
from app.services.research import cycle
from app.services.roles import AUDITOR, GENERATOR
from app.worker import autonomous, maintain, tick

SYMBOL = "BTC/USDT"
HYPOTHESIS = "Buying the low bar of a two-bar range and selling the high bar beats costs"
OTHER = "Selling the high bar after buying any bar below the midpoint survives doubled costs"
STRATEGY = (
    "def on_bar(bars, position):\n"
    "    close = Decimal(str(bars[-1]['close']))\n"
    "    held = Decimal(str(position.get('quantity', '0')))\n"
    "    if held == 0 and close < Decimal('105'):\n"
    "        return [{'side': 'BUY', 'quantity': '1'}]\n"
    "    if held > 0 and close > Decimal('105'):\n"
    "        return [{'side': 'SELL', 'quantity': str(held)}]\n"
    "    return []\n"
)
APPROVE = '{"verdict": "approve", "defects": []}'


def _proposal(hypothesis=HYPOTHESIS, code=STRATEGY, **changes) -> str:
    body = {
        "hypothesis": hypothesis,
        "code": code,
        "stop_pct": None,
        "target_pct": None,
        "max_hold_bars": None,
    }
    body.update(changes)
    return json.dumps(body)


def _fenced(payload: str, lead: str = "Here is the answer.") -> str:
    return f"{lead}\n```json\n{payload}\n```\n"


class FakeLlm:
    def __init__(self, proposals=(), audits=(APPROVE,)):
        self.proposals = list(proposals)
        self.audits = list(audits)
        self.calls: list[tuple[str, str]] = []

    def __call__(self, system, user):
        self.calls.append((system, user))
        if system == GENERATOR:
            return self.proposals.pop(0) if self.proposals else "I have no more ideas."
        assert system == AUDITOR, system
        return self.audits.pop(0) if len(self.audits) > 1 else self.audits[0]

    def count(self, system) -> int:
        return sum(1 for seen, _ in self.calls if seen == system)


def _candles(symbol=SYMBOL, count=700) -> None:
    start = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    start -= timedelta(hours=count + 2)
    first = {
        "symbol": symbol,
        "timeframe": "1h",
        "open_time": start,
        "open": "100",
        "high": "100",
        "low": "100",
        "close": "100",
        "volume": "1",
    }
    with SessionLocal.begin() as db:
        assert store_candles(db, "binance", "spot", [first])["stored"] == 1
        instrument = db.scalar(select(Instrument.id).where(Instrument.symbol == symbol))
        for index in range(1, count):
            price = Decimal(100 if index % 2 == 0 else 110)
            db.add(
                Candle(
                    instrument_id=instrument,
                    timeframe="1h",
                    open_time=start + timedelta(hours=index),
                    open=price,
                    high=price,
                    low=price,
                    close=price,
                    volume=Decimal(1),
                    complete=True,
                )
            )


def _elapse(minutes=61) -> None:
    with SessionLocal.begin() as db:
        for row in db.scalars(select(Experiment).where(Experiment.origin == "generator")):
            row.created_at -= timedelta(minutes=minutes)


def _experiments() -> list[Experiment]:
    with SessionLocal() as db:
        return list(db.scalars(select(Experiment).order_by(Experiment.created_at)))


def _spend() -> tuple[int, Decimal]:
    with SessionLocal() as db:
        row = db.scalar(select(LlmSpend))
        return (0, Decimal(0)) if row is None else (row.calls, row.usd)


def _published() -> list[StrategyVersion]:
    with SessionLocal() as db:
        return list(db.scalars(select(StrategyVersion).where(StrategyVersion.status == "robust")))


def _tenant() -> str:
    with SessionLocal() as db:
        return db.scalar(select(User.tenant_id))


@pytest.fixture
def lab(client, monkeypatch):
    signup(client, "research@example.com")
    _candles()
    fake = FakeLlm()
    monkeypatch.setattr(llm, "remote", fake)
    monkeypatch.setattr(settings(), "llm_api_key", "test-key")
    monkeypatch.setattr(settings(), "research_worker", True)
    return fake


def test_autonomous_research_cycle(client, lab, monkeypatch):
    commands = []
    build = sandbox._command

    def spy(script):
        commands.append(build(script))
        return commands[-1]

    monkeypatch.setattr(sandbox, "_command", spy)
    lab.proposals = [_fenced(_proposal(stop_pct=0.5, max_hold_bars=50))]
    lab.audits = [_fenced(APPROVE, "No defects found, nothing to reject.")]

    assert maintain() == 0
    queued = _experiments()
    assert len(queued) == 1
    assert queued[0].status == "queued"
    assert queued[0].origin == "generator"
    assert queued[0].hypothesis == HYPOTHESIS
    assert queued[0].code == STRATEGY
    assert queued[0].params == {
        "symbol": SYMBOL,
        "timeframe": "1h",
        "stop_pct": "0.5",
        "max_hold_bars": "50",
    }
    assert [system for system, _ in lab.calls] == [GENERATOR]
    listed = client.get("/api/research/experiments").json()
    assert [(row["status"], row["origin"]) for row in listed] == [("queued", "generator")]
    assert _published() == []

    commands.clear()
    assert maintain() == 0
    done = _experiments()
    assert len(done) == 1
    assert done[0].status == "robust", done[0].result
    assert done[0].origin == "generator"
    assert done[0].result["reasons"] == []
    assert done[0].result["auditor"] == {"verdict": "approve", "defects": []}
    assert Decimal(done[0].result["equity"]) > Decimal("100000")
    assert len(done[0].result["pnls"]) >= DEFAULT_POLICY.min_trades
    with SessionLocal() as db:
        version = db.get(StrategyVersion, done[0].result["strategy_id"])
        assert version.status == "robust"
        assert version.simulation_only is True
        assert db.get(StrategySource, version.id).source == STRATEGY
    assert [system for system, _ in lab.calls] == [GENERATOR, AUDITOR]
    assert lab.calls[1][1] == STRATEGY
    assert _spend() == (2, Decimal("0.02"))
    assert len(commands) >= 5
    assert all(item[0] == sandbox.BWRAP and "--unshare-all" in item for item in commands)
    listed = client.get("/api/research/experiments").json()
    assert [(row["status"], row["origin"]) for row in listed] == [("robust", "generator")]

    for _ in range(3):
        assert maintain() == 0
    assert len(lab.calls) == 2
    assert len(_experiments()) == 1
    assert len(_published()) == 1


def test_auditor_verdict_is_structured_and_fails_closed(client, lab):
    first, second, third = (f"{HYPOTHESIS} in regime {name}" for name in ("one", "two", "three"))
    lab.proposals = [_proposal(first), _proposal(second), _proposal(third)]
    lab.audits = [
        '{"verdict": "approve", "defects": ["no defects"]}',
        "I approve this strategy, it has no defects.",
        '{"verdict": "reject", "defects": ["trades on the bar it reads"]}',
        APPROVE,
    ]
    for _ in range(3):
        maintain()
        maintain()
        _elapse()
    rows = {row.hypothesis: row for row in _experiments()}
    assert rows[first].status == "robust", rows[first].result
    assert rows[first].result["auditor"] == {"verdict": "approve", "defects": ["no defects"]}
    assert rows[second].status == "rejected"
    assert rows[second].result == {"reasons": ["AUDIT_INVALID"]}
    assert rows[third].status == "rejected"
    assert rows[third].result == {
        "reasons": ["AUDIT"],
        "auditor": {"verdict": "reject", "defects": ["trades on the bar it reads"]},
    }
    assert {row.origin for row in rows.values()} == {"generator"}
    assert len(_published()) == 1
    assert lab.count(AUDITOR) == 3
    with SessionLocal() as db:
        lesson = db.scalar(select(Lesson).where(Lesson.summary == "Auditoria reprovou o código"))
        assert lesson.cause == "trades on the bar it reads"
        tenant = rows[first].tenant_id
        for reply in (
            '{"verdict": "maybe", "defects": []}',
            '{"verdict": "approve"}',
            '{"verdict": "approve", "defects": [], "note": "extra"}',
            f"No defects. {APPROVE}",
            "",
        ):
            assert audit(db, tenant, STRATEGY, lambda system, user, reply=reply: reply) is None
        fenced = audit(db, tenant, STRATEGY, lambda system, user: _fenced(APPROVE, "no defects"))
        assert fenced is not None and fenced.verdict == "approve"


def test_repeated_hypothesis_is_blocked_by_memory(client, lab):
    lab.proposals = [_proposal(), _proposal(HYPOTHESIS.upper() + " !!")]
    maintain()
    maintain()
    _elapse()
    maintain()
    maintain()
    rows = _experiments()
    assert [row.status for row in rows] == ["robust", "rejected"]
    assert rows[1].result == {"reasons": ["REPEATED_HYPOTHESIS"]}
    assert rows[1].origin == "generator"
    assert lab.count(GENERATOR) == 2
    assert lab.count(AUDITOR) == 1
    assert len(_published()) == 1
    assert HYPOTHESIS in lab.calls[-1][1]
    maintain()
    assert lab.count(GENERATOR) == 2


def test_spend_cap_stops_producer_without_breaking_loop(client, lab, monkeypatch):
    monkeypatch.setattr(settings(), "llm_daily_usd", Decimal("0.01"))
    lab.proposals = ["not json", _proposal()]
    assert maintain() == 0
    assert len(lab.calls) == 1
    assert _spend() == (1, Decimal("0.01"))
    assert _experiments() == []
    for _ in range(3):
        assert maintain() == 0
        assert tick() == 0
    assert len(lab.calls) == 1
    assert _spend() == (1, Decimal("0.01"))
    assert _experiments() == []


def test_spend_cap_keeps_queued_experiment_until_budget_returns(client, lab, monkeypatch):
    monkeypatch.setattr(settings(), "llm_daily_usd", Decimal("0.01"))
    lab.proposals = [_proposal()]
    maintain()
    assert [row.status for row in _experiments()] == ["queued"]
    for _ in range(2):
        assert maintain() == 0
    assert [row.status for row in _experiments()] == ["queued"]
    assert lab.count(AUDITOR) == 0
    assert _spend() == (1, Decimal("0.01"))
    monkeypatch.setattr(settings(), "llm_daily_usd", Decimal("2"))
    maintain()
    assert [row.status for row in _experiments()] == ["robust"]
    assert _spend() == (2, Decimal("0.02"))


def test_minimum_interval_between_proposals(client, lab):
    lab.proposals = [_proposal(), _proposal(OTHER)]
    for _ in range(4):
        maintain()
    assert lab.count(GENERATOR) == 1
    _elapse(58)
    maintain()
    assert lab.count(GENERATOR) == 1
    _elapse(3)
    maintain()
    assert lab.count(GENERATOR) == 2
    assert [row.status for row in _experiments()] == ["robust", "queued"]


def test_producer_serves_each_tenant_and_rotates_symbols(client, lab):
    signup(client, "second@example.com")
    _candles("ETH/USDT")
    lab.proposals = [_proposal(), _proposal(), _proposal(OTHER), _proposal(OTHER)]
    for _ in range(4):
        maintain()
    _elapse()
    for _ in range(4):
        maintain()
    by_tenant: dict[str, list[Experiment]] = {}
    for row in _experiments():
        by_tenant.setdefault(row.tenant_id, []).append(row)
    assert len(by_tenant) == 2
    for rows in by_tenant.values():
        assert [row.status for row in rows] == ["robust", "robust"]
        assert [row.params["symbol"] for row in rows] == [SYMBOL, "ETH/USDT"]
        assert [row.hypothesis for row in rows] == [HYPOTHESIS, OTHER]
    with SessionLocal() as db:
        spent = {row.tenant_id: row.calls for row in db.scalars(select(LlmSpend))}
    assert spent == dict.fromkeys(by_tenant, 4)
    assert len(_published()) == 4


def test_flag_off_makes_no_llm_call(client, lab, monkeypatch):
    monkeypatch.setattr(settings(), "research_worker", False)
    lab.proposals = [_proposal()]
    with SessionLocal.begin() as db:
        db.add(
            Experiment(
                tenant_id=db.scalar(select(User.tenant_id)),
                hypothesis="left in the queue",
                hypothesis_fp="f" * 64,
                code=STRATEGY,
                code_hash="0" * 64,
                params={"symbol": SYMBOL, "timeframe": "1h"},
                result={},
                status="queued",
            )
        )
    for _ in range(3):
        assert tick() == 0
        assert autonomous() == 0
        assert maintain() == 0
    assert lab.calls == []
    assert [row.status for row in _experiments()] == ["queued"]
    assert _spend() == (0, Decimal(0))
    assert _published() == []


def test_producer_needs_key_candles_and_isolation(client, lab, monkeypatch, tmp_path):
    lab.proposals = [_proposal()]
    monkeypatch.setattr(settings(), "llm_api_key", "")
    maintain()
    assert lab.calls == []
    monkeypatch.setattr(settings(), "llm_api_key", "test-key")
    assert required_bars(DEFAULT_POLICY) == 647
    monkeypatch.setattr("app.workers.research.required_bars", lambda policy: 701)
    maintain()
    assert lab.calls == []
    monkeypatch.setattr("app.workers.research.required_bars", required_bars)
    monkeypatch.setattr(sandbox, "BWRAP", str(tmp_path / "missing-bwrap"))
    maintain()
    assert lab.calls == []
    assert _experiments() == []
    refused = client.post("/api/research/propose", json={})
    assert refused.status_code == 503
    assert lab.calls == []
    with SessionLocal.begin() as db:
        blocked = cycle(db, _tenant(), HYPOTHESIS, STRATEGY, [{"close": "1"}], transport=lab)
        assert blocked.status == "rejected"
        assert blocked.result == {"reasons": ["ISOLATION_UNAVAILABLE"]}
    assert lab.calls == []
    builtin = client.post("/api/research/run", json={"context": {"symbol": SYMBOL}})
    assert builtin.status_code == 200, builtin.text
    assert "equity" in builtin.json()["result"]


def test_unusable_proposal_is_recorded_and_waits_for_interval(client, lab):
    no_exit = "def on_bar(bars, position):\n    return [{'side': 'BUY', 'quantity': '1'}]\n"
    lab.proposals = [
        "Sure! " + _proposal(),
        _proposal(code="def helper():\n    return []\n"),
        _proposal(OTHER, no_exit),
    ]
    maintain()
    rows = _experiments()
    assert [(row.status, row.origin, row.code) for row in rows] == [("rejected", "generator", "")]
    assert rows[0].result == {"reasons": ["GENERATOR_INVALID"]}
    assert rows[0].params == {"symbol": SYMBOL, "timeframe": "1h"}
    assert lab.count(GENERATOR) == 2
    assert _spend() == (2, Decimal("0.02"))
    maintain()
    assert lab.count(GENERATOR) == 2
    _elapse()
    maintain()
    assert lab.count(GENERATOR) == 3
    assert "Gerador não devolveu" not in lab.calls[-1][1]
    maintain()
    rows = _experiments()
    assert rows[1].hypothesis == OTHER
    assert rows[1].status == "rejected"
    assert rows[1].result == {"reasons": ["EXIT_REQUIRED"]}
    assert lab.count(AUDITOR) == 0


def test_provider_failure_is_recorded_without_breaking_loop(client, lab, monkeypatch):
    def down(system, user):
        lab.calls.append((system, user))
        raise LlmError("LLM request failed")

    monkeypatch.setattr(llm, "remote", down)
    assert maintain() == 0
    rows = _experiments()
    assert [(row.status, row.result) for row in rows] == [
        ("rejected", {"reasons": ["GENERATOR_ERROR"]})
    ]
    assert maintain() == 0
    assert len(lab.calls) == 1
    assert _spend() == (0, Decimal(0))


def test_crashing_strategy_and_worker_error_close_the_experiment(client, lab, monkeypatch):
    crash = (
        "def on_bar(bars, position):\n    raise KeyError('SELL never happens')\n"
        "# stop is mentioned so the exit lock passes\n"
    )
    lab.proposals = [_proposal(code=crash), _proposal(OTHER)]
    maintain()
    maintain()
    rows = _experiments()
    assert rows[0].status == "rejected"
    assert rows[0].result["reasons"] == ["SANDBOX_ERROR"]
    assert "KeyError" in rows[0].result["detail"]
    assert rows[0].result["auditor"] == {"verdict": "approve", "defects": []}
    assert _published() == []

    _elapse()
    maintain()
    queued = _experiments()[1]
    assert queued.status == "queued"

    def broken(*args, **kwargs):
        raise KeyError("unexpected")

    monkeypatch.setattr("app.services.research.walk_forward", broken)
    assert maintain() == 0
    closed = _experiments()[1]
    assert closed.id == queued.id
    assert closed.status == "rejected"
    assert closed.result == {"reasons": ["WORKER_ERROR"]}
    assert closed.origin == "generator"
    audits = lab.count(AUDITOR)
    assert maintain() == 0
    assert lab.count(AUDITOR) == audits


def test_generator_prompt_validation_and_retry(client):
    signup(client, "generator@example.com")
    tenant = _tenant()
    context = {"symbol": SYMBOL, "timeframe": "1h"}
    with SessionLocal.begin() as db:
        for index in range(25):
            add_lesson(
                db, tenant, "guidance", context, f"Backtest {index}", "MIN_TRADES", "x", "backtest"
            )
        add_lesson(
            db,
            tenant,
            "guidance",
            {"strategy_id": "live-1"},
            "Resultado ao vivo saiu da faixa do backtest",
            "drift",
            "revalidate",
            "live",
            "live-1",
        )
        lock = add_lesson(
            db, tenant, "lock", {}, "Sem barras futuras", "vazamento", "bars_ahead", "human"
        )
        db.flush()
        lock.created_at -= timedelta(days=1)
    fake = FakeLlm(["Here you go: " + _proposal(), _fenced(_proposal(target_pct="0.03"))])
    with SessionLocal.begin() as db:
        proposal = propose(db, tenant, context, fake)
    assert proposal.hypothesis == HYPOTHESIS
    assert proposal.code == STRATEGY
    assert proposal.exits() == {"target_pct": "0.03"}
    assert [system for system, _ in fake.calls] == [GENERATOR, GENERATOR]
    first, second = (user for _, user in fake.calls)
    assert "- [live/guidance] Resultado ao vivo saiu da faixa do backtest: drift" in first
    assert first.index("[live/guidance]") < first.index("[backtest/guidance]")
    assert "- [human/lock] Sem barras futuras: vazamento (the code must not match" in first
    assert "bars_ahead" in first
    assert first.count("[backtest/guidance]") == 18
    assert '"symbol": "BTC/USDT"' in first
    assert second.startswith(first) and len(second) > len(first)
    assert _spend() == (2, Decimal("0.02"))

    invalid = [
        _proposal(code="def helper():\n    return []\n"),
        _proposal(code="def on_bar(bars, position):\n    return [\n"),
        _proposal(note="extra key"),
        _proposal(stop_pct=1.5),
        _proposal(max_hold_bars=0),
        _proposal(hypothesis="too short"),
        json.dumps({"hypothesis": HYPOTHESIS, "code": STRATEGY}),
        json.dumps([_proposal()]),
        "```json\n" + _proposal()[:-1] + "\n```",
    ]
    for reply in invalid:
        fake = FakeLlm([reply, reply])
        with SessionLocal.begin() as db:
            with pytest.raises(ProposalError):
                propose(db, tenant, context, fake)
            assert len(fake.calls) == 2
    assert _spend() == (2 + 2 * len(invalid), Decimal("0.02") * (1 + len(invalid)))


def test_propose_route(client, monkeypatch):
    signup(client, "propose@example.com")
    monkeypatch.setattr(settings(), "llm_api_key", "")
    fake = FakeLlm([_proposal(), "nope", "still nope"])
    monkeypatch.setattr(llm, "remote", fake)
    denied = client.post("/api/research/propose", json={"context": {"symbol": SYMBOL}})
    assert denied.status_code == 409
    assert denied.json()["detail"] == "LLM key is not configured"

    monkeypatch.setattr(settings(), "llm_api_key", "test-key")
    short = client.post("/api/research/propose", json={"context": {"symbol": SYMBOL}})
    assert short.status_code == 422
    assert short.json()["detail"] == "Not enough complete candles"
    assert fake.calls == []

    _candles()
    created = client.post("/api/research/propose", json={})
    assert created.status_code == 201, created.text
    body = created.json()
    assert set(body) == {"id", "status", "hypothesis", "origin", "result"}
    assert body["origin"] == "generator"
    assert body["hypothesis"] == HYPOTHESIS
    assert body["status"] == "robust", body["result"]
    assert body["result"]["auditor"] == {"verdict": "approve", "defects": []}
    with SessionLocal() as db:
        assert db.get(StrategySource, body["result"]["strategy_id"]).source == STRATEGY
        stored = db.get(Experiment, body["id"])
        assert stored.params == {"symbol": SYMBOL}
    assert _spend() == (2, Decimal("0.02"))

    ran = client.post("/api/research/run", json={"context": {"symbol": SYMBOL}})
    assert ran.status_code == 200, ran.text
    listed = client.get("/api/research/experiments").json()
    assert {row["id"]: row["origin"] for row in listed} == {
        body["id"]: "generator",
        ran.json()["id"]: "human",
    }
    assert _spend() == (3, Decimal("0.03"))

    invalid = client.post("/api/research/propose", json={"context": {"symbol": SYMBOL}})
    assert invalid.status_code == 422
    assert invalid.json()["detail"] == "Generator returned an invalid proposal"
    assert _spend() == (5, Decimal("0.05"))
    assert len(_experiments()) == 2

    monkeypatch.setattr(settings(), "llm_daily_usd", Decimal("0.05"))
    calls = len(fake.calls)
    capped = client.post("/api/research/propose", json={"context": {"symbol": SYMBOL}})
    assert capped.status_code == 429
    assert capped.json()["detail"] == "Daily LLM spend cap reached"
    assert len(fake.calls) == calls

    client.headers.pop("X-CSRF-Token")
    assert client.post("/api/research/propose", json={}).status_code == 403


def test_remote_transport_request_and_failure(monkeypatch):
    seen = {}

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            payload = {
                "choices": [{"message": {"content": APPROVE}}],
                "usage": {"total_tokens": 1500},
            }
            return json.dumps(payload).encode()

    def opened(request, timeout):
        seen["url"] = request.full_url
        seen["auth"] = request.get_header("Authorization")
        seen["body"] = json.loads(request.data)
        seen["timeout"] = timeout
        return Reply()

    monkeypatch.setattr(settings(), "llm_api_key", "test-key")
    monkeypatch.setattr(llm.urllib.request, "urlopen", opened)
    assert llm.remote("system text", "user text") == (APPROVE, {"total_tokens": 1500})
    assert seen["url"] == "https://api.openai.com/v1/chat/completions"
    assert seen["auth"] == "Bearer test-key"
    assert seen["timeout"] == 300
    assert [item["role"] for item in seen["body"]["messages"]] == ["system", "user"]

    monkeypatch.setattr(settings(), "llm_timeout_seconds", 45)
    llm.remote("system text", "user text")
    assert seen["timeout"] == 45

    def refused(request, timeout):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(llm.urllib.request, "urlopen", refused)
    with pytest.raises(LlmError):
        llm.remote("system text", "user text")


def test_reported_ticks_are_the_charge():
    usage = {
        "prompt_tokens": 1000,
        "completion_tokens": 10,
        "total_tokens": 2010,
        "completion_tokens_details": {"reasoning_tokens": 1000},
        "cost_in_usd_ticks": 123_450_000,
    }
    assert llm._priced((APPROVE, usage)) == (APPROVE, Decimal("0.012345"))


def test_tokens_are_priced_as_input_and_output(monkeypatch):
    usage = {"prompt_tokens": 1000, "completion_tokens": 500, "total_tokens": 1500}
    assert llm._priced((APPROVE, usage))[1] == Decimal("0.005")

    monkeypatch.setattr(settings(), "llm_input_usd_per_million", Decimal("1"))
    monkeypatch.setattr(settings(), "llm_output_usd_per_million", Decimal("10"))
    assert llm._priced((APPROVE, usage))[1] == Decimal("0.006")

    assert llm._priced((APPROVE, {"total_tokens": 1500}))[1] == Decimal("0.015")
    assert llm._priced((APPROVE, {}))[1] == llm.CALL_USD


def test_reasoning_tokens_bill_as_output_once():
    separate = {
        "prompt_tokens": 1000,
        "completion_tokens": 100,
        "total_tokens": 2100,
        "completion_tokens_details": {"reasoning_tokens": 1000},
    }
    assert llm._priced((APPROVE, separate))[1] == Decimal("0.0086")

    included = {
        "prompt_tokens": 1000,
        "completion_tokens": 1100,
        "total_tokens": 2100,
        "completion_tokens_details": {"reasoning_tokens": 1000},
    }
    assert llm._priced((APPROVE, included))[1] == Decimal("0.0086")

    untotalled = {
        "prompt_tokens": 1000,
        "completion_tokens": 100,
        "completion_tokens_details": {"reasoning_tokens": 1000},
    }
    assert llm._priced((APPROVE, untotalled))[1] == Decimal("0.0086")


def test_thinking_counted_only_in_the_total_bills_as_output():
    gemini = {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 2100}
    assert llm._priced((APPROVE, gemini))[1] == Decimal("0.0086")


def test_cycle_writes_a_readable_rule_and_still_refuses_the_hypothesis(client, monkeypatch):
    monkeypatch.setattr(settings(), "llm_api_key", "")
    monkeypatch.setattr(
        "app.services.research.walk_forward",
        lambda *args, **kwargs: {
            "reasons": ["MIN_TRADES"],
            "test": {"equity": Decimal(0), "pnls": [], "drawdown": Decimal(0)},
            "windows": 1,
            "regime": "range",
            "monte_carlo": "0",
            "perturbation": [],
        },
    )
    signup(client, "readable-rule@example.com")
    code = inspect.getsource(on_bar)
    bars = [{"close": "100", "open": "100", "high": "100", "low": "100"}]
    with SessionLocal.begin() as db:
        tenant = db.scalar(select(User.tenant_id))
        first = cycle(db, tenant, HYPOTHESIS, code, bars)
        assert first.status == "rejected"
        lesson = db.scalar(select(Lesson))
        assert lesson.kind == "guidance"
        assert lesson.rule == REPEAT_RULE
        assert re.fullmatch(r"[0-9a-fA-F]{64}", lesson.rule) is None
        assert lesson.hypothesis_hash == fingerprint(HYPOTHESIS)
        assert is_repeat(db, tenant, HYPOTHESIS, "")
        assert not is_repeat(db, tenant, HYPOTHESIS, "o stop passa a ser declarado")
        db.delete(first)
        db.flush()
        second = cycle(db, tenant, HYPOTHESIS.upper() + " !!", code, bars)
        assert second.result == {"reasons": ["REPEATED_HYPOTHESIS"]}
        rules = list(db.scalars(select(Lesson.rule)))
        assert rules
        assert all(re.fullmatch(r"[0-9a-fA-F]{64}", rule) is None for rule in rules)


def test_repeat_still_matches_a_hash_left_in_rule(client):
    signup(client, "legacy-rule@example.com")
    digest = fingerprint(HYPOTHESIS)
    with SessionLocal.begin() as db:
        tenant = db.scalar(select(User.tenant_id))
        add_lesson(db, tenant, "guidance", {}, "Hipótese antiga", "rejeitada", digest, "backtest")
        legacy = db.scalar(select(Lesson))
        assert legacy.hypothesis_hash == ""
        assert legacy.rule == digest
        assert is_repeat(db, tenant, HYPOTHESIS, "")
        assert not is_repeat(db, tenant, HYPOTHESIS, "agora declaro o que muda")
        db.delete(legacy)
        db.flush()
        add_lesson(db, tenant, "lock", {}, "Trava", "expressão", digest, "human")
        assert is_repeat(db, tenant, HYPOTHESIS, "") is False


RARE = (
    "def on_bar(bars, position):\n"
    "    held = Decimal(str(position.get('quantity', '0')))\n"
    "    if held == 0 and len(bars) % 50 == 0:\n"
    "        return [{'side': 'BUY', 'quantity': '1'}]\n"
    "    if held > 0:\n"
    "        return [{'side': 'SELL', 'quantity': str(held)}]\n"
    "    return []\n"
)


def test_prompt_states_the_policy_in_configured_numbers(client):
    signup(client, "policy@example.com")
    _candles()
    policy = Policy(min_trades=37, min_profit_factor=Decimal("1.45"), max_drawdown=Decimal("0.13"))
    window = final_window(700)
    assert window == 700 - window_starts(700)[-1] == 216
    assert final_window(13139) == 3948
    trip = 2 * (FEE_BPS + SLIPPAGE_BPS)
    with SessionLocal() as db:
        text = prompt(db, _tenant(), {"symbol": SYMBOL, "timeframe": "1h"}, policy)
        default = prompt(db, _tenant(), {"symbol": SYMBOL, "timeframe": "1h"})
        bars = load_bars(db, SYMBOL, "1h")
    assert "on the 700 bars available" in text
    assert f"last one of {window} bars, needs at least 37 closed trades" in text
    assert f"every {window // 37} bars on average" in text
    assert "profit factor of 1.45 or more, drawdown of at most 0.13" in text
    assert f"{FEE_BPS} bps of fee and {SLIPPAGE_BPS} bps of slippage" in text
    assert f"{trip} bps per round trip and {2 * trip} bps with doubled costs" in text
    assert "MIN_TRADES" in text
    assert f"needs at least {DEFAULT_POLICY.min_trades} closed trades" in default
    assert f"every {window // DEFAULT_POLICY.min_trades} bars" in default
    assert len(final_run(bars, STRATEGY)["lengths"]) == window


def test_tested_hypotheses_carry_reasons_and_metrics(client):
    signup(client, "scorecard@example.com")
    _candles()
    tenant = _tenant()
    context = {"symbol": SYMBOL, "timeframe": "1h"}
    with SessionLocal.begin() as db:
        db.add(
            Experiment(
                tenant_id=tenant,
                hypothesis=HYPOTHESIS,
                hypothesis_fp=fingerprint(HYPOTHESIS),
                code=STRATEGY,
                code_hash="0" * 64,
                params={
                    **context,
                    "stop_pct": "0.035",
                    "target_pct": "0.07",
                    "max_hold_bars": "36",
                },
                result={
                    "reasons": ["MIN_TRADES", "PROFIT_FACTOR"],
                    "pnls": ["10", "-5", "3"],
                    "drawdown": "0.0776",
                    "equity": "92956",
                },
                status="rejected",
                origin="generator",
            )
        )
        add_lesson(
            db, tenant, "guidance", context, "Backtest reprovado", "MIN_TRADES", "x", "backtest"
        )
    with SessionLocal() as db:
        text = prompt(db, tenant, context)
    assert "- [backtest/guidance] Backtest reprovado: MIN_TRADES" in text
    assert (
        f"- [rejected] {HYPOTHESIS} (MIN_TRADES, PROFIT_FACTOR; 3 trades in the last window; "
        "profit factor 2.60; drawdown 0.078; return -0.0704; stop_pct 0.035; target_pct 0.07; "
        "max_hold_bars 36)"
    ) in text


def test_rare_strategy_is_rejected_before_the_auditor(client, lab):
    lab.proposals = [_proposal(OTHER, RARE), _proposal()]
    maintain()
    maintain()
    rows = _experiments()
    assert [row.status for row in rows] == ["rejected"]
    assert rows[0].result["reasons"] == ["MIN_TRADES"]
    assert rows[0].result["screen"] == "final_window"
    assert len(rows[0].result["pnls"]) == 4
    assert lab.count(AUDITOR) == 0
    assert _spend() == (1, Decimal("0.01"))
    with SessionLocal() as db:
        lesson = db.scalar(select(Lesson).where(Lesson.summary == "Backtest reprovado"))
        assert lesson.cause == "MIN_TRADES"
        assert lesson.evidence_id == rows[0].id
    _elapse()
    maintain()
    assert "4 trades in the last window" in lab.calls[-1][1]
    assert "- [backtest/guidance] Backtest reprovado: MIN_TRADES" in lab.calls[-1][1]
