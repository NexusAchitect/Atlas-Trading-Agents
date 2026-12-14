from datetime import datetime
from typing import Literal, NoReturn

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import InvestorSuitability, User, now
from app.schemas.common import Contract
from app.schemas.views import View
from app.services.audit import audit
from app.services.profile_questionnaire import PROFILE_TEXT, Outcome, column, evaluate
from app.services.security import current_user, verified_user

router = APIRouter(tags=["Profile"])

Choice = Literal["A", "B", "C", "D", "E"]
_KEYS = {str(number) for number in range(1, 16)}
_UNCLASSIFIED = "Questionário incompleto ou inválido não classifica"


class QuestionnaireInput(Contract):
    answers: dict[str, Choice] = Field(min_length=15, max_length=15)


class FiredView(View):
    code: str
    message: str


class IllustrationView(View):
    instrument: str
    fit: Literal["compativel", "analise", "incompativel"]


class QuestionnaireView(View):
    score: int
    raw_profile: str
    final_profile: str
    raw_text: str
    final_text: str
    locks: list[FiredView]
    contradictions: list[FiredView]
    illustrative: list[IllustrationView]
    completed_at: datetime


def _reject() -> NoReturn:
    raise HTTPException(422, _UNCLASSIFIED)


def _save(
    db: Session, user: User, answers: dict[str, str], outcome: Outcome
) -> InvestorSuitability:
    if outcome.score is None or outcome.raw_profile is None or outcome.final_profile is None:
        _reject()
    row = db.scalar(select(InvestorSuitability).where(InvestorSuitability.user_id == user.id))
    if row is None:
        row = InvestorSuitability(user_id=user.id, tenant_id=user.tenant_id)
        db.add(row)
    row.answers = answers
    row.score = outcome.score
    row.raw_profile = outcome.raw_profile
    row.final_profile = outcome.final_profile
    row.locks = [{"code": item.code, "message": item.message} for item in outcome.locks]
    row.contradictions = [
        {"code": item.code, "message": item.message} for item in outcome.contradictions
    ]
    row.completed_at = now()
    audit(
        db,
        user.tenant_id,
        user.id,
        "profile.questionnaire.completed",
        {
            "score": outcome.score,
            "raw_profile": outcome.raw_profile,
            "final_profile": outcome.final_profile,
            "locks": [item.code for item in outcome.locks],
            "contradictions": [item.code for item in outcome.contradictions],
        },
    )
    return row


def _view(row: InvestorSuitability) -> dict:
    return {
        "score": row.score,
        "raw_profile": row.raw_profile,
        "final_profile": row.final_profile,
        "raw_text": PROFILE_TEXT[row.raw_profile],
        "final_text": PROFILE_TEXT[row.final_profile],
        "locks": row.locks,
        "contradictions": row.contradictions,
        "illustrative": [
            {"instrument": item.instrument, "fit": item.fit} for item in column(row.final_profile)
        ],
        "completed_at": row.completed_at,
    }


@router.get("/profile/questionnaire", response_model=QuestionnaireView | None)
def get_questionnaire(user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(InvestorSuitability).where(InvestorSuitability.user_id == user.id))
    return _view(row) if row else None


@router.post("/profile/questionnaire", response_model=QuestionnaireView)
def post_questionnaire(
    body: QuestionnaireInput,
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
):
    if set(body.answers) != _KEYS:
        _reject()
    outcome = evaluate(body.answers)
    if not outcome.classified:
        _reject()
    return _view(_save(db, user, dict(body.answers), outcome))
