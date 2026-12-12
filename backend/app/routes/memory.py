from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Lesson, User
from app.routes.serialize import record
from app.schemas import LessonInput, LessonUpdate
from app.schemas.views import LessonRow
from app.services.audit import audit
from app.services.memory import add_lesson
from app.services.security import current_user, verified_user

router = APIRouter(tags=["Memory"])


@router.get("/memory/lessons", response_model=list[LessonRow], response_model_exclude_unset=True)
def lessons(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Lesson).where(Lesson.tenant_id == user.tenant_id).order_by(Lesson.created_at.desc())
    )
    return [
        record(row, "id kind summary cause rule origin active context created_at") for row in rows
    ]


@router.post(
    "/memory/lessons", status_code=201, response_model=LessonRow, response_model_exclude_unset=True
)
def create_lesson(
    body: LessonInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    lesson = add_lesson(
        db,
        user.tenant_id,
        body.kind,
        body.context,
        body.summary,
        body.cause,
        body.rule,
        body.origin,
    )
    db.flush()
    audit(
        db, user.tenant_id, user.id, "lesson.created", {"lesson_id": lesson.id, "kind": lesson.kind}
    )
    return record(lesson, "id kind summary cause rule origin active")


@router.put(
    "/memory/lessons/{lesson_id}", response_model=LessonRow, response_model_exclude_unset=True
)
def update_lesson(
    lesson_id: str,
    body: LessonUpdate,
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
):
    lesson = db.scalar(
        select(Lesson).where(Lesson.id == lesson_id, Lesson.tenant_id == user.tenant_id)
    )
    if lesson is None:
        raise HTTPException(404, "Lesson not found")
    for field in ("active", "kind", "summary", "cause", "rule", "context"):
        if field in body.model_fields_set:
            setattr(lesson, field, getattr(body, field))
    audit(
        db,
        user.tenant_id,
        user.id,
        "lesson.updated",
        {"lesson_id": lesson.id, "active": lesson.active, "kind": lesson.kind},
    )
    return {"id": lesson.id, "active": lesson.active, "kind": lesson.kind}
