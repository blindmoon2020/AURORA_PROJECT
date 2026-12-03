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
from aurora.research import premises as pm

LEDGER = ROOT / "journal" / "research_ledger.jsonl"


def closes_for(symbol: str) -> list[float]:
    candles, _meta = yahoo.fetch_yahoo(symbol, interval="1d", range_="10y")
    return [c.close for c in candles]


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
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    record = {"run": stamp, "premise": "tsmom", "rows": rows, "gaps": gaps,
              "symbols_tested": len({r["symbol"] for r in rows})}
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    best = max(rows, key=lambda r: r["dsr"], default=None)
    print(f"OK {stamp} · {len(rows)} evaluations · {len(gaps)} gaps · "
          f"best {best['symbol'] if best else '-'} DSR {best['dsr'] if best else 0}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
