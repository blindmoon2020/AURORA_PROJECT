"""Zero-dependency Monte Carlo stress testing for strategy & portfolio returns."""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class MonteCarloResult:
    simulations: int
    horizon_steps: int
    median_return: float
    p05_return: float
    p95_return: float
    prob_loss: float
    worst_drawdown: float


def run_monte_carlo(
    returns: Sequence[float],
    simulations: int = 500,
    horizon_steps: int = 60,
    seed: int = 42,
) -> MonteCarloResult:
    """Bootstrap Monte Carlo simulation over historical/backtest return series."""
    if not returns:
        raise ValueError("returns sequence must not be empty")
    if simulations <= 0 or horizon_steps <= 0:
        raise ValueError("simulations and horizon_steps must be positive")

    rng = random.Random(seed)
    terminal_returns = []
    worst_dd = 0.0

    for _ in range(simulations):
        equity = 1.0
        peak = 1.0
        for _ in range(horizon_steps):
            r = rng.choice(returns)
            equity *= (1.0 + r)
            if equity > peak:
                peak = equity
            dd = (peak - equity) / peak if peak > 0 else 0.0
            if dd > worst_dd:
                worst_dd = dd
        terminal_returns.append(equity - 1.0)

    terminal_returns.sort()
    n = len(terminal_returns)
    median_ret = terminal_returns[n // 2]
    p05 = terminal_returns[max(0, int(0.05 * (n - 1)))]
    p95 = terminal_returns[min(n - 1, int(0.95 * (n - 1)))]
    prob_loss = sum(1 for x in terminal_returns if x < 0.0) / n

    return MonteCarloResult(
        simulations=simulations,
        horizon_steps=horizon_steps,
        median_return=round(median_ret, 6),
        p05_return=round(p05, 6),
        p95_return=round(p95, 6),
        prob_loss=round(prob_loss, 6),
        worst_drawdown=round(worst_dd, 6),
    )
