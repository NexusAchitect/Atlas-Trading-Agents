"""What the screens read about real capital, assembled from the same functions that decide."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Account, Agent, Approval, Position, StrategyVersion
from app.services.capital import earned, pending_proposal, slot_blockers
from app.services.capital_steps import LADDER, MAX_DRAWDOWN, MIN_DAYS, MIN_TRADES, cap, step_metrics
from app.services.lifecycle import live_approval, live_blockers, live_strategies
from app.services.live_gate import baseline_missing, live_open, step_room


def proposal_view(proposal: Approval) -> dict:
    return {
        "id": proposal.id,
        "strategy_id": proposal.strategy_id,
        "status": proposal.status,
        "step": proposal.step,
        "evidence": proposal.evidence or {},
        "created_at": proposal.created_at,
        "decided_at": proposal.decided_at,
    }


def approval_blockers(db: Session, tenant: str, strategy_id: str) -> list[str]:
    """Exactly what POST /approvals checks before accepting APPROVE_LIVE."""
    blockers = [item for item in live_blockers(db, tenant, strategy_id) if item != "HUMAN_APPROVAL"]
    if baseline_missing(db, strategy_id):
        blockers.append("NO_BASELINE")
    return blockers + slot_blockers(db, tenant, strategy_id)


def strategy_gates(db: Session, account: Account) -> list[dict]:
    tenant = account.tenant_id
    agents = list(
        db.execute(
            select(Agent.strategy_id, Agent.mode).where(
                Agent.tenant_id == tenant, Agent.state != "ARCHIVED"
            )
        )
    )
    ids = sorted({strategy_id for strategy_id, _mode in agents} | set(live_strategies(db, tenant)))
    rows = []
    for strategy_id in ids:
        version = db.get(StrategyVersion, strategy_id)
        if version is None or version.status == "SIMULATION_ONLY":
            continue
        approved = live_approval(db, tenant, strategy_id) is not None
        rows.append(
            {
                "strategy_id": strategy_id,
                "name": version.name,
                "status": version.status,
                "approved": approved,
                "live_agents": sum(
                    1 for item, mode in agents if item == strategy_id and mode == "LIVE"
                ),
                "approval_blockers": approval_blockers(db, tenant, strategy_id),
                "send_blockers": live_open(db, account, strategy_id),
            }
        )
    return rows


def capital_view(db: Session, account: Account) -> dict:
    tenant = account.tenant_id
    metrics = step_metrics(db, account)
    holders = live_strategies(db, tenant)
    proposal = pending_proposal(db, tenant)
    positions = db.scalars(
        select(Position)
        .where(Position.tenant_id == tenant, Position.mode == "LIVE", Position.quantity > 0)
        .order_by(Position.symbol, Position.id)
    )
    return {
        "live_enabled": settings().live_trading_enabled,
        "killed": account.killed,
        "ladder": [str(item) for item in LADDER],
        "step": account.live_step,
        "cap": str(cap(account.live_step)),
        "room": str(step_room(db, account)),
        "live_cash": str(account.live_cash),
        "started_at": account.live_step_started_at,
        "strategy_id": holders[0] if holders else None,
        "progress": {
            "closed_trades": metrics.closed_trades,
            "min_trades": MIN_TRADES,
            "days": metrics.days,
            "min_days": MIN_DAYS,
            "pnl": str(metrics.pnl),
            "unrealized": str(metrics.unrealized),
            "drawdown": str(metrics.drawdown),
            "max_drawdown": str(MAX_DRAWDOWN),
            "missing": earned(metrics),
        },
        "proposal": proposal_view(proposal) if proposal is not None else None,
        "strategies": strategy_gates(db, account),
        "positions": [
            {
                "id": item.id,
                "agent_id": item.agent_id,
                "symbol": item.symbol,
                "quantity": item.quantity,
                "cost": item.cost,
            }
            for item in positions
        ],
    }
