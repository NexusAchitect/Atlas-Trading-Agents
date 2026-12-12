from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.approval import DEFAULT_POLICY
from app.models import Experiment
from app.services.research import cycle


def run_queued(db: Session) -> int:
    rows = list(db.scalars(select(Experiment).where(Experiment.status == "queued")))
    done = 0
    for row in rows:
        cycle(
            db,
            row.tenant_id,
            row.hypothesis,
            row.code,
            row.params.get("bars", []),
            row.params,
            row.change_note,
            DEFAULT_POLICY,
        )
        done += 1
    return done
