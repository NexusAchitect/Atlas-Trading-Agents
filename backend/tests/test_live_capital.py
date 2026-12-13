"""The capital ladder: a step only rises by a confirmed proposal and falls by itself."""

from datetime import timedelta
from decimal import Decimal

from conftest import signup
from fastapi.testclient import TestClient
from live_kit import (
    STRATEGY,
    account,
    agent_mode,
    approvals,
    go_live,
    queue_live,
    seed_live_trips,
    seed_paper_evidence,
    status,
    switch,
    tenant,
    trade,
    trader,
)
from paper_kit import audits, mark, order, place, publish
from sqlalchemy import select, update

from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import Account, Lesson, StrategyVersion, now
from app.services.capital import earned
from app.services.capital_steps import LADDER, StepMetrics, cap, drawdown
from app.services.lifecycle import step_advances
from app.worker import maintain
from app.workers import execution


def _age_step(days: int) -> None:
    with SessionLocal.begin() as db:
        db.execute(update(Account).values(live_step_started_at=now() - timedelta(days=days)))


def _earn_step(desk, agent, trips: int = 20, days: int = 15) -> None:
    """Closed real trades with a gain and enough days in the step. The exchange balance moves
    by the same amount, so the real book still reconciles."""
    _age_step(days)
    seed_live_trips(agent, trips)
    desk.live.wallet["USDT"] += Decimal("0.5") * trips


def _learn() -> None:
    execution.learn([tenant()])


def _decide(client, proposal_id: str, confirm: str):
    return client.post(f"/api/approvals/{proposal_id}/decision", json={"confirm": confirm})


def _lessons() -> list[Lesson]:
    with SessionLocal() as db:
        return list(
            db.scalars(select(Lesson).where(Lesson.summary == "Capital real recuou para paper"))
        )


def test_ladder_and_step_rules():
    assert LADDER == (Decimal(100), Decimal(500), Decimal(2000), Decimal(10000))
    assert [cap(step) for step in (-1, 0, 1, 2, 3)] == [100, 100, 500, 2000, 10000]
    # 100 -> 110 (peak) -> 105 -> 97, with an open loss of 2 on top: 15 below the peak of 110.
    results = [Decimal(10), Decimal(-5), Decimal(-8)]
    assert drawdown(Decimal(100), results, Decimal(-2)) == Decimal("0.13636364")
    assert drawdown(Decimal(100), [], Decimal(-10)) == Decimal("0.10000000")
    assert drawdown(Decimal(100), [Decimal(5)], Decimal(3)) == Decimal(0)
    assert step_advances(Decimal("0.01"), Decimal("0.10")) is True
    assert step_advances(Decimal(0), Decimal(0)) is False
    assert step_advances(Decimal(5), Decimal("0.1001")) is False

    def metrics(**changes) -> StepMetrics:
        base = {
            "step": 0,
            "cap": Decimal(100),
            "started_at": now(),
            "days": 14,
            "closed_trades": 20,
            "pnl": Decimal(1),
            "unrealized": Decimal(0),
            "drawdown": Decimal(0),
        }
        return StepMetrics(**{**base, **changes})

    assert earned(metrics()) == []
    assert earned(metrics(closed_trades=19)) == ["STEP_TRADES"]
    assert earned(metrics(days=13)) == ["STEP_DAYS"]
    assert earned(metrics(pnl=Decimal(0))) == ["STEP_RESULT"]
    assert earned(metrics(drawdown=Decimal("0.11"))) == ["STEP_RESULT"]
    # An open loss larger than the realized gain keeps the step where it is.
    assert earned(metrics(unrealized=Decimal(-2))) == ["STEP_RESULT"]
    assert earned(metrics(unrealized=Decimal(50), pnl=Decimal(0))) == ["STEP_RESULT"]
    assert earned(metrics(step=3, cap=Decimal(10000))) == ["TOP_STEP"]
    assert earned(metrics(started_at=None)) == ["STEP_NOT_OPEN"]


