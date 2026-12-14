import json
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text

os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://atlas:atlas_local@localhost:5432/atlas_test"
)
os.environ["ENVIRONMENT"] = "test"
os.environ.setdefault("ENCRYPTION_KEY", Fernet.generate_key().decode())
os.environ["MAIL_DIR"] = str(Path("var/test-mail").resolve())
from app.config import Settings  # noqa: E402

# A developer's backend/.env may hold a real LLM key and flags; tests must never see them.
Settings.model_config["env_file"] = None
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services.trading import seed  # noqa: E402

PASSWORD = "Strong-local-passphrase-42"
ANSWERS = {
    "country": "BR",
    "experience": 3,
    "knowledge": 3,
    "tolerance": 3,
    "loss_capacity": 3,
    "horizon": 3,
    "liquidity_need": 1,
    "capital": "10000",
    "objective": "growth",
    "leverage_experience": 0,
    "derivatives_knowledge": 0,
    "preference": "trend",
}


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    if not engine.url.database or not engine.url.database.endswith("_test"):
        raise RuntimeError("Tests require a dedicated database ending in _test")
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(autouse=True)
def clean_database(migrated_database):
    with engine.begin() as connection:
        names = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
        connection.execute(text(f"TRUNCATE TABLE {names} CASCADE"))
    directory = Path(os.environ["MAIL_DIR"])
    directory.mkdir(parents=True, exist_ok=True)
    for path in directory.glob("*.json"):
        path.unlink()
    with SessionLocal() as db:
        seed(db)


@pytest.fixture(autouse=True)
def paper_desk(monkeypatch):
    """No test opens a real exchange connection; the paper worker runs with no waiting."""
    from app.adapters.ccxt_broker import CcxtBroker
    from app.config import settings
    from app.services import broker_access
    from app.workers import execution

    def offline(self):
        raise AssertionError("Tests must not connect to a real exchange")

    monkeypatch.setattr(CcxtBroker, "_connect", offline)
    monkeypatch.setattr(settings(), "paper_poll_seconds", 0)
    monkeypatch.setattr(settings(), "reconcile_interval_seconds", 0)
    broker_access.reset()
    execution.reset()


@pytest.fixture
def client():
    with TestClient(app) as client:
        yield client


def mail_token(email: str, purpose: str) -> str:
    for path in Path(os.environ["MAIL_DIR"]).glob("*.json"):
        mail = json.loads(path.read_text())
        if mail["to"] == email and mail["purpose"] == purpose:
            return mail["token"]
    raise AssertionError("Expected local mail")


def signup(client, email="trader@example.com", verify=True):
    assert (
        client.post(
            "/api/auth/register", json={"email": email, "password": PASSWORD, "name": "Test trader"}
        ).status_code
        == 201
    )
    if verify:
        assert (
            client.post("/api/auth/verify", json={"token": mail_token(email, "verify")}).status_code
            == 200
        )
    assert (
        client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code
        == 200
    )
    session = client.get("/api/auth/session").json()
    client.headers["X-CSRF-Token"] = session["csrf_token"]
    return session


def agent_ready(client, name="Trend fixture", capital="5000"):
    assert client.put("/api/profile", json=ANSWERS).status_code == 200
    response = client.post(
        "/api/agents", json={"name": name, "strategy_id": "synthetic-trend-v1", "capital": capital}
    )
    assert response.status_code == 201, response.text
    agent = response.json()
    for state in ["READY", "MONITORING"]:
        assert (
            client.post(f"/api/agents/{agent['id']}/state", json={"state": state}).status_code
            == 200
        )
    return agent
