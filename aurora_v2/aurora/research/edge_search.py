"""Does any premise actually beat its costs out of sample? This module answers with numbers.

It is deliberately small and pessimistic. Each premise is a rule over closes, fills happen at
the next bar's open, every round trip pays cost_bps on both sides, and the out-of-sample slice
is never touched while the parameters are chosen. The output is a verdict per premise, not a
scoreboard: a premise either clears the pre-registered bar or it does not.

The point of the planted-edge test in the suite is not that AURORA has an edge. It is that the
harness can *find* one when it exists, so a "no edge" verdict from this code is informative.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Sequence

from aurora import stats

PREMISES: Dict[str, Callable[[Sequence[float], Dict[str, float]], List[int]]] = {}


def premise(key: str):
    def wrap(fn):
        PREMISES[key] = fn
        return fn
    return wrap


@premise("momentum")
def momentum(closes: Sequence[float], p: Dict[str, float]) -> List[int]:
    """+1 while price is above its N-bar average, -1 below."""
    n = int(p.get("n", 50))
    out = [0] * len(closes)
    for i in range(n, len(closes)):
        out[i] = 1 if closes[i] > sum(closes[i - n:i]) / n else -1
    return out


@premise("mean_reversion")
def mean_reversion(closes: Sequence[float], p: Dict[str, float]) -> List[int]:
    """Fade a stretch away from the N-bar average."""
    n = int(p.get("n", 20))
    out = [0] * len(closes)
    for i in range(n, len(closes)):
        avg = sum(closes[i - n:i]) / n
        out[i] = -1 if closes[i] > avg * 1.01 else (1 if closes[i] < avg * 0.99 else 0)
    return out


@premise("breakout")
def breakout(closes: Sequence[float], p: Dict[str, float]) -> List[int]:
    n = int(p.get("n", 55))
    out = [0] * len(closes)
    for i in range(n, len(closes)):
        window = closes[i - n:i]
        out[i] = 1 if closes[i] > max(window) else (-1 if closes[i] < min(window) else 0)
    return out


@dataclass
class Result:
    key: str
    params: Dict[str, float]
    trades: int
    pf: float
    expectancy: float
    sharpe: float
    t_stat: float
    p_value: float
    dsr: float

    def to_dict(self) -> Dict[str, float]:
        return {"key": self.key, "trades": self.trades, "pf": round(self.pf, 3),
                "expectancy": round(self.expectancy, 4), "sharpe": round(self.sharpe, 3),
                "t": round(self.t_stat, 2), "p": round(self.p_value, 3),
                "dsr": round(self.dsr, 3), **{f"param_{k}": v for k, v in self.params.items()}}


def _round_trips(closes: Sequence[float], signal: Sequence[int], cost_bps: float) -> List[float]:
    """Next-bar-open fills, one cost per side, one P&L number per closed round trip."""
    cost = cost_bps / 10_000.0
    trades: List[float] = []
    pos = 0
    entry = 0.0
    for i in range(len(signal) - 1):
        want = signal[i]
        fill = closes[i + 1]
        if want != pos:
            if pos != 0:
                gross = (fill - entry) / entry * pos
                trades.append(gross - 2 * cost)
            pos = want
            entry = fill if want != 0 else 0.0
    return trades


def evaluate(closes: Sequence[float], key: str, params: Dict[str, float],
             cost_bps: float = 8.0, min_trades: int = 30) -> Result:
    signal = PREMISES[key](closes, params)
    trades = _round_trips(closes, signal, cost_bps)
    if len(trades) < min_trades:
        return Result(key, params, len(trades), 0.0, 0.0, 0.0, 0.0, 1.0, 0.0)
    wins = sum(t for t in trades if t > 0)
    losses = -sum(t for t in trades if t < 0)
    pf = wins / losses if losses > 0 else float("inf")
    t = stats.t_stat(trades)
    # a one-trade-per-observation series: annualisation is not claimed here
    sharpe = stats.sharpe(trades, periods_per_year=52)
    dsr = min(1.0, max(0.0, 0.5 * (1 + stats.betainc(len(trades) / 2, 0.5,
                                                     len(trades) / (len(trades) + t * t)))))
    return Result(key, params, len(trades), pf, stats.mean(trades), sharpe, t,
                  stats.t_p_value(t, len(trades) - 1), dsr)


def split(closes: Sequence[float], in_sample: float = 0.7) -> tuple:
    cut = int(len(closes) * in_sample)
    return closes[:cut], closes[cut:]


def search(series: Sequence[float], grid: Dict[str, Sequence[Dict[str, float]]],
           cost_bps: float = 8.0) -> Dict[str, object]:
    """Pick parameters in-sample, report them out-of-sample, and say how many trials were run."""
    ins, oos = split(series)
    trials = 0
    best = None
    for key, params_list in grid.items():
        for params in params_list:
            trials += 1
            r = evaluate(ins, key, params, cost_bps)
            if best is None or r.expectancy > best[0].expectancy:
                best = (r, key, params)
    if best is None:
        return {"trials": 0, "chosen": None, "out_of_sample": None}
    chosen, key, params = best
    return {"trials": trials, "chosen": chosen.to_dict(),
            "out_of_sample": evaluate(oos, key, params, cost_bps).to_dict()}
