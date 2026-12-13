from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Approval, Experiment, StrategyVersion, User
from app.schemas import ApprovalInput
from app.schemas.capital import StepDecisionInput, StepDecisionView
from app.schemas.views import ApprovalView
from app.services.alerts import notify
from app.services.audit import audit
from app.services.capital import decide_step, open_first_step, slot_blockers
from app.services.capital_retreat import retreat
from app.services.capital_steps import cap
from app.services.capital_view import proposal_view
from app.services.lifecycle import live_blockers, paper_facts
from app.services.live_gate import baseline_missing
from app.services.risk_gate import lock_account
from app.services.security import verified_user

router = APIRouter(tags=["Approvals"])


@router.post("/approvals", response_model=ApprovalView)
def approve(
    body: ApprovalInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    """A person's decision about real money for one strategy. APPROVE_LIVE opens the first
    step; REJECT_LIVE on a strategy that is live takes the real money back at once."""
    version = db.get(StrategyVersion, body.strategy_id)
    if version is None:
        raise HTTPException(404, "Strategy not found")
    account = lock_account(db, user.tenant_id)
    if body.confirm == "APPROVE_LIVE":
        blockers = [
            item
            for item in live_blockers(db, user.tenant_id, version.id)
            if item != "HUMAN_APPROVAL"
        ]
        if baseline_missing(db, version.id):
            blockers.append("NO_BASELINE")
        blockers += slot_blockers(db, user.tenant_id, version.id)
        if blockers:
            raise HTTPException(409, ",".join(blockers))
    else:
        retreat(db, account, version.id, "REJECT_LIVE", actor=user.id)
    db.add(
        Approval(
            tenant_id=user.tenant_id,
            strategy_id=version.id,
            actor_id=user.id,
            decision=body.confirm,
            status="CONFIRMED",
        )
    )
    if body.confirm == "APPROVE_LIVE":
        version.status = "live_min"
        open_first_step(db, account, version.id, user.id)
    experiment = db.scalar(
        select(Experiment)
        .where(Experiment.tenant_id == user.tenant_id, Experiment.strategy_id == version.id)
        .order_by(Experiment.created_at.desc())
    )
    audit(
        db,
        user.tenant_id,
        user.id,
        "strategy.approval",
        {
            "strategy_id": version.id,
            "decision": body.confirm,
            "experiment": None if experiment is None else experiment.result,
        },
    )
    notify(f"Approval {body.confirm} for {version.id}")
    return {
        "strategy_id": version.id,
        "status": version.status,
        "experiment": _experiment_evidence(experiment),
        "paper": paper_facts(db, user.tenant_id, version.id),
    }


@router.post("/approvals/{approval_id}/decision", response_model=StepDecisionView)
def decide(
    approval_id: str,
    body: StepDecisionInput,
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
):
    """The owner's answer to a step proposal. Only APPROVE_STEP raises the cap."""
    account = lock_account(db, user.tenant_id)
    proposal = decide_step(db, account, approval_id, body.confirm, user.id)
    version = db.get(StrategyVersion, proposal.strategy_id)
    return {
        "proposal": proposal_view(proposal),
        "step": account.live_step,
        "cap": str(cap(account.live_step)),
        "strategy_status": version.status if version is not None else "",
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
