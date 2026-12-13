from datetime import datetime
from decimal import Decimal
from typing import Literal

from app.schemas.common import Contract
from app.schemas.operation import ReconciliationView, StrategyDriftView
from app.schemas.views import OrderDetail, View


class StepDecisionInput(Contract):
    confirm: Literal["APPROVE_STEP", "REJECT_STEP"]


class FlattenInput(Contract):
    confirm: Literal["CLOSE_LIVE_POSITIONS"]


class StepEvidence(View):
    """What the real book did in the step the proposal wants to leave. Money as text."""

    from_step: int
    to_step: int
    from_cap: str
    to_cap: str
    closed_trades: int
    min_trades: int
    days: int
    min_days: int
    pnl: str
    unrealized: str
    drawdown: str
    max_drawdown: str


class StepProposalView(View):
    id: str
    strategy_id: str
    status: Literal["PENDING", "CONFIRMED", "DECLINED", "VOID"]
    step: int
    evidence: StepEvidence
    created_at: datetime
    decided_at: datetime | None


class StepDecisionView(View):
    proposal: StepProposalView
    step: int
    cap: str
    strategy_status: str


class StepProgressView(View):
    """The current step. `missing` lists what still keeps a proposal from being made."""

    closed_trades: int
    min_trades: int
    days: int
    min_days: int
    pnl: str
    unrealized: str
    drawdown: str
    max_drawdown: str
    missing: list[str]


class StrategyGateView(View):
    """`approval_blockers` is why POST /approvals would refuse APPROVE_LIVE now;
    `send_blockers` is why a real order of this strategy would not leave now."""

    strategy_id: str
    name: str
    status: str
    approved: bool
    live_agents: int
    approval_blockers: list[str]
    send_blockers: list[str]


class LivePositionView(View):
    id: str
    agent_id: str
    symbol: str
    quantity: Decimal
    cost: Decimal


class CapitalView(View):
    live_enabled: bool
    killed: bool
    ladder: list[str]
    step: int
    cap: str
    room: str
    live_cash: str
    started_at: datetime | None
    strategy_id: str | None
    progress: StepProgressView
    proposal: StepProposalView | None
    strategies: list[StrategyGateView]
    positions: list[LivePositionView]


class LiveOperationView(View):
    reconciliation: ReconciliationView
    anchored: bool
    strategies: list[StrategyDriftView]


class FlattenView(View):
    orders: list[OrderDetail]
    skipped: list[str]
