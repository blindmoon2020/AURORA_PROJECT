"""Value at Risk and Expected Shortfall, the two numbers a client actually asks for.

Historical VaR already existed. What was missing is the number that answers the follow-up
question: "and when it is worse than that, how bad?" Expected Shortfall is the average loss in the
tail beyond VaR, which is why Basel moved to it. Both are computed from the same observed days, no
normal assumption, and a thin sample is reported as thin rather than silently smoothed.
"""
from __future__ import annotations

import math
from typing import Dict, Sequence

from aurora.risk.portfolio_risk import historical_var, portfolio_returns

MIN_OBSERVATIONS = 250          # roughly one trading year; below this a 99% VaR is one data point


def expected_shortfall(returns_by_symbol: Dict[str, Sequence[float]], weights: Dict[str, float],
                       confidence: float = 0.95) -> float:
    """Average loss in the worst (1-confidence) of observed days, as a positive fraction."""
    series = sorted(portfolio_returns(returns_by_symbol, weights))
    if not series:
        raise ValueError("برای محاسبه ریسک دنباله، بازده لازم است")
    tail = max(1, int(math.floor((1.0 - confidence) * len(series))))
    worst = series[:tail]
    return max(0.0, -(sum(worst) / len(worst)))


def var_table(returns_by_symbol: Dict[str, Sequence[float]],
              weights: Dict[str, float]) -> Dict[str, object]:
    """VaR and ES at 95% and 99%, with the sample size that makes them trustworthy or not."""
    series = portfolio_returns(returns_by_symbol, weights)
    n = len(series)
    table = {"observations": n, "thin_sample": n < MIN_OBSERVATIONS}
    for level in (0.95, 0.99):
        key = f"{int(level * 100)}"
        table[f"var_{key}"] = round(historical_var(returns_by_symbol, weights, level), 6)
        table[f"es_{key}"] = round(expected_shortfall(returns_by_symbol, weights, level), 6)
    table["worst_day"] = round(min(series), 6) if series else 0.0
    table["best_day"] = round(max(series), 6) if series else 0.0
    if table["thin_sample"]:
        table["note"] = ("تعداد مشاهده کمتر از یک سال است؛ VaR ۹۹٪ روی چند روز بنا شده و "
                         "باید با احتیاط خوانده شود")
    return table
