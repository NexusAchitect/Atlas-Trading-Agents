import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.db import SessionLocal, engine
from app.models import Organization
from app.services.memory import REPEAT_RULE, fingerprint, is_repeat

HYPOTHESIS = "Buying the low bar of a two-bar range and selling the high bar beats costs"
HEX_RULE = re.compile(r"^[0-9a-fA-F]{64}$")


def _ids() -> tuple[str, str]:
    source = Path("migrations/versions/a1b2c3d4e5f6_lesson_hypothesis_hash.py").read_text()
    revision = re.search(r'^revision = "(.+)"', source, re.M).group(1)
    previous = re.search(r'^down_revision = "(.+)"', source, re.M).group(1)
    return revision, previous


def _insert(connection, tenant: str, kind: str, rule: str) -> str:
    lesson_id = str(uuid.uuid4())
    connection.execute(
        text(
            """
            INSERT INTO lessons (
                id, tenant_id, kind, context, summary, cause, rule,
                evidence_id, active, origin, created_at
            ) VALUES (
                :id, :tenant, :kind, CAST(:context AS json), :summary, :cause, :rule,
                '', true, 'backtest', :created
            )
            """
        ),
        {
            "id": lesson_id,
            "tenant": tenant,
            "kind": kind,
            "context": "{}",
            "summary": kind,
            "cause": "antes da coluna",
            "rule": rule,
            "created": datetime.now(UTC),
        },
    )
    return lesson_id


def _rules(connection) -> dict[str, str]:
    rows = connection.execute(text("SELECT id, rule FROM lessons")).all()
    return {row.id: row.rule for row in rows}


def test_migration_moves_a_guidance_hash_and_downgrade_puts_it_back():
    digest = fingerprint(HYPOTHESIS)
    upper = "AB" * 32
    lock_rule = "cd" * 32
    plain = "g" * 64
    assert HEX_RULE.fullmatch(digest)
    assert HEX_RULE.fullmatch(upper)
    assert HEX_RULE.fullmatch(lock_rule)
    assert HEX_RULE.fullmatch(plain) is None
    revision, previous = _ids()
    config = Config("alembic.ini")
    with SessionLocal.begin() as db:
        org = Organization(name="Memoria")
        db.add(org)
        db.flush()
        tenant = org.id
    command.downgrade(config, previous)
    try:
        with engine.begin() as connection:
            guidance = _insert(connection, tenant, "guidance", digest)
            upper_id = _insert(connection, tenant, "guidance", upper)
            lock_id = _insert(connection, tenant, "lock", lock_rule)
            plain_id = _insert(connection, tenant, "guidance", plain)
        command.upgrade(config, revision)
        engine.dispose()
        with engine.connect() as connection:
            rules = _rules(connection)
            hashes = dict(connection.execute(text("SELECT id, hypothesis_hash FROM lessons")).all())
        assert rules[guidance] == REPEAT_RULE
        assert hashes[guidance] == digest
        assert rules[upper_id] == REPEAT_RULE
        assert hashes[upper_id] == upper
        assert rules[lock_id] == lock_rule
        assert hashes[lock_id] == ""
        assert rules[plain_id] == plain
        assert hashes[plain_id] == ""
        with SessionLocal() as db:
            assert is_repeat(db, tenant, HYPOTHESIS, "")
            assert not is_repeat(db, tenant, HYPOTHESIS, "o que muda agora")
        command.downgrade(config, previous)
        engine.dispose()
        with engine.connect() as connection:
            columns = connection.execute(
                text(
                    """
                    SELECT column_name FROM information_schema.columns
                    WHERE table_name = 'lessons' AND column_name = 'hypothesis_hash'
                    """
                )
            ).first()
            rules = _rules(connection)
        assert columns is None
        assert rules[guidance] == digest
        assert rules[upper_id] == upper
        assert rules[lock_id] == lock_rule
        assert rules[plain_id] == plain
    finally:
        command.upgrade(config, "head")
        engine.dispose()
