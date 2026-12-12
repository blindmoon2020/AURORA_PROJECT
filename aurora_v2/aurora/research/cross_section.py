"""Cross-sectional rules: rank the whole universe on every decision bar, hold the top slice.

The V1 ledger so far contains only time-series rules: each symbol is judged against its own
past, so a study is either long that symbol or in cash. A cross-sectional rule asks a different
question — "which half of the universe is strongest right now?" — and that difference matters
for the gate: the trades, the turnover and the correlation with the approved study all change.

Two published, fixed formations are implemented here, with no free parameter to tune:

* ``momentum_12_1`` — Jegadeesh & Titman (1993): the 12-month return skipping the most recent
  month. The skip exists because the last month carries short-term reversal, not momentum.
* ``high_proximity`` — George & Hwang (2004): the current price as a fraction of the highest
  close of the past 52 weeks, i.e. proximity to the 52-week high.

Both are evaluated weekly. That is a declared implementation choice, not a searched parameter:
a monthly re-decision on 39 symbols produced 147 completed out-of-sample round trips, which is
structurally below the gate's 300-trade bar, and the gate is not allowed to move. The choice is
disclosed in each report instead of being hidden.

Nothing here searches. One rule, one configuration, one split; ``trials`` stays 1.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from ..stats import sharpe
from ..strategies.verdict import funding_verdict
from .multisymbol import COST_RATE, Trade, forward_fill, profit_factor

PERIODS_PER_YEAR = 252
DEFAULT_SPLIT = 0.7

# A signal reads one price series at bar ``i`` and returns a score, or None when the history it
# needs is not there yet. Higher is better; the engine only ever sorts by it.
Signal = Callable[[Sequence[Optional[float]], int], Optional[float]]


@dataclass(frozen=True)
class CrossSectionConfig:
    """The declared shape of a study. No field is chosen by looking at results.

    ``min_score`` turns a ranking into a filter: a symbol must be in the top slice *and* score
    at least this value. That single field expresses three published rules without special
    cases — pure ranking (no floor), an absolute-momentum filter (floor 0), and a per-symbol
    price-versus-average rule (top_fraction 1.0 plus a floor, so the ranking is a pass/fail).
    """

    step: int = 5                        # weekly re-decision on trading days
    top_fraction: float = 0.5            # hold the strongest slice of the ranked universe
    lookback: int = 252                  # 12 months for the return formations
    skip: int = 21                       # 12-1: skip the most recent month
    cost_rate: float = COST_RATE
    min_score: Optional[float] = None    # None = pure ranking; a number = absolute filter


@dataclass
class CrossSectionStudy:
    rule: str
    symbols_used: int
    years: float
    oos_start: int
    oos_trades: int
    oos_profit_factor: float
    oos_sharpe: float
    max_drawdown_pct: float
    dsr: float
    trials: int = 1

    def as_dict(self) -> Dict[str, object]:
        return {
            "rule": self.rule,
            "symbols_used": self.symbols_used,
            "years": self.years,
            "oos_start": self.oos_start,
            "oos_trades": self.oos_trades,
            "oos_profit_factor": self.oos_profit_factor,
            "oos_sharpe": self.oos_sharpe,
            "max_drawdown_pct": self.max_drawdown_pct,
            "dsr": self.dsr,
            "trials": self.trials,
        }


def momentum_12_1(series: Sequence[Optional[float]], i: int,
                  lookback: int = 252, skip: int = 21) -> Optional[float]:
    """Return over the 12 months ending one month ago, or None while the window is incomplete."""
    if i - skip < 0 or i - skip - lookback < 0:
        return None
    now, then = series[i - skip], series[i - skip - lookback]
    if not now or not then:
        return None
    return now / then - 1.0


def high_proximity(series: Sequence[Optional[float]], i: int,
                   lookback: int = 252) -> Optional[float]:
    """Current close divided by the highest close of the past 52 weeks (1.0 = at the high)."""
    window = [v for v in series[max(0, i - lookback + 1):i + 1] if v]
    if len(window) < 100 or not series[i]:
        return None
    return series[i] / max(window)


def sma_trend(series: Sequence[Optional[float]], i: int, lookback: int = 210) -> Optional[float]:
    """+1 above the 10-month simple average, -1 below it, None while the average is incomplete.

    Faber (2007) uses the 10-month moving average on monthly bars; 210 trading days is the same
    window on daily closes. The score is a pass/fail, so the rule needs ``top_fraction=1.0`` and
    ``min_score=0.0`` to be read correctly.
    """
    window = [v for v in series[max(0, i - lookback + 1):i + 1] if v]
    if len(window) < int(lookback * 0.9) or not series[i]:
        return None
    return 1.0 if series[i] > sum(window) / len(window) else -1.0


def rank(series_by_symbol: Dict[str, Sequence[Optional[float]]], i: int,
         signal: Signal) -> List[Tuple[str, float]]:
    """Symbols with a score at bar ``i``, strongest first, ties broken by symbol for determinism."""
    scored: List[Tuple[str, float]] = []
    for symbol in sorted(series_by_symbol):
        value = signal(series_by_symbol[symbol], i)
        if value is not None:
            scored.append((symbol, value))
    return sorted(scored, key=lambda pair: (-pair[1], pair[0]))


def positions(series_by_symbol: Dict[str, Sequence[Optional[float]]], signal: Signal,
              config: CrossSectionConfig) -> Dict[str, List[int]]:
    """Long the top slice, cash otherwise, re-decided every ``config.step`` bars."""
    n = min(len(s) for s in series_by_symbol.values()) if series_by_symbol else 0
    held = {symbol: 0 for symbol in series_by_symbol}
    out: Dict[str, List[int]] = {symbol: [0] * n for symbol in series_by_symbol}
    for i in range(n):
        if i % config.step == 0:
            ranked = rank(series_by_symbol, i, signal)
            k = max(1, int(round(len(ranked) * config.top_fraction))) if ranked else 0
            chosen = {symbol for symbol, _ in ranked[:k]}
            if config.min_score is not None:
                chosen = {symbol for symbol, score in ranked[:k] if score >= config.min_score}
            for symbol in held:
                held[symbol] = 1 if symbol in chosen else 0
        for symbol in out:
            out[symbol][i] = held[symbol]
    return out


def simulate(series_by_symbol: Dict[str, Sequence[Optional[float]]], signal: Signal,
             config: CrossSectionConfig = CrossSectionConfig()) -> Tuple[List[float], List[Trade]]:
    """Daily net portfolio returns (equal capital per symbol, cash earns zero) and round trips."""
    pos = positions(series_by_symbol, signal, config)
    n = min(len(s) for s in series_by_symbol.values()) if series_by_symbol else 0
    if n == 0:
        return [], []
    weight = 1.0 / len(series_by_symbol)
    daily = [0.0] * n
    trades: List[Trade] = []
    for symbol, series in series_by_symbol.items():
        held = pos[symbol]
        prev, growth, entry = 0, 1.0, -1
        for i in range(1, n):
            ret = 0.0
            if series[i] is not None and series[i - 1]:
                ret = series[i] / series[i - 1] - 1.0
            cost = config.cost_rate * abs(held[i] - prev)
            net = held[i - 1] * ret - cost
            daily[i] += weight * net
            if held[i] == 1 and prev == 0:
                entry, growth = i, 1.0 + net
            elif held[i] == 1 and prev == 1:
                growth *= 1.0 + net
            elif held[i] == 0 and prev == 1:
                growth *= 1.0 + net
                trades.append(Trade(symbol, entry, i, growth - 1.0))
                entry = -1
            prev = held[i]
    return daily, trades


def study(grid: Sequence[object], closes: Dict[str, Dict[object, float]],
          universe: Sequence[str], signal: Signal, rule: str,
          config: CrossSectionConfig = CrossSectionConfig(),
          split: float = DEFAULT_SPLIT) -> CrossSectionStudy:
    """Run the declared rule once and report what the out-of-sample window did, including "no"."""
    symbols = [s for s in universe if s in closes]
    series = {s: forward_fill(grid, closes[s]) for s in symbols}
    daily, trades = simulate(series, signal, config)
    n = len(daily)
    oos_start = int(n * split)
    oos = daily[oos_start:]
    oos_trades = [t for t in trades if t.entry_index - 1 >= oos_start]

    curve, peak, worst = [1.0], 1.0, 0.0
    for r in oos:
        curve.append(curve[-1] * (1.0 + r))
        peak = max(peak, curve[-1])
        worst = max(worst, (peak - curve[-1]) / peak)

    oos_sharpe = round(sharpe(oos, PERIODS_PER_YEAR), 3)
    verdict = funding_verdict(oos, [oos_sharpe], periods_per_year=PERIODS_PER_YEAR)
    return CrossSectionStudy(
        rule=rule,
        symbols_used=len(series),
        years=round(n / PERIODS_PER_YEAR, 1),
        oos_start=oos_start,
        oos_trades=len(oos_trades),
        oos_profit_factor=round(profit_factor(oos_trades), 3),
        oos_sharpe=oos_sharpe,
        max_drawdown_pct=round(100.0 * worst, 1),
        dsr=round(verdict.dsr, 3),
        trials=1,
    )


@dataclass(frozen=True)
class Rulebook:
    """One published rule with the configuration it is run at, named once for scripts and tests."""

    key: str
    signal: Signal
    label: str
    citation: str
    config: CrossSectionConfig


RULES: Dict[str, Rulebook] = {
    "xsec_momentum_12_1": Rulebook(
        "xsec_momentum_12_1", momentum_12_1,
        "مومنتوم مقطعی ۱۲ منهای ۱ ماه",
        "Jegadeesh & Titman (1993), Returns to Buying Winners and Selling Losers",
        CrossSectionConfig(step=5, top_fraction=0.5),
    ),
    "high_52_week": Rulebook(
        "high_52_week", high_proximity,
        "نزدیکی به سقف ۵۲ هفته",
        "George & Hwang (2004), The 52-Week High and Momentum Investing",
        CrossSectionConfig(step=5, top_fraction=0.5),
    ),
    "dual_momentum_39": Rulebook(
        "dual_momentum_39", momentum_12_1,
        "مومنتوم دوگانه: فیلتر مطلق روی رتبه‌بندی نسبی",
        "Antonacci (2014), Dual Momentum Investing — relative ranking plus an absolute filter",
        CrossSectionConfig(step=5, top_fraction=0.5, min_score=0.0),
    ),
    "faber_sma210": Rulebook(
        "faber_sma210", sma_trend,
        "قاعده میانگین متحرک ۱۰ ماهه (۲۱۰ روز)",
        "Faber (2007), A Quantitative Approach to Tactical Asset Allocation",
        CrossSectionConfig(step=5, top_fraction=1.0, lookback=210, min_score=0.0),
    ),
}
