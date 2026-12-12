from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.domain.approval import DEFAULT_POLICY
from app.models import Candle, Experiment, Instrument, StrategyVersion, User
from app.routes.serialize import record
from app.schemas import ResearchInput
from app.schemas.views import DriftView, ExperimentView, PreviewView
from app.services.alerts import notify
from app.services.audit import audit
from app.services.lifecycle import drift_band, drifted
from app.services.memory import add_lesson
from app.services.research import cycle
from app.services.security import current_user, verified_user
from app.services.signals import intents_for
from app.services.trading import owned_agent, strategy_source

router = APIRouter(tags=["Research"])


def money(value) -> Decimal:
    return Decimal(str(value or "0"))


@router.post("/research/run", response_model=ExperimentView, response_model_exclude_unset=True)
def run_research(
    body: ResearchInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    symbol = str(body.context.get("symbol", "BTC/USDT"))
    candles = list(
        db.scalars(
            select(Candle)
            .join(Instrument, Instrument.id == Candle.instrument_id)
            .where(Instrument.symbol == symbol, Candle.complete.is_(True))
            .order_by(Candle.open_time)
        )
    )
    if len(candles) < 12:
        raise HTTPException(422, "Not enough complete candles")
    bars = [
        {"close": str(row.close), "open": str(row.open), "high": str(row.high), "low": str(row.low)}
        for row in candles
    ]
    hypothesis = body.hypothesis or "Moving average crosses on completed bars"
    code = body.code or strategy_source()
    experiment = cycle(
        db,
        user.tenant_id,
        hypothesis,
        code,
        bars,
        body.context,
        body.change_note,
        DEFAULT_POLICY,
    )
    audit(db, user.tenant_id, user.id, "research.cycle", {"status": experiment.status})
    return {"id": experiment.id, "status": experiment.status, "result": experiment.result}


@router.get(
    "/research/experiments", response_model=list[ExperimentView], response_model_exclude_unset=True
)
def experiments(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Experiment)
        .where(Experiment.tenant_id == user.tenant_id)
        .order_by(Experiment.created_at.desc())
        .limit(50)
    )
    return [record(row, "id hypothesis status code_hash result created_at") for row in rows]


@router.get("/signals/preview", response_model=PreviewView)
def preview_signals(
    agent_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    agent = owned_agent(db, user.tenant_id, agent_id)
    bar_time, found = intents_for(db, agent, strategy_source())
    return {"bar_time": bar_time, "intents": found}


@router.post("/reviews/drift", response_model=DriftView)
def review_drift(
    strategy_id: str,
    live_pnl: str,
    user: User = Depends(verified_user),
    db: Session = Depends(get_db),
):
    version = db.get(StrategyVersion, strategy_id)
    if version is None:
        raise HTTPException(404, "Strategy not found")
    experiment = db.scalar(
        select(Experiment)
        .where(Experiment.tenant_id == user.tenant_id, Experiment.status == "robust")
        .limit(1)
    )
    baseline = money(experiment.result.get("equity", "0")) if experiment else money("0")
    low, high = drift_band(baseline)
    live = money(live_pnl)
    if drifted(live, low, high):
        version.status = "demoted"
        add_lesson(
            db,
            user.tenant_id,
            "guidance",
            {"strategy_id": strategy_id},
            "Resultado ao vivo saiu da faixa do backtest",
            "drift",
            "revalidate",
            "live",
            strategy_id,
        )
        notify(f"Strategy {strategy_id} demoted")
    return {"status": version.status, "low": str(low), "high": str(high)}
