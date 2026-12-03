"""The carry premise: hold the currency that pays more, funded by the one that pays less.

Carry is the most documented risk premium in FX, and it is also the one most often sold to
clients without the two things that kill it: crash risk and funding cost. This module tests it
with the same gate as everything else, and it refuses to invent rates: if FRED has no
observation for a date, the carry for that date is unknown, not zero.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from aurora import stats
from aurora.research.premises import Result

# short-rate series per currency, in FRED ids. OECD 3-month interbank where a policy rate alone
# would misstate the tradable funding cost.
RATE_SERIES: Dict[str, str] = {
    "USD": "IR3TIB01USM156N",
    "EUR": "IR3TIB01EZM156N",
    "JPY": "IR3TIB01JPM156N",
    "GBP": "IR3TIB01GBM156N",
    "CHF": "IR3TIB01CHM156N",
    "CAD": "IR3TIB01CAM156N",
    "AUD": "IR3TIB01AUM156N",
    "NZD": "IR3TIB01NZM156N",
    "SEK": "IR3TIB01SEM156N",
    "NOK": "IR3TIB01NOM156N",
}

PAIR_CURRENCIES: Dict[str, Tuple[str, str]] = {
    "EURUSD=X": ("EUR", "USD"), "GBPUSD=X": ("GBP", "USD"), "USDJPY=X": ("USD", "JPY"),
    "USDCHF=X": ("USD", "CHF"), "AUDUSD=X": ("AUD", "USD"), "USDCAD=X": ("USD", "CAD"),
    "NZDUSD=X": ("NZD", "USD"), "EURJPY=X": ("EUR", "JPY"), "GBPJPY=X": ("GBP", "JPY"),
}

DEADBAND = 0.25          # percentage points: below this the differential is noise
REBALANCE_BARS = 21      # monthly


def key_present() -> bool:
    return bool(os.environ.get("FRED_API_KEY", "").strip())


def as_of(points: Sequence[Tuple[str, float]], date: str) -> Optional[float]:
    """The most recent observation on or before `date`. None means unknown, never zero."""
    best = None
    for d, v in points:
        if d <= date:
            best = v
        else:
            break
    return best


def evaluate_carry(closes: Sequence[float], dates: Sequence[str],
                   base_rates: Sequence[Tuple[str, float]], quote_rates: Sequence[Tuple[str, float]],
                   cost_bps: float = 4.0, split: float = 0.7,
                   trial_srs: Optional[Sequence[float]] = None) -> Result:
    """Long the higher-yielding currency, rebalanced monthly, judged out of sample only."""
    n = len(closes)
    cut = int(n * split)
    if n < 260 or len(dates) != n:
        return Result("carry", 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, "داده کافی نیست")
    rets: List[float] = []
    signal = 0.0
    trades = 0
    cost = cost_bps / 10_000.0
    for i in range(1, n):
        r = closes[i] / closes[i - 1] - 1.0
        if i % REBALANCE_BARS == 0:
            b = as_of(base_rates, dates[i])
            q = as_of(quote_rates, dates[i])
            new = signal if (b is None or q is None) else (1.0 if (b - q) > DEADBAND
                                                          else (-1.0 if (q - b) > DEADBAND else 0.0))
            if new != signal:
                trades += 1
                cost_now = cost
            else:
                cost_now = 0.0
            signal = new
        else:
            cost_now = 0.0
        rets.append(signal * r - cost_now)
    oos = rets[cut:]
    if len(oos) < 60:
        return Result("carry", trades, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, len(oos), "داده خارج‌نمونه کافی نیست")
    gains = sum(x for x in oos if x > 0)
    losses = -sum(x for x in oos if x < 0)
    pf = (gains / losses) if losses > 0 else (999.0 if gains > 0 else 0.0)
    trials = list(trial_srs) if trial_srs else [stats.sharpe(rets[:cut], 252) or 0.0]
    curve = [1.0]
    for x in oos:
        curve.append(curve[-1] * (1 + x))
    return Result(
        "carry", trades, round(pf, 4), round(stats.mean(oos), 6),
        round(stats.t_stat(oos), 4), round(stats.sharpe(oos, 252), 4),
        round(stats.max_drawdown(curve)[0], 4),
        round(stats.deflated_sharpe_ratio(oos, trials)["dsr"], 4), len(oos), "",
    )


def live_pair(pair: str, closes: Sequence[float], dates: Sequence[str]) -> Result:
    """Fetches the two rate series from FRED and evaluates. No key means needs_data, not zero."""
    if pair not in PAIR_CURRENCIES:
        return Result("carry", 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, f"جفت‌ارز پشتیبانی نمی‌شود: {pair}")
    if not key_present():
        return Result("carry", 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0,
                      "needs_data: کلید FRED ثبت نشده است")
    from aurora.data import fred
    base, quote = PAIR_CURRENCIES[pair]
    try:
        b = [(p.date, p.value) for p in fred.fetch_series(RATE_SERIES[base], start=dates[0])]
        q = [(p.date, p.value) for p in fred.fetch_series(RATE_SERIES[quote], start=dates[0])]
    except Exception as exc:  # a missing series must not silently become zero rates
        return Result("carry", 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, f"needs_data: {exc}")
    return evaluate_carry(closes, dates, b, q)
