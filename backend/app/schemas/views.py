from datetime import datetime
from decimal import Decimal

from pydantic import ConfigDict

from app.schemas.common import Contract


class View(Contract):
    model_config = ConfigDict(extra="allow")


class CatalogItem(View):
    id: str
    name: str
    version: str
    code_hash: str
    status: str
    simulation_only: bool
    description: str


class BrokerRow(View):
    id: str
    status: str
    modes: list[str]
    capabilities: list[str]


class AgentRow(View):
    id: str
    name: str | None = None
    symbol: str | None = None
    capital: Decimal | None = None
    state: str | None = None
    mode: str | None = None
    strategy_id: str | None = None
    created_at: datetime | None = None
    stop_pct: Decimal | None = None
    target_pct: Decimal | None = None
    max_hold_bars: int | None = None


class OrderRow(View):
    id: str | None = None
    state: str | None = None
    mode: str | None = None
    quantity: Decimal | None = None
    price: Decimal | None = None
    correlation_id: str | None = None
    accepted: bool | None = None
    reasons: list[str] | None = None
    agent_id: str | None = None
    symbol: str | None = None
    side: str | None = None
    created_at: datetime | None = None


class OrderDetail(View):
    id: str
    agent_id: str
    symbol: str
    side: str
    mode: str
    state: str
    quantity: Decimal
    filled_quantity: Decimal
    price: Decimal
    fee: Decimal
    slippage_bps: Decimal
    created_at: datetime
    submitted_at: datetime | None
    purpose: str
    reasons: list[str] | None
    reason_detail: str | None


class CancelView(View):
    id: str
    state: str
    filled_quantity: Decimal


class KillResult(View):
    """`orders_cancelled` were confirmed closed at the broker during the pause;
    `orders_pending` could not be confirmed yet and keep being withdrawn by the worker."""

    killed: bool
    positions_closed: bool | None = None
    orders_cancelled: int | None = None
    orders_pending: int | None = None


class PositionRow(View):
    id: str
    agent_id: str | None = None
    symbol: str
    quantity: Decimal
    cost: Decimal
    realized: Decimal | None = None
    mode: str | None = None


class DashboardView(View):
    account: dict
    exposure: Decimal
    equity: Decimal
    live_enabled: bool
    market_data: dict
    positions: list[dict]
    orders: list[dict]


class AuditView(View):
    verified: bool
    events: list[dict]


class RiskDecisionRow(View):
    id: str
    agent_id: str
    approved: bool
    reasons: list
    stage: str
    created_at: datetime


class CandleReport(View):
    stored: int
    issues: list[str]
    blocked: list[str]


class MarketList(View):
    price: str
    quoted_at: datetime
    total: int
    candles: list[dict]


class ExperimentView(View):
    id: str
    status: str | None = None
    result: dict | None = None
    hypothesis: str | None = None
    origin: str | None = None
    code_hash: str | None = None
    created_at: datetime | None = None


class LessonRow(View):
    id: str
    kind: str | None = None
    summary: str | None = None
    cause: str | None = None
    rule: str | None = None
    origin: str | None = None
    active: bool | None = None
    context: dict | None = None
    created_at: datetime | None = None


class CredentialView(View):
    venue: str
    mode: str
    withdraw_enabled: bool


class ModeView(View):
    id: str
    mode: str


class PaperGateView(View):
    filled_trades: int
    window_met: bool


class ExperimentEvidence(View):
    status: str
    equity: str | None
    drawdown: str | None
    reasons: list[str]


class ApprovalView(View):
    strategy_id: str
    status: str
    experiment: ExperimentEvidence | None
    paper: PaperGateView


class DriftView(View):
    status: str
    low: str | None
    high: str | None
    baseline: str | None
    realized: str | None
    closed_trades: int
    min_trades: int
    drifted: bool


class PreviewView(View):
    bar_time: str
    intents: list


class PortfolioView(View):
    accepted: bool
    reasons: list[str]
