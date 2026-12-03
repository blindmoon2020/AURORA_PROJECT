"""Runs the available premises on free daily data and appends to the results ledger.

This is path 2 of the edge programme: no purchase, no survivorship-free panel, so the honest
scope is ETFs and majors. Every night it re-runs the same pre-registered rule; the ledger is
what turns "we think there is an edge" into "here are 300 out-of-sample trades".
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aurora.data import yahoo
from aurora.research import carry as carry_mod
from aurora.research import premises as pm

LEDGER = ROOT / "journal" / "research_ledger.jsonl"


def series_for(symbol: str):
    """Closes and their UTC dates, so carry can join rates to prices on the same day."""
    candles, _meta = yahoo.fetch_yahoo(symbol, interval="1d", range_="10y")
    closes = [c.close for c in candles]
    dates = [datetime.fromtimestamp(c.ts, timezone.utc).strftime("%Y-%m-%d") for c in candles]
    return closes, dates


def closes_for(symbol: str) -> list[float]:
    return series_for(symbol)[0]


def carry_rows(rows: list, gaps: list) -> None:
    """Carry needs a rate differential, not a trend; it is judged on monthly observations."""
    for pair in carry_mod.PAIR_CURRENCIES:
        try:
            closes, dates = series_for(pair)
        except Exception as exc:
            gaps.append({"symbol": pair, "premise": "carry", "reason": type(exc).__name__})
            continue
        result = carry_mod.live_pair(pair, closes, dates)
        if result.note.startswith("needs_data"):
            gaps.append({"symbol": pair, "premise": "carry", "reason": result.note})
            continue
        rows.append({**result.to_dict(), "symbol": pair, "lookback": carry_mod.REBALANCE_BARS})


def main() -> int:
    have = []
    rows, gaps = [], []
    for symbol in pm.CROSS_ASSET:
        try:
            closes = closes_for(symbol)
        except Exception as exc:                       # a dead symbol is a gap, not a zero
            gaps.append({"symbol": symbol, "reason": type(exc).__name__})
            continue
        if len(closes) < 600:
            gaps.append({"symbol": symbol, "reason": f"only {len(closes)} bars"})
            continue
        trials = [pm.evaluate_tsmom(closes, lb, trial_srs=[0.0]).sharpe
                  for lb in pm.PREMISES[0].lookbacks]
        for lb in pm.PREMISES[0].lookbacks:
            res = pm.evaluate_tsmom(closes, lb, trial_srs=trials).to_dict()
            res["symbol"] = symbol
            res["lookback"] = lb
            rows.append(res)
    carry_rows(rows, gaps)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    record = {"run": stamp, "premises": ["tsmom", "carry"], "rows": rows, "gaps": gaps,
              "symbols_tested": len({r["symbol"] for r in rows})}
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    best = max(rows, key=lambda r: r["dsr"], default=None)
    passed = [r for r in rows if r["dsr"] > 0.95 and r["pf"] > 1.3]
    print(f"OK {stamp} · {len(rows)} evaluations · {len(gaps)} gaps · "
          f"best {best['symbol'] if best else '-'} ({best['key'] if best else '-'}) "
          f"DSR {best['dsr'] if best else 0} · passing the gate: {len(passed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
