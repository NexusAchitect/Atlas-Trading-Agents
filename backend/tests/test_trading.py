from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from conftest import ANSWERS, agent_ready, signup
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.db import SessionLocal
from app.main import app
from app.models import AuditEvent, Execution, Order, Organization, RiskDecision, StrategyVersion
from app.services import risk_gate as trading
from app.services.audit import verify_chain
from app.services.trading import process_order
from app.worker import tick


def place(client, agent, key="order-key-123", quantity="2"):
    return client.post(
        "/api/orders", json={"agent_id": agent["id"], "quantity": quantity, "idempotency_key": key}
    )


def test_full_order_lifecycle_exact(client):
    signup(client)
    agent = agent_ready(client)
    assert place(client, agent).json()["state"] == "QUEUED"
    assert tick() == 1
    d = client.get("/api/dashboard").json()
    assert d["orders"][0]["state"] == "FILLED"
    assert Decimal(d["account"]["cash"]) == Decimal("99800")
    assert Decimal(d["positions"][0]["quantity"]) == Decimal("2")
    assert Decimal(d["equity"]) == Decimal("100000")
    assert tick() == 0
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Execution)) == 1
        assert db.scalar(select(func.count()).select_from(RiskDecision)) == 2
    assert client.get("/api/audit").json()["verified"] is True


def test_idempotency_same_key_changed_payload(client):
    signup(client)
    agent = agent_ready(client)
    first = place(client, agent).json()
    assert place(client, agent).json()["id"] == first["id"]
    assert place(client, agent, quantity="3").status_code == 409
    tick()
    assert place(client, agent).json()["state"] == "FILLED"


def test_concurrent_orders_reserve_capital(client):
    signup(client)
    agent = agent_ready(client, capital="500")
    cookie, csrf = client.cookies.get("atlas_session"), client.headers["X-CSRF-Token"]

    def submit(i):
        with TestClient(app) as other:
            other.cookies.set("atlas_session", cookie, path="/api")
            other.headers["X-CSRF-Token"] = csrf
            return place(other, agent, key=f"concurrent-{i}", quantity="3").json()

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(submit, range(4)))
    assert sum(r.get("state") == "QUEUED" for r in results) == 1
    assert sum("AGENT_CAPITAL" in r.get("reasons", []) for r in results) == 3
    tick()
    assert Decimal(client.get("/api/dashboard").json()["exposure"]) == Decimal(300)


def test_shared_account_aggregate_exposure(client):
    signup(client)
    a, b = agent_ready(client, name="First"), agent_ready(client, name="Second")
    client.put("/api/risk/policy", json={"max_order": "500", "max_exposure": "500"})
    assert place(client, a, key="first-agent", quantity="3").json()["state"] == "QUEUED"
    assert (
        "ACCOUNT_EXPOSURE" in place(client, b, key="second-agent", quantity="3").json()["reasons"]
    )


def test_kill_cancels_queue_preserves_positions(client):
    signup(client)
    agent = agent_ready(client)
    place(client, agent)
    tick()
    place(client, agent, key="queued-next")
    assert (
        client.post(
            "/api/risk/kill", json={"confirm": "SUSPEND_NEW_ORDERS", "cancel_pending": True}
        ).json()["positions_closed"]
        is False
    )
    assert tick() == 0
    d = client.get("/api/dashboard").json()
    assert d["account"]["killed"] is True
    assert len(d["positions"]) == 1
    assert any(o["state"] == "CANCELLED" for o in d["orders"])
    assert "KILL_SWITCH" in place(client, agent, key="blocked-new").json()["reasons"]


def test_dispatch_rechecks_strategy_suspension(client):
    signup(client)
    agent = agent_ready(client)
    place(client, agent)
    with SessionLocal.begin() as db:
        db.get(StrategyVersion, "synthetic-trend-v1").status = "SUSPENDED"
    assert tick() == 1
    assert client.get("/api/dashboard").json()["orders"][0]["state"] == "REJECTED"
    assert client.get("/api/dashboard").json()["positions"] == []


