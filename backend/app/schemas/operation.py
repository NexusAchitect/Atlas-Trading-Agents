from datetime import datetime
from typing import Literal

from app.schemas.views import View


class ReconciliationView(View):
    status: Literal["ok", "diverged", "pending"]
    reasons: list[str]
    checked_at: datetime | None


class StrategyDriftView(View):
    """Returns are fractions of the entry notional per closed trade (0.01 = 1%)."""

    strategy_id: str
    name: str
    status: str
    agents: int
    closed_trades: int
    min_trades: int
    baseline: str | None
    low: str | None
    high: str | None
    realized: str | None
    drifted: bool


class PaperOperationView(View):
    reconciliation: ReconciliationView
    strategies: list[StrategyDriftView]