def test_unconfirmed_proposal_does_not_raise_the_step(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    _earn_step(desk, agent)
    for _ in range(4):
        maintain()
    proposals = approvals("APPROVE_STEP")
    assert [(item.status, item.step) for item in proposals] == [("PENDING", 1)]
    assert len(audits("capital.step_proposed")) == 1
    assert len(desk.live_alerts("Step proposal")) == 1
    book = account()
    assert (book.live_step, book.live_cash, status()) == (0, Decimal("100"), "live_min")
    shown = client.get("/api/capital").json()
    assert (shown["step"], shown["cap"], shown["proposal"]["status"]) == (0, "100", "PENDING")
    assert shown["progress"]["missing"] == []
    queue_live(agent, "over-the-cap", quantity="1.5")
    maintain()
    assert "STEP_CAP" in order("over-the-cap").reasons
    assert desk.posts(desk.live) == []


def test_step_is_not_proposed_before_it_is_earned(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    _earn_step(desk, agent, trips=19)
    _learn()
    assert client.get("/api/capital").json()["progress"]["missing"] == ["STEP_TRADES"]
    _earn_step(desk, agent, trips=0, days=13)
    seed_live_trips(agent, 1, prefix="one-more")
    desk.live.wallet["USDT"] += Decimal("0.5")
    _learn()
    assert client.get("/api/capital").json()["progress"]["missing"] == ["STEP_DAYS"]
    assert approvals("APPROVE_STEP") == []
    # Every criterion met but the real book in doubt: no proposal either.
    _age_step(15)
    with SessionLocal.begin() as db:
        db.execute(update(Account).values(live_reconcile_status="diverged"))
    _learn()
    assert approvals("APPROVE_STEP") == []
    with SessionLocal.begin() as db:
        db.execute(update(Account).values(live_reconcile_status="ok", live_step=3))
    _learn()
    assert client.get("/api/capital").json()["progress"]["missing"] == ["TOP_STEP"]
    assert approvals("APPROVE_STEP") == []


def test_declined_proposal_keeps_the_step_and_waits(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    _earn_step(desk, agent)
    _learn()
    proposal = approvals("APPROVE_STEP")[0]
    declined = _decide(client, proposal.id, "REJECT_STEP")
    assert declined.status_code == 200, declined.text
    assert declined.json()["proposal"]["status"] == "DECLINED"
    assert (declined.json()["step"], declined.json()["cap"]) == (0, "100")
    assert declined.json()["strategy_status"] == "live_min"
    assert (account().live_step, status()) == (0, "live_min")
    assert desk.live_alerts("declined by the owner")
    again = _decide(client, proposal.id, "APPROVE_STEP")
    assert (again.status_code, again.json()["detail"]) == (409, "Proposal is not pending")
    _learn()
    assert [item.status for item in approvals("APPROVE_STEP")] == ["DECLINED"]
    assert client.get("/api/capital").json()["proposal"] is None
    # Fourteen days later the step is offered again.
    monkeypatch.setattr(
        "app.services.capital_steps.clock", lambda: now() + timedelta(days=14, minutes=1)
    )
    _learn()
    assert [item.status for item in approvals("APPROVE_STEP")] == ["DECLINED", "PENDING"]
    assert account().live_step == 0


def test_confirming_checks_everything_again(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    _earn_step(desk, agent)
    _learn()
    proposal = approvals("APPROVE_STEP")[0]
    wrong = _decide(client, proposal.id, "APPROVE_LIVE")
    assert wrong.status_code == 422
    missing = _decide(client, "does-not-exist", "APPROVE_STEP")
    assert (missing.status_code, missing.json()["detail"]) == (404, "Proposal not found")
    first = approvals("APPROVE_LIVE")[0]
    not_a_proposal = _decide(client, first.id, "APPROVE_STEP")
    assert not_a_proposal.status_code == 404
    monkeypatch.setattr(settings(), "live_trading_enabled", False)
    off = _decide(client, proposal.id, "APPROVE_STEP")
    assert (off.status_code, off.json()["detail"]) == (409, "LIVE_DISABLED")
    monkeypatch.setattr(settings(), "live_trading_enabled", True)
    # The step lost its gain after the proposal was made.
    seed_live_trips(agent, 3, entry="100", leave="90", prefix="loss")
    stale = _decide(client, proposal.id, "APPROVE_STEP")
    assert stale.status_code == 409
    assert stale.json()["detail"] == "STEP_RESULT"
    assert [item.status for item in approvals("APPROVE_STEP")] == ["PENDING"]
    book = account()
    assert (book.live_step, book.live_cash, status()) == (0, Decimal("100"), "live_min")
    assert audits("capital.step_up") == []
    # Another account cannot answer this one's proposal.
    with TestClient(app) as stranger:
        signup(stranger, "stranger@example.com")
        foreign = _decide(stranger, proposal.id, "APPROVE_STEP")
        assert (foreign.status_code, foreign.json()["detail"]) == (404, "Proposal not found")
        assert stranger.get("/api/capital").json()["strategy_id"] is None
    assert [item.status for item in approvals("APPROVE_STEP")] == ["PENDING"]


def test_a_proposal_for_a_step_already_taken_cannot_be_confirmed(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    _earn_step(desk, agent)
    _learn()
    proposal = approvals("APPROVE_STEP")[0]
    with SessionLocal.begin() as db:
        db.execute(update(Account).values(live_step=1))
    _age_step(15)
    stale = _decide(client, proposal.id, "APPROVE_STEP")
    assert stale.status_code == 409
    assert "STEP_CHANGED" in stale.json()["detail"].split(",")
    assert account().live_step == 1


def test_live_drift_takes_real_money_back(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    queued = queue_live(agent, "never-left")
    # Ten real trades earning 0.1% each against a backtest of 1% per trade: out of the band.
    seed_live_trips(agent, 10, entry="100", leave="100.1", prefix="thin")
    _learn()
    book = account()
    assert (book.live_step, book.live_step_started_at) == (0, None)
    assert (agent_mode(agent), status()) == ("PAPER", "paper")
    assert [item.status for item in approvals("APPROVE_LIVE")] == ["REVOKED"]
    left = order("never-left")
    assert (left.state, left.reasons) == ("CANCELLED", ["RETREAT"])
    assert queued.client_order_id not in desk.live.book
    retreat = audits("capital.retreat")
    assert [(item["cause"], item["orders_cancelled"]) for item in retreat] == [("DRIFT", 1)]
    assert retreat[0]["agents"] == [agent["id"]]
    assert "retorno real fora da faixa" in _lessons()[0].cause
    assert desk.live_alerts("retreated to PAPER: DRIFT")
    _learn()
    assert len(audits("capital.retreat")) == 1


def test_a_strategy_demoted_in_paper_loses_its_real_money(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    _earn_step(desk, agent)
    _learn()
    assert [item.status for item in approvals("APPROVE_STEP")] == ["PENDING"]
    with SessionLocal.begin() as db:
        db.get(StrategyVersion, STRATEGY).status = "demoted"
    _learn()
    assert [item["cause"] for item in audits("capital.retreat")] == ["STRATEGY_STATUS"]
    assert (agent_mode(agent), status(), account().live_step) == ("PAPER", "demoted", 0)
    assert [item.status for item in approvals("APPROVE_LIVE")] == ["REVOKED"]
    # The pending proposal died with the approval: it can no longer be confirmed.
    proposal = approvals("APPROVE_STEP")[0]
    assert proposal.status == "VOID"
    late = _decide(client, proposal.id, "APPROVE_STEP")
    assert (late.status_code, late.json()["detail"]) == (409, "Proposal is not pending")
    assert account().live_step == 0


def test_owner_rejection_takes_real_money_back_and_evidence_starts_over(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    resting = place(client, agent, "resting-buy", "0.5")
    maintain()
    assert order("resting-buy").state == "SUBMITTED"
    rejected = client.post(
        "/api/approvals", json={"strategy_id": STRATEGY, "confirm": "REJECT_LIVE"}
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "paper"
    assert [item.status for item in approvals("APPROVE_LIVE")] == ["REVOKED"]
    assert (agent_mode(agent), account().live_step) == ("PAPER", 0)
    assert [item["cause"] for item in audits("capital.retreat")] == ["REJECT_LIVE"]
    # The order already at the exchange is pulled back by the follow-up.
    maintain()
    assert order("resting-buy").state == "CANCELLED"
    assert desk.live.book[resting.client_order_id]["status"] == "CANCELED"
    # The paper evidence that bought the first approval does not buy a second one.
    again = client.post("/api/approvals", json={"strategy_id": STRATEGY, "confirm": "APPROVE_LIVE"})
    assert again.status_code == 409
    assert {"PAPER_TRADES", "PAPER_WINDOW"} <= set(again.json()["detail"].split(","))
    back = switch(client, agent, "LIVE")
    assert back.status_code == 409
    assert "HUMAN_APPROVAL" in back.json()["detail"].split(",")
    assert status() == "paper"
    gate = client.get("/api/capital").json()["strategies"][0]
    assert (gate["approved"], gate["live_agents"]) == (False, 0)
    assert {"PAPER_TRADES", "PAPER_WINDOW"} <= set(gate["approval_blockers"])


def test_one_strategy_holds_the_real_capital_at_a_time(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    maintain()
    publish("other-strat", ["0.01", "0.01"])
    other = trader(client, "other-strat", capital="100", name="Other")
    seed_paper_evidence(other, "other-strat", prefix="other-evidence")
    taken = client.post(
        "/api/approvals", json={"strategy_id": "other-strat", "confirm": "APPROVE_LIVE"}
    )
    assert (taken.status_code, taken.json()["detail"]) == (409, "LIVE_SLOT_TAKEN")
    twice = client.post("/api/approvals", json={"strategy_id": STRATEGY, "confirm": "APPROVE_LIVE"})
    assert (twice.status_code, twice.json()["detail"]) == (409, "ALREADY_LIVE")
    assert switch(client, other, "LIVE").status_code == 409
    gates = {row["strategy_id"]: row for row in client.get("/api/capital").json()["strategies"]}
    assert gates["other-strat"]["approval_blockers"] == ["LIVE_SLOT_TAKEN"]
    assert "HUMAN_APPROVAL" in gates["other-strat"]["send_blockers"]
    assert gates[STRATEGY]["send_blockers"] == []
    # After a retreat the real book still holds a position: the next cycle waits for it.
    trade(client, desk.live, agent, "held-position", "BUY", "100", "0.5")
    assert (
        client.post(
            "/api/approvals", json={"strategy_id": STRATEGY, "confirm": "REJECT_LIVE"}
        ).status_code
        == 200
    )
    waiting = client.post(
        "/api/approvals", json={"strategy_id": "other-strat", "confirm": "APPROVE_LIVE"}
    )
    assert (waiting.status_code, waiting.json()["detail"]) == (409, "LIVE_BOOK_NOT_FLAT")
    assert status("other-strat") == "candidate"
    assert account().live_step_started_at is None


def test_live_agents_fit_inside_the_step(client, monkeypatch):
    desk, agent = go_live(client, monkeypatch)
    big = trader(client, capital="150", name="Too big")
    refused = switch(client, big, "LIVE")
    assert (refused.status_code, refused.json()["detail"]) == (
        422,
        "Capital is above the current live step",
    )
    small = trader(client, capital="1", name="One more")
    crowded = switch(client, small, "LIVE")
    assert crowded.status_code == 422
    assert agent_mode(small) == agent_mode(big) == "SIMULATION"
    wrong = client.post(
        f"/api/agents/{small['id']}/mode", json={"mode": "LIVE", "confirm": "ENABLE_PAPER"}
    )
    assert wrong.status_code == 422
    mark(client, "100")
    created = client.post(
        "/api/agents",
        json={"name": "Born", "strategy_id": STRATEGY, "capital": "10", "symbol": "BTC/USDT"},
    )
    assert created.json()["mode"] == "SIMULATION"
