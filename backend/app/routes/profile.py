from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.domain.suitability import assess
from app.models import Agent, Profile, User
from app.schemas import ProfileInput
from app.schemas.views import View
from app.services.audit import audit
from app.services.security import current_user, verified_user
from app.services.trading import lock_account

router = APIRouter(tags=["Profile"])


class SuitabilityView(View):
    tolerance_score: int
    capacity_score: int
    effective_score: int
    region: str
    policy_version: str
    eligible: bool
    modalities: list[str]
    assets: list[str]
    modes: list[str]
    reasons: list[str]
    notice: str


class ProfileView(View):
    answers: dict
    result: SuitabilityView


@router.put("/profile", response_model=SuitabilityView)
def put_profile(
    body: ProfileInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    lock_account(db, user.tenant_id)
    result = assess(body)
    profile = db.scalar(select(Profile).where(Profile.tenant_id == user.tenant_id))
    if profile is None:
        profile = Profile(tenant_id=user.tenant_id)
        db.add(profile)
    profile.country, profile.answers = body.country, body.model_dump(mode="json")
    for key in ("tolerance_score", "capacity_score", "effective_score"):
        setattr(profile, key, result[key])
    if not result["eligible"]:
        for agent in db.scalars(
            select(Agent).where(Agent.tenant_id == user.tenant_id, Agent.state == "MONITORING")
        ):
            agent.state = "SUSPENDED"
    audit(
        db,
        user.tenant_id,
        user.id,
        "profile.updated",
        {"policy": result["policy_version"], "eligible": result["eligible"]},
    )
    return result


@router.get("/profile", response_model=ProfileView | None)
def get_profile(user: User = Depends(current_user), db: Session = Depends(get_db)):
    profile = db.scalar(select(Profile).where(Profile.tenant_id == user.tenant_id))
    return (
        {"answers": profile.answers, "result": assess(ProfileInput(**profile.answers))}
        if profile
        else None
    )
