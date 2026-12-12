from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Approval, Experiment, StrategyVersion, User
from app.schemas import ApprovalInput
from app.schemas.views import ApprovalView
from app.services.alerts import notify
from app.services.audit import audit
from app.services.lifecycle import live_blockers, paper_facts
from app.services.security import verified_user

router = APIRouter(tags=["Approvals"])


@router.post("/approvals", response_model=ApprovalView)
def approve(
    body: ApprovalInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    version = db.get(StrategyVersion, body.strategy_id)
    if version is None:
        raise HTTPException(404, "Strategy not found")
    decision = Approval(
        tenant_id=user.tenant_id,
        strategy_id=version.id,
        actor_id=user.id,
        decision=body.confirm,
    )
    db.add(decision)
    if body.confirm == "APPROVE_LIVE":
        blockers = [
            item
            for item in live_blockers(db, user.tenant_id, version.id)
            if item != "HUMAN_APPROVAL"
        ]
        if blockers:
            raise HTTPException(409, ",".join(blockers))
        version.status = "live_min"
    experiment = db.scalar(
        select(Experiment)
        .where(Experiment.tenant_id == user.tenant_id, Experiment.status == "robust")
        .order_by(Experiment.created_at.desc())
    )
    audit(
        db,
        user.tenant_id,
        user.id,
        "strategy.approval",
        {"decision": body.confirm, "experiment": None if experiment is None else experiment.result},
    )
    notify(f"Approval {body.confirm} for {version.id}")
    return {
        "strategy_id": version.id,
        "status": version.status,
        "experiment": _experiment_evidence(experiment),
        "paper": paper_facts(db, user.tenant_id, version.id),
    }


def _experiment_evidence(experiment: Experiment | None) -> dict | None:
    if experiment is None:
        return None
    result = experiment.result if isinstance(experiment.result, dict) else {}
    raw_reasons = result.get("reasons")
    reasons = [str(item) for item in raw_reasons] if isinstance(raw_reasons, list) else []
    return {
        "status": experiment.status,
        "equity": None if result.get("equity") is None else str(result["equity"]),
        "drawdown": None if result.get("drawdown") is None else str(result["drawdown"]),
        "reasons": reasons,
    }
