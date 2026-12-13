"""Taking real money away from a strategy. Never needs a person and never talks to a broker."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account, Agent, Approval, Order, StrategyVersion, now
from app.services.alerts import notify_mode
from app.services.audit import audit
from app.services.lifecycle import LIVE_STATES, live_approval
from app.services.memory import add_lesson

CAUSES = {
    "DRAWDOWN": "drawdown do degrau acima do limite",
    "DRIFT": "retorno real fora da faixa do backtest",
    "STRATEGY_STATUS": "a estratégia deixou de estar apta a operar capital real",
    "REJECT_LIVE": "aprovação retirada pelo responsável",
}


def retreat(
    db: Session,
    account: Account,
    strategy_id: str,
    cause: str,
    facts: dict | None = None,
    actor: str = "worker",
) -> bool:
    """Close real money for the strategy: the step returns to zero, the approval is revoked,
    its LIVE agents go back to PAPER, the strategy to `paper`, and orders that never left are
    cancelled. Orders already at the broker are withdrawn by the order follow-up, because the
    approval is gone. Real positions stay in the real book; stop, target and max-hold exits
    keep acting on them."""
    tenant = account.tenant_id
    approval = live_approval(db, tenant, strategy_id)
    version = db.get(StrategyVersion, strategy_id)
    if approval is None and (version is None or version.status not in LIVE_STATES):
        return False
    moment = now()
    previous = account.live_step
    account.live_step = 0
    account.live_step_started_at = None
    if approval is not None:
        approval.status = "REVOKED"
        approval.decided_at = moment
        approval.decided_by = actor
    for proposal in db.scalars(
        select(Approval).where(
            Approval.tenant_id == tenant,
            Approval.strategy_id == strategy_id,
            Approval.decision == "APPROVE_STEP",
            Approval.status == "PENDING",
        )
    ):
        proposal.status = "VOID"
        proposal.decided_at = moment
        proposal.decided_by = actor
    if version is not None and version.status in LIVE_STATES:
        version.status = "paper"
    agents = list(
        db.scalars(
            select(Agent).where(
                Agent.tenant_id == tenant, Agent.strategy_id == strategy_id, Agent.mode == "LIVE"
            )
        )
    )
    for agent in agents:
        agent.mode = "PAPER"
    cancelled = 0
    for order in db.scalars(
        select(Order).where(
            Order.tenant_id == tenant,
            Order.mode == "LIVE",
            Order.state == "QUEUED",
            Order.submitted_at.is_(None),
            Order.purpose == "STRATEGY",
        )
    ):
        order.state = "CANCELLED"
        order.reasons = ["RETREAT"]
        cancelled += 1
    details = {key: str(value) for key, value in (facts or {}).items()}
    reason = CAUSES.get(cause, cause)
    summary = ", ".join(f"{key}={value}" for key, value in details.items())
    add_lesson(
        db,
        tenant,
        "guidance",
        {"strategy_id": strategy_id},
        "Capital real recuou para paper",
        f"recuo: {reason}" + (f" ({summary})" if summary else ""),
        "revalidate",
        "live",
        approval.id if approval is not None else "",
    )
    audit(
        db,
        tenant,
        actor,
        "capital.retreat",
        {
            "strategy_id": strategy_id,
            "cause": cause,
            "from_step": previous,
            "agents": [agent.id for agent in agents],
            "orders_cancelled": cancelled,
            **details,
        },
    )
    notify_mode(
        "LIVE",
        f"Strategy {strategy_id} retreated to PAPER: {cause}. Stop, target and max-hold exits "
        "stay active on the real positions",
    )
    return True
