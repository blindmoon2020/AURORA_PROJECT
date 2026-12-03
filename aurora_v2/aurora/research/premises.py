"""Four candidate premises, each with the data it truly needs.

The point of this module is to keep the difference between "not tested" and "tested and
failed" visible. A premise whose inputs are missing reports needs_data with the exact series
it wants; it never quietly returns a zero and never borrows a proxy it does not have.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from aurora import stats

# ETFs chosen because each is a long-lived, liquid sleeve of a different asset class, so a
# cross-asset rule can be tested without leaning on any single market's luck.
CROSS_ASSET: Dict[str, str] = {
    "SPY": "equity_us", "EFA": "equity_dev", "EEM": "equity_em",
    "TLT": "bonds_long", "IEF": "bonds_mid", "GLD": "gold", "DBC": "commodities",
    "UUP": "dollar", "BTC-USD": "crypto",
}


@dataclass(frozen=True)
class Premise:
    key: str
    label: str
    needs: Tuple[str, ...]          # data required beyond daily closes
    lookbacks: Tuple[int, ...]


PREMISES: Tuple[Premise, ...] = (
    Premise("tsmom", "مومنتوم میان‌مدت بین‌دارایی", (), (63, 126, 252)),
    Premise("carry", "کری نرخ بهره در جفت‌ارزها", ("rates_daily",), (21,)),
    Premise("value", "ارزش مقطعی سهام", ("fundamentals",), (252,)),
    Premise("pead", "دریفت پس از اعلام سود", ("earnings_dates",), (5, 20)),
)


def available(premise: Premise, have: Sequence[str]) -> bool:
    return all(n in have for n in premise.needs)


def tsmom_positions(closes: Sequence[float], lookback: int) -> List[float]:
    """+1 when the sleeve is above its own level `lookback` bars ago, else 0 (long-only)."""
    out: List[float] = []
    for i in range(len(closes)):
        if i < lookback:
            out.append(0.0)
        else:
            out.append(1.0 if closes[i] > closes[i - lookback] else 0.0)
    return out


@dataclass
class Result:
    key: str
    trades: int
    pf: float
    expectancy: float
    t: float
    sharpe: float
    max_dd: float
    dsr: float
    oos_bars: int
    note: str = ""

    def to_dict(self) -> Dict[str, object]:
        return {k: round(v, 4) if isinstance(v, float) else v
                for k, v in self.__dict__.items()}


def _pf(pnls: Sequence[float]) -> float:
    gains = sum(p for p in pnls if p > 0)
    losses = -sum(p for p in pnls if p < 0)
    if losses == 0:
        return float("inf") if gains > 0 else 0.0
    return gains / losses


def evaluate_tsmom(closes: Sequence[float], lookback: int, cost_bps: float = 6.0,
                   split: float = 0.7, trial_srs: Optional[Sequence[float]] = None) -> Result:
    """Long when above the lookback level, flat otherwise; decisions fill at the next close.

    The split is fixed before the run: parameters are chosen on the first part and only the
    second part is reported. Returns from the first part are kept solely as trials for DSR.
    """
    pos = tsmom_positions(closes, lookback)
    rets: List[float] = []
    for i in range(1, len(closes)):
        r = closes[i] / closes[i - 1] - 1.0
        held = pos[i - 1]
        turnover = abs(held - (pos[i - 2] if i >= 2 else 0.0))
        rets.append(held * r - turnover * cost_bps / 10_000.0)
    cut = int(len(rets) * split)
    oos = rets[cut:]
    # trials must be the in-sample Sharpes of every configuration the grid tried; passing the
    # out-of-sample Sharpe would deflate against the very number being judged
    trials = list(trial_srs) if trial_srs else [stats.sharpe(rets[:cut], 252) or 0.0]
    dsr = stats.deflated_sharpe_ratio(oos, trials)["dsr"] if len(oos) > 30 else 0.0
    trades = int(sum(1 for i in range(1, len(pos)) if pos[i] != pos[i - 1]))
    return Result("tsmom", trades, _pf(oos), stats.mean(oos) if oos else 0.0,
                  stats.t_stat(oos) if oos else 0.0, stats.sharpe(oos, 252) or 0.0,
                  stats.max_drawdown(_curve(oos))[0] if oos else 0.0, dsr, len(oos))


def _curve(returns: Sequence[float]) -> List[float]:
    level, out = 1.0, []
    for r in returns:
        level *= 1.0 + r
        out.append(level)
    return out
