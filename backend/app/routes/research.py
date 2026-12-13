from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.domain.approval import DEFAULT_POLICY
from app.models import Experiment, StrategyVersion, User
from app.routes.serialize import record
from app.schemas import ProposeInput, ResearchInput
from app.schemas.views import DriftView, ExperimentView, PreviewView
from app.services.alerts import notify
from app.services.audit import audit
from app.services.bars import MIN_BARS, load_bars
from app.services.generator import ProposalError, propose
from app.services.lifecycle import drift_band, drifted
from app.services.llm import LlmError, SpendCap
from app.services.memory import add_lesson
from app.services.research import cycle
from app.services.sandbox import available
from app.services.security import current_user, verified_user
from app.services.signals import intents_for
from app.services.trading import owned_agent, strategy_source

router = APIRouter(tags=["Research"])
DEFAULT_SYMBOL = "BTC/USDT"


def money(value) -> Decimal:
    return Decimal(str(value or "0"))


def _bars(db: Session, context: dict) -> list[dict]:
    timeframe = context.get("timeframe")
    bars = load_bars(
        db, str(context.get("symbol", DEFAULT_SYMBOL)), str(timeframe) if timeframe else None
    )
    if len(bars) < MIN_BARS:
        raise HTTPException(422, "Not enough complete candles")
    return bars


def _llm_failure(db: Session, error: Exception) -> HTTPException:
    """Commit first, so the LLM spend already charged survives the error response."""
    db.commit()
    if isinstance(error, SpendCap):
        return HTTPException(429, "Daily LLM spend cap reached")
    if isinstance(error, ProposalError):
        return HTTPException(422, "Generator returned an invalid proposal")
    return HTTPException(502, "LLM request failed")


def _cycle(db: Session, *args) -> Experiment:
    try:
        with db.begin_nested():
            return cycle(db, *args)
    except (SpendCap, LlmError) as error:
        raise _llm_failure(db, error) from error


@router.post("/research/run", response_model=ExperimentView, response_model_exclude_unset=True)
def run_research(
    body: ResearchInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    bars = _bars(db, body.context)
    hypothesis = body.hypothesis or "Moving average crosses on completed bars"
    code = body.code or strategy_source()
    experiment = _cycle(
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


@router.post(
    "/research/propose",
    status_code=201,
    response_model=ExperimentView,
    response_model_exclude_unset=True,
)
def propose_research(
    body: ProposeInput, user: User = Depends(verified_user), db: Session = Depends(get_db)
):
    if not settings().llm_api_key:
        raise HTTPException(409, "LLM key is not configured")
    context = {"symbol": DEFAULT_SYMBOL, **body.context}
    bars = _bars(db, context)
    if not available():
        raise HTTPException(503, "Strategy sandbox is unavailable")
    try:
        proposal = propose(db, user.tenant_id, context)
    except (SpendCap, ProposalError, LlmError) as error:
        raise _llm_failure(db, error) from error
    experiment = _cycle(
        db,
        user.tenant_id,
        proposal.hypothesis,
        proposal.code,
        bars,
        {**context, **proposal.exits()},
        "",
        DEFAULT_POLICY,
        None,
        "generator",
    )
    audit(
        db,
        user.tenant_id,
        user.id,
        "research.proposal",
        {"experiment_id": experiment.id, "status": experiment.status},
    )
    return record(experiment, "id status hypothesis origin result")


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
    return [record(row, "id hypothesis status origin code_hash result created_at") for row in rows]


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
