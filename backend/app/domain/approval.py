from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Policy:
    version: str = "approval-1"
    min_trades: int = 100
    min_profit_factor: Decimal = Decimal("1.2")
    max_drawdown: Decimal = Decimal("0.20")
    require_doubled_cost: bool = True


DEFAULT_POLICY = Policy()


def profit_factor(pnls: list[Decimal]) -> Decimal:
    gains = sum((item for item in pnls if item > 0), Decimal(0))
    losses = abs(sum((item for item in pnls if item < 0), Decimal(0)))
    if losses == 0:
        return gains if gains else Decimal(0)
    return gains / losses


def max_drawdown(equity: list[Decimal]) -> Decimal:
    peak = equity[0] if equity else Decimal(0)
    worst = Decimal(0)
    for point in equity:
        peak = max(peak, point)
        if peak > 0:
            worst = max(worst, (peak - point) / peak)
    return worst


def monte_carlo(pnls: list[Decimal], draws: int = 50) -> Decimal:
    if not pnls:
        return Decimal(0)
    totals = []
    for shift in range(draws):
        ordered = pnls[shift % len(pnls) :] + pnls[: shift % len(pnls)]
        totals.append(sum(ordered, Decimal(0)))
    totals.sort()
    return totals[max(0, int(len(totals) * Decimal("0.05")) - 1)]


def judge(
    pnls: list[Decimal], drawdown: Decimal, doubled_pnl: Decimal, policy: Policy
) -> list[str]:
    reasons = []
    if len(pnls) < policy.min_trades:
        reasons.append("MIN_TRADES")
    if profit_factor(pnls) < policy.min_profit_factor:
        reasons.append("PROFIT_FACTOR")
    if drawdown > policy.max_drawdown:
        reasons.append("DRAWDOWN")
    if policy.require_doubled_cost and doubled_pnl <= 0:
        reasons.append("DOUBLED_COST")
    return reasons
