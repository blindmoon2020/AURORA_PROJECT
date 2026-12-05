"""One risk report: what a normal bad day costs, what a crisis costs, and whether the book fits.

The three answers come from modules that already existed separately (historical VaR, the named
scenario replays, the tail-loss estimate). A client should not have to read three documents to
learn that their portfolio loses 40% in a 2008 replay, so this module puts them on one page with
one verdict. It never invents a number: a missing input is reported as missing.
"""
from __future__ import annotations

from typing import Dict, Optional, Sequence

from aurora.portfolio import scenarios as scen
from aurora.risk import var as varmod

CRISIS_LIMIT_PCT = 0.35      # the ceiling a balanced client should survive in a replay


def build(weights: Dict[str, float],
          returns_by_symbol: Optional[Dict[str, Sequence[float]]] = None,
          daily_vol: float = 0.01, horizon_days: int = 21,
          limit_pct: float = CRISIS_LIMIT_PCT) -> Dict[str, object]:
    """VaR/ES, every named scenario, tail loss and the fit verdict for one book of weights."""
    gross = sum(abs(w) for w in weights.values())
    report: Dict[str, object] = {
        "weights": {k: round(v, 4) for k, v in weights.items()},
        "gross": round(gross, 4),
        "var": None, "scenarios": [], "tail_loss": None, "verdict": {}, "notes": [],
    }
    if returns_by_symbol:
        try:
            report["var"] = varmod.var_table(returns_by_symbol, weights)
        except ValueError as exc:
            report["notes"].append(f"VaR محاسبه نشد: {exc}")
    else:
        report["notes"].append("بازده تاریخی داده نشد؛ VaR و ES محاسبه نشدند")

    replay = scen.replay_all(weights, limit_pct=limit_pct)
    report["scenarios"] = [
        # the replay works in percentage points; the report speaks in fractions throughout
        {"name": r.name, "loss": round(r.loss_pct / 100.0, 4),
         "breaches": bool(r.breaches_limit), "worst_leg": r.worst_leg}
        for r in replay
    ]
    # losses are stored negative; the report speaks in positive loss magnitudes
    worst = max((-r.loss_pct / 100.0 for r in replay), default=0.0)
    report["worst_scenario"] = round(worst, 4)

    tail = scen.tail_loss(weights, daily_vol=daily_vol, horizon_days=horizon_days)
    report["tail_loss"] = round(abs(tail) / 100.0, 4)     # positive loss fraction

    if gross > 1.0 + 1e-9:
        report["notes"].append(f"ناخالص {gross:.0%} از ۱۰۰٪ بیشتر است؛ اهرم ضمنی دارد")
    report["verdict"] = {
        "survives_crisis": worst <= limit_pct,
        "worst_scenario": round(worst, 4),
        "limit": limit_pct,
        "reason": (f"بدترین سناریو {worst:.1%} در برابر سقف {limit_pct:.0%}"
                   if worst <= limit_pct else
                   f"بدترین سناریو {worst:.1%} از سقف {limit_pct:.0%} عبور می‌کند"),
    }
    return report
