import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.approval import DEFAULT_POLICY
from app.models import Experiment
from app.schemas import Proposal
from app.services.llm import complete
from app.services.memory import relevant
from app.services.reply import parse
from app.services.roles import GENERATOR

RETRY = (
    "\n\nYour previous reply was rejected: it was not that JSON object, or its code did not "
    "define on_bar. Reply again with only the JSON object."
)


class ProposalError(RuntimeError):
    pass


def _lessons(db: Session, tenant: str, context: dict) -> list[str]:
    lessons = sorted(
        relevant(db, tenant, context),
        key=lambda item: (item.kind != "lock", item.origin != "live"),
    )
    lines = []
    for item in lessons[:20]:
        line = f"- [{item.origin}/{item.kind}] {item.summary}: {item.cause}"
        if item.kind == "lock":
            line += f" (the code must not match the pattern {item.rule})"
        lines.append(line)
    return lines


def _tested(db: Session, tenant: str) -> list[str]:
    rows = db.scalars(
        select(Experiment)
        .where(Experiment.tenant_id == tenant, Experiment.code != "")
        .order_by(Experiment.created_at.desc())
        .limit(20)
    )
    lines = []
    for row in rows:
        reasons = ", ".join(str(item) for item in (row.result or {}).get("reasons", []))
        lines.append(f"- [{row.status}] {row.hypothesis[:300]} ({reasons or 'no reasons'})")
    return lines


def prompt(db: Session, tenant: str, context: dict) -> str:
    policy = DEFAULT_POLICY
    parts = [
        f"Market context: {json.dumps(context, default=str, sort_keys=True)}",
        f"Approval needs at least {policy.min_trades} closed trades in the last walk-forward "
        f"window, profit factor of {policy.min_profit_factor} or more, drawdown of at most "
        f"{policy.max_drawdown} and a positive result with doubled costs.",
        "Lessons from memory:",
        *(_lessons(db, tenant, context) or ["- none"]),
        "Hypotheses already tested:",
        *(_tested(db, tenant) or ["- none"]),
    ]
    return "\n".join(parts)


def propose(db: Session, tenant: str, context: dict, transport=None) -> Proposal:
    """Ask for one proposal and return it only if it validates. Every call is charged."""
    user = prompt(db, tenant, context)
    for attempt in range(2):
        text = complete(db, tenant, GENERATOR, user + RETRY if attempt else user, transport)
        try:
            return parse(text, Proposal)
        except ValueError:
            continue
    raise ProposalError("generator returned an invalid proposal")
