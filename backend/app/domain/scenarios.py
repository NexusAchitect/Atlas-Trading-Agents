from app.domain.approval import monte_carlo
from app.domain.backtest import walk_forward


def matrix(series: dict[str, list[dict]], policy, strategy) -> dict[str, dict]:
    return {name: walk_forward(bars, policy, strategy) for name, bars in series.items()}


def perturb(fast: int, slow: int) -> list[tuple[int, int]]:
    return [(fast - 1, slow), (fast, slow), (fast + 1, slow + 1)]


__all__ = ["matrix", "monte_carlo", "perturb"]