def test_risk_failure_blocks_dispatch_restart_recovers(client, monkeypatch):
    signup(client)
    agent = agent_ready(client)
    order = place(client, agent).json()
    with monkeypatch.context() as patch:

        def unavailable(_):
            raise RuntimeError("Risk unavailable")

        patch.setattr(trading, "evaluate", unavailable)
        with pytest.raises(RuntimeError, match="Risk unavailable"):
            tick()
    assert client.get("/api/dashboard").json()["orders"][0]["state"] == "QUEUED"
    assert tick() == 1
    with SessionLocal.begin() as db:
        stored = db.get(Order, order["id"])
        assert process_order(db, stored.id, stored.tenant_id) is False
    assert Decimal(client.get("/api/dashboard").json()["account"]["cash"]) == Decimal("99800")


def test_submission_risk_failure_rolls_back(client, monkeypatch):
    signup(client)
    agent = agent_ready(client)

    def unavailable(_):
        raise RuntimeError("Risk unavailable")

    monkeypatch.setattr(trading, "evaluate", unavailable)
    with TestClient(app, raise_server_exceptions=False) as browser:
        browser.cookies.update(client.cookies)
        browser.headers["X-CSRF-Token"] = client.headers["X-CSRF-Token"]
        assert place(browser, agent).status_code == 500
    assert client.get("/api/dashboard").json()["orders"] == []


def test_ineligible_profile_suspends_and_blocks_queue(client):
    signup(client)
    agent = agent_ready(client)
    place(client, agent)
    assert (
        client.put("/api/profile", json={**ANSWERS, "loss_capacity": 0}).json()["eligible"] is False
    )
    assert client.get("/api/agents").json()[0]["state"] == "SUSPENDED"
    tick()
    assert client.get("/api/dashboard").json()["orders"][0]["state"] == "REJECTED"


def test_invalid_transitions_archival_with_positions(client):
    signup(client)
    agent = agent_ready(client)
    assert (
        client.post(f"/api/agents/{agent['id']}/state", json={"state": "READY"}).status_code == 409
    )
    place(client, agent)
    tick()
    client.post(f"/api/agents/{agent['id']}/state", json={"state": "PAUSED"})
    assert (
        client.post(f"/api/agents/{agent['id']}/state", json={"state": "ARCHIVED"}).status_code
        == 409
    )


@pytest.mark.parametrize("mode", ["PAPER", "LIVE"])
def test_external_modes_cannot_enable(client, mode):
    signup(client)
    assert (
        client.post(
            "/api/agents",
            json={
                "name": "Blocked mode",
                "capital": "1",
                "strategy_id": "synthetic-trend-v1",
                "mode": mode,
            },
        ).status_code
        == 422
    )


@pytest.mark.parametrize("quantity", ["0", "-1", "NaN", "Infinity", "0.000000001"])
def test_invalid_quantity(client, quantity):
    signup(client)
    agent = agent_ready(client)
    assert place(client, agent, quantity=quantity).status_code == 422


def test_audit_detects_changes_missing_tail(client):
    signup(client)
    with SessionLocal() as db:
        events = list(db.scalars(select(AuditEvent).order_by(AuditEvent.sequence)))
        org = db.scalar(select(Organization))
        assert verify_chain(events, org.audit_head, org.audit_sequence)
        assert not verify_chain(events[:-1], org.audit_head, org.audit_sequence)
        events[0].payload = {"tampered": True}
        assert not verify_chain(events, org.audit_head, org.audit_sequence)


def test_database_rejects_audit_and_strategy_rewrites(client):
    signup(client)
    for statement in [
        "UPDATE audit_events SET kind = 'tampered'",
        "DELETE FROM audit_events",
        "UPDATE strategy_versions SET code_hash = 'tampered'",
    ]:
        with pytest.raises(DBAPIError), SessionLocal.begin() as db:
            db.execute(text(statement))
