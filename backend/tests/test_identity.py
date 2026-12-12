import pyotp
from conftest import PASSWORD, agent_ready, mail_token, signup
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.main import app
from app.models import User


def test_verification_single_use_and_argon_hash(client):
    signup(client)
    assert (
        client.post(
            "/api/auth/verify", json={"token": mail_token("trader@example.com", "verify")}
        ).status_code
        == 400
    )
    assert client.get("/api/auth/session").json()["verified"] is True
    with SessionLocal() as db:
        user = db.scalar(select(User))
        assert PASSWORD not in user.password_hash
        assert user.password_hash.startswith("$argon2id$")


def test_unverified_user_cannot_trade(client):
    signup(client, verify=False)
    assert (
        client.post(
            "/api/agents",
            json={"name": "blocked", "capital": "5000", "strategy_id": "synthetic-trend-v1"},
        ).status_code
        == 403
    )


def test_wrong_password_csrf_and_origin(client):
    signup(client)
    assert (
        client.post(
            "/api/auth/login", json={"email": "trader@example.com", "password": "wrong"}
        ).status_code
        == 401
    )
    client.headers.pop("X-CSRF-Token")
    assert client.post("/api/auth/logout").status_code == 403
    assert (
        client.post(
            "/api/auth/login",
            headers={"Origin": "https://evil.example"},
            json={"email": "trader@example.com", "password": PASSWORD},
        ).status_code
        == 403
    )


def test_password_reset_revokes_sessions_and_token(client):
    signup(client)
    assert client.post("/api/auth/forgot", json={"email": "trader@example.com"}).status_code == 200
    body = {
        "token": mail_token("trader@example.com", "reset"),
        "password": "New-secure-passphrase-43",
    }
    assert client.post("/api/auth/reset", json=body).status_code == 200
    assert client.get("/api/auth/session").status_code == 401
    assert client.post("/api/auth/reset", json=body).status_code == 400
    assert (
        client.post(
            "/api/auth/login", json={"email": "trader@example.com", "password": PASSWORD}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/login", json={"email": "trader@example.com", "password": body["password"]}
        ).status_code
        == 200
    )


def test_mfa_encrypts_secret_and_rejects_replay(client, monkeypatch):
    from app.models import now
    from app.routes import identity as auth

    frozen = now()
    original_verify = pyotp.TOTP.verify
    monkeypatch.setattr(auth, "now", lambda: frozen)
    monkeypatch.setattr(
        pyotp.TOTP,
        "verify",
        lambda self, otp, valid_window=0: original_verify(
            self, otp, for_time=frozen, valid_window=valid_window
        ),
    )
    signup(client)
    secret = client.post("/api/auth/mfa/setup", json={"password": PASSWORD}).json()["secret"]
    with SessionLocal() as db:
        assert secret not in db.scalar(select(User)).mfa_secret
    otp = pyotp.TOTP(secret).at(frozen)
    assert client.post("/api/auth/mfa/confirm", json={"otp": otp}).status_code == 200
    assert client.get("/api/auth/session").status_code == 401
    assert (
        client.post(
            "/api/auth/login", json={"email": "trader@example.com", "password": PASSWORD}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "trader@example.com", "password": PASSWORD, "otp": otp},
        ).status_code
        == 401
    )
    with SessionLocal.begin() as db:
        db.scalar(select(User)).mfa_last_step -= 1
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "trader@example.com", "password": PASSWORD, "otp": otp},
        ).status_code
        == 200
    )


def test_recovery_code_disables_mfa(client, monkeypatch):
    from app.models import now
    from app.routes import identity as auth

    frozen = now()
    original_verify = pyotp.TOTP.verify
    monkeypatch.setattr(auth, "now", lambda: frozen)
    monkeypatch.setattr(
        pyotp.TOTP,
        "verify",
        lambda self, otp, valid_window=0: original_verify(
            self, otp, for_time=frozen, valid_window=valid_window
        ),
    )
    signup(client, "recover@example.com")
    secret = client.post("/api/auth/mfa/setup", json={"password": PASSWORD}).json()["secret"]
    otp = pyotp.TOTP(secret).at(frozen)
    confirmed = client.post("/api/auth/mfa/confirm", json={"otp": otp})
    assert confirmed.status_code == 200, confirmed.text
    code = confirmed.json()["recovery_codes"][0]
    recovered = client.post(
        "/api/auth/mfa/recover",
        json={"email": "recover@example.com", "password": PASSWORD, "code": code},
    )
    assert recovered.status_code == 200, recovered.text
    assert recovered.json()["mfa_enabled"] is False
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "recover@example.com"))
        assert user.mfa_enabled is False
        assert user.mfa_secret is None
    assert (
        client.post(
            "/api/auth/login", json={"email": "recover@example.com", "password": PASSWORD}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/auth/mfa/recover",
            json={"email": "recover@example.com", "password": PASSWORD, "code": code},
        ).status_code
        == 400
    )


def test_tenant_agents_sessions_dashboard_isolated(client):
    signup(client)
    agent = agent_ready(client)
    session_id = client.get("/api/auth/sessions").json()[0]["id"]
    with TestClient(app) as other:
        signup(other, "other@example.com")
        assert other.get("/api/agents").json() == []
        assert other.get("/api/dashboard").json()["positions"] == []
        assert (
            other.post(f"/api/agents/{agent['id']}/state", json={"state": "PAUSED"}).status_code
            == 404
        )
        assert (
            other.post(
                "/api/orders",
                json={
                    "agent_id": agent["id"],
                    "quantity": "1",
                    "idempotency_key": "tenant-isolation",
                },
            ).status_code
            == 404
        )
        assert other.delete(f"/api/auth/sessions/{session_id}").status_code == 204
    assert client.get("/api/auth/session").status_code == 200


def test_rate_limit_counts_failed_requests(client):
    for _ in range(10):
        assert (
            client.post(
                "/api/auth/login", json={"email": "missing@example.com", "password": "bad"}
            ).status_code
            == 401
        )
    assert (
        client.post(
            "/api/auth/login", json={"email": "missing@example.com", "password": "bad"}
        ).status_code
        == 429
    )


def test_authentication_and_contract(client):
    assert client.get("/api/dashboard").status_code == 401
    assert (
        client.post(
            "/api/auth/register", json={"email": "bad", "password": "short", "name": "x"}
        ).status_code
        == 422
    )
    assert client.get("/api/health").json()["live_enabled"] is False
    assert "/api/orders" in client.get("/api/openapi.json").json()["paths"]
