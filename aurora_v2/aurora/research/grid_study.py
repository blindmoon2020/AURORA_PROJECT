"""One frozen trend rule, a frozen grid of horizons, evaluated once on a pinned real dataset.

The 24-symbol V1 study produced 88 out-of-sample trades and no PBO, so the gate could not
decide it: too few trades to be more than luck, and no measurement of how much the number was
inflated by looking. This module closes both gaps without inventing anything:

* the inputs are a committed snapshot of real Yahoo daily closes (``datasets/v1_weekly_closes.csv``),
  so the study reproduces byte for byte on a machine with no network;
* the grid is the four canonical trend horizons (1, 3, 6, 12 months) declared before the run in
  ``docs/prereg.json``; the winner is chosen in-sample only;
* PBO is measured on that grid (CSCV), and the deflated Sharpe is charged for every trial in it.

Nothing here searches. It runs the declared configurations, picks the in-sample winner, and
reports what the out-of-sample period did — including when the answer is "no".
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from ..stats import min_backtest_length_years, sharpe
from ..strategies.verdict import funding_verdict
from ..validation.pbo import cscv_pbo
from . import multisymbol

DATASET = "datasets/v1_weekly_closes.csv"

# Locked in docs/prereg.json before the run. The CSV also carries EWI, which the published
# 24-symbol study needs in order to be reproduced from the same snapshot; the grid study does
# not use it and does not count it.
UNIVERSE = (
    "SPY", "QQQ", "IWM", "EFA", "EEM", "EWJ", "EWU", "EWZ", "EWG", "EWA", "EWY", "EWH", "FXI",
    "XLF", "XLK", "XLV", "XLY", "XLP", "XLI", "XLB", "IYR",
    "TLT", "IEF", "LQD", "HYG", "TIP", "EMB", "JNK",
    "GLD", "SLV", "DBC", "USO", "GDX", "XME",
    "XLE", "XLU", "VNQ", "UUP", "BTC-USD",
)

STEP = 5            # weekly re-decision on trading days
SKIP = 21           # skip the most recent month, as in the 24-symbol study
SPLIT = 0.6         # 60% in-sample / 40% out-of-sample, fixed before the run
GRID: Tuple[int, ...] = (21, 63, 126, 252)
PERIODS_PER_YEAR = 252


@dataclass(frozen=True)
class Config:
    lookback: int
    step: int = STEP
    skip: int = SKIP

    @property
    def key(self) -> str:
        return f"lookback_{self.lookback}"


@dataclass
class ConfigRun:
    config: Config
    daily: List[float]
    is_sharpe: float
    oos_sharpe: float
    oos_trades: int
    oos_profit_factor: float


@dataclass
class GridStudy:
    symbols_used: int
    years: float
    oos_start: int
    selected: str
    oos_trades: int
    oos_profit_factor: float
    oos_sharpe: float
    max_drawdown_pct: float
    dsr: float
    pbo: Optional[float]
    pbo_combinations: int
    trials: int
    min_btl_years: float
    runs: List[ConfigRun] = field(default_factory=list)

    def as_dict(self) -> Dict[str, object]:
        return {
            "symbols_used": self.symbols_used,
            "years": self.years,
            "selected": self.selected,
            "oos_trades": self.oos_trades,
            "oos_profit_factor": self.oos_profit_factor,
            "oos_sharpe": self.oos_sharpe,
            "max_drawdown_pct": self.max_drawdown_pct,
            "dsr": self.dsr,
            "pbo": self.pbo,
            "pbo_combinations": self.pbo_combinations,
            "trials": self.trials,
            "min_btl_years": self.min_btl_years,
            "runs": [{"key": r.config.key, "is_sharpe": r.is_sharpe,
                      "oos_sharpe": r.oos_sharpe, "oos_trades": r.oos_trades,
                      "oos_profit_factor": r.oos_profit_factor} for r in self.runs],
        }


def load_dataset(path: str | Path = DATASET) -> Tuple[List[date], Dict[str, Dict[date, float]]]:
    """Read the pinned wide CSV (date + one column per symbol) back into closes by date."""
    grid: List[date] = []
    closes: Dict[str, Dict[date, float]] = {}
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        symbols = header[1:]
        for symbol in symbols:
            closes[symbol] = {}
        for row in reader:
            day = date.fromisoformat(row[0])
            grid.append(day)
            for symbol, raw in zip(symbols, row[1:]):
                if raw:
                    closes[symbol][day] = float(raw)
    return grid, closes


def run_config(grid: Sequence[date], closes: Dict[str, Dict[date, float]],
               config: Config, split: float = SPLIT) -> ConfigRun:
    results = [multisymbol.simulate_symbol(sym, multisymbol.forward_fill(grid, table),
                                           step=config.step, lookback=config.lookback,
                                           skip=config.skip)
               for sym, table in closes.items()]
    daily = multisymbol.portfolio_daily(results)
    oos_start = int(len(grid) * split)
    trades = multisymbol.trades_after(results, oos_start)
    return ConfigRun(
        config=config,
        daily=daily,
        is_sharpe=round(sharpe(daily[:oos_start], PERIODS_PER_YEAR), 3),
        oos_sharpe=round(sharpe(daily[oos_start:], PERIODS_PER_YEAR), 3),
        oos_trades=len(trades),
        oos_profit_factor=round(multisymbol.profit_factor(trades), 3),
    )


def study(grid: Sequence[date], closes: Dict[str, Dict[date, float]],
          lookbacks: Sequence[int] = GRID, split: float = SPLIT) -> GridStudy:
    """Run every declared horizon, pick the in-sample winner, measure it out-of-sample."""
    closes = {symbol: closes[symbol] for symbol in UNIVERSE if symbol in closes}
    runs = [run_config(grid, closes, Config(lookback=lb), split=split) for lb in lookbacks]
    winner = max(runs, key=lambda r: r.is_sharpe)
    oos_start = int(len(grid) * split)
    portfolio = winner.daily[oos_start:]

    curve, peak, worst = [1.0], 1.0, 0.0
    for r in portfolio:
        curve.append(curve[-1] * (1.0 + r))
        peak = max(peak, curve[-1])
        worst = max(worst, (peak - curve[-1]) / peak)

    trial_sharpes = [r.oos_sharpe for r in runs]
    verdict = funding_verdict(portfolio, trial_sharpes, periods_per_year=PERIODS_PER_YEAR)
    pbo = cscv_pbo([r.daily for r in runs]) if len(runs) > 1 else None

    return GridStudy(
        symbols_used=len(closes),
        years=round(len(winner.daily) / PERIODS_PER_YEAR, 1),
        oos_start=oos_start,
        selected=winner.config.key,
        oos_trades=winner.oos_trades,
        oos_profit_factor=winner.oos_profit_factor,
        oos_sharpe=winner.oos_sharpe,
        max_drawdown_pct=round(100.0 * worst, 1),
        dsr=round(verdict.dsr, 3),
        pbo=round(pbo["pbo"], 3) if pbo else None,
        pbo_combinations=int(pbo["combinations"]) if pbo else 0,
        trials=len(runs),
        min_btl_years=round(min_backtest_length_years(len(runs), 1.0), 2),
        runs=runs,
    )
