"""One frozen rule across many symbols, with trade-level results that the V1 gate can read.

The V1 reports in this repository recorded portfolio Sharpe but not the out-of-sample trade
count or profit factor, so the gate could not even be evaluated. This module produces those two
numbers the same way every time: a monthly long/cash rule on the 12-month return that skips the
most recent month, costs charged on every position change, and each completed trade measured on
its own.

Nothing here searches parameters. `trials` stays 1 and the caller declares the universe before
the run, because a search would raise the bar the result must clear (see `stats.MinBTL`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from ..stats import sharpe

COST_RATE = 0.0004        # 4 bps per unit of turnover, US ETFs
STEP = 21                 # monthly rebalance on trading days
LOOKBACK = 252            # 12 months
SKIP = 21                 # skip the most recent month


@dataclass(frozen=True)
class Trade:
    symbol: str
    entry_index: int
    exit_index: int
    net_return: float


@dataclass
class SymbolResult:
    symbol: str
    daily_net: List[float] = field(default_factory=list)
    trades: List[Trade] = field(default_factory=list)
    bars: int = 0


def forward_fill(grid: Sequence[int], closes: Dict[int, float]) -> List[Optional[float]]:
    """One close per calendar bar, carrying the last known price across a market's closed days."""
    out: List[Optional[float]] = []
    last: Optional[float] = None
    for ts in grid:
        value = closes.get(ts)
        if value is not None and value > 0:
            last = value
        out.append(last)
    return out


def positions(series: Sequence[Optional[float]], step: int = STEP,
              lookback: int = LOOKBACK, skip: int = SKIP) -> List[int]:
    """Long while the 12-month-minus-one-month return is positive, re-decided every `step` bars."""
    out = [0] * len(series)
    warmup = skip + lookback
    current = 0
    for i in range(len(series)):
        if i < warmup or series[i] is None or series[i - skip] is None \
                or series[i - skip - lookback] is None:
            out[i] = 0
            continue
        if (i - warmup) % step == 0:
            current = 1 if series[i - skip] > series[i - skip - lookback] else 0
        out[i] = current
    return out


def simulate_symbol(symbol: str, series: Sequence[Optional[float]],
                    cost_rate: float = COST_RATE, step: int = STEP,
                    lookback: int = LOOKBACK, skip: int = SKIP) -> SymbolResult:
    """Daily net returns and completed round trips for one symbol."""
    pos = positions(series, step=step, lookback=lookback, skip=skip)
    result = SymbolResult(symbol=symbol, bars=sum(1 for v in series if v is not None))
    prev_pos = 0
    trade_growth = 1.0
    entry_index = -1
    for i in range(1, len(series)):
        ret = 0.0
        if series[i] is not None and series[i - 1] is not None and series[i - 1] != 0:
            ret = series[i] / series[i - 1] - 1.0
        cost = cost_rate * abs(pos[i] - prev_pos)
        net = pos[i - 1] * ret - cost
        result.daily_net.append(net)

        if pos[i] == 1 and prev_pos == 0:
            entry_index = i
            trade_growth = 1.0 + net          # entry day pays the cost, earns nothing yet
        elif pos[i] == 1 and prev_pos == 1:
            trade_growth *= 1.0 + net
        elif pos[i] == 0 and prev_pos == 1:
            trade_growth *= 1.0 + net         # exit day pays the cost
            result.trades.append(Trade(symbol, entry_index, i, trade_growth - 1.0))
            entry_index = -1
        prev_pos = pos[i]
    return result


def portfolio_daily(results: Sequence[SymbolResult]) -> List[float]:
    """Equal weight across every sleeve that has a return on that bar."""
    if not results:
        return []
    length = min(len(r.daily_net) for r in results)
    return [sum(r.daily_net[i] for r in results) / len(results) for i in range(length)]


def trades_after(results: Sequence[SymbolResult], start_index: int) -> List[Trade]:
    """Completed trades entered at or after `start_index` (the out-of-sample boundary)."""
    out: List[Trade] = []
    for r in results:
        # daily_net is offset by one bar from the position index
        out.extend(t for t in r.trades if t.entry_index - 1 >= start_index)
    return out


def profit_factor(trades: Sequence[Trade]) -> float:
    gross_profit = sum(t.net_return for t in trades if t.net_return > 0)
    gross_loss = -sum(t.net_return for t in trades if t.net_return < 0)
    if gross_loss == 0:
        return float("inf") if gross_profit > 0 else 0.0
    return gross_profit / gross_loss


@dataclass(frozen=True)
class StudyResult:
    symbols_used: int
    years: float
    oos_trades: int
    oos_profit_factor: float
    oos_sharpe: float
    max_drawdown_pct: float
    trials: int = 1

    def as_dict(self) -> Dict[str, float]:
        return {"symbols_used": self.symbols_used, "years": self.years,
                "oos_trades": self.oos_trades, "oos_profit_factor": self.oos_profit_factor,
                "oos_sharpe": self.oos_sharpe, "max_drawdown_pct": self.max_drawdown_pct,
                "trials": self.trials}


def summarize(results: Sequence[SymbolResult], oos_start: int,
              periods_per_year: int = 252) -> StudyResult:
    trades = trades_after(results, oos_start)
    portfolio = portfolio_daily(results)[oos_start:]
    curve, peak, worst = [1.0], 1.0, 0.0
    for r in portfolio:
        curve.append(curve[-1] * (1.0 + r))
        peak = max(peak, curve[-1])
        worst = max(worst, (peak - curve[-1]) / peak)
    return StudyResult(
        symbols_used=len(results),
        years=round((len(portfolio) + oos_start) / periods_per_year, 1),
        oos_trades=len(trades),
        oos_profit_factor=round(profit_factor(trades), 3),
        oos_sharpe=round(sharpe(portfolio, periods_per_year), 3),
        max_drawdown_pct=round(100.0 * worst, 1),
    )
