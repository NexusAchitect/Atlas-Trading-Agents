import hashlib
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Lesson

REPEAT_RULE = "Não repetir esta hipótese sem declarar o que muda"


def fingerprint(hypothesis: str) -> str:
    tokens = re.findall(r"[a-z0-9]+", hypothesis.casefold())
    return hashlib.sha256(" ".join(tokens).encode()).hexdigest()


def is_repeat(db: Session, tenant: str, hypothesis: str, change_note: str) -> bool:
    digest = fingerprint(hypothesis)
    existing = db.scalar(
        select(Lesson).where(
            Lesson.tenant_id == tenant,
            Lesson.hypothesis_hash == digest,
            Lesson.kind == "guidance",
        )
    )
    if existing is None:
        # Guidance written before hypothesis_hash kept the digest in rule.
        prior = db.scalar(
            select(Lesson).where(
                Lesson.tenant_id == tenant, Lesson.rule == digest, Lesson.kind == "guidance"
            )
        )
        return prior is not None and not change_note.strip()
    return not change_note.strip()


def relevant(db: Session, tenant: str, context: dict, text: str = "") -> list[Lesson]:
    rows = list(
        db.scalars(
            select(Lesson)
            .where(Lesson.tenant_id == tenant, Lesson.active.is_(True))
            .order_by(Lesson.created_at.desc())
        )
    )
    picked = []
    needle = text.casefold()
    for lesson in rows:
        stored = lesson.context or {}
        context_hit = all(
            stored.get(key) in (None, "", value) for key, value in context.items() if key in stored
        )
        text_hit = bool(needle) and needle in lesson.summary.casefold()
        if context_hit or text_hit or not stored:
            picked.append(lesson)
    return picked


def violated_locks(source: str, lessons: list[Lesson]) -> list[str]:
    reasons = []
    if "SELL" not in source and "stop" not in source.casefold():
        reasons.append("EXIT_REQUIRED")
    for lesson in lessons:
        if lesson.kind != "lock" or not lesson.active:
            continue
        if re.search(lesson.rule, source):
            reasons.append(lesson.summary or "LOCK")
    return reasons


def add_lesson(
    db: Session,
    tenant: str,
    kind: str,
    context: dict,
    summary: str,
    cause: str,
    rule: str,
    origin: str,
    evidence_id: str = "",
    hypothesis_hash: str = "",
) -> Lesson:
    lesson = Lesson(
        tenant_id=tenant,
        kind=kind,
        context=context,
        summary=summary,
        cause=cause,
        rule=rule,
        origin=origin,
        evidence_id=evidence_id,
        hypothesis_hash=hypothesis_hash,
    )
    db.add(lesson)
    return lesson
