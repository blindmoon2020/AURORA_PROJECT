"""Build a client PDF from a JSON file: the path a non-Python host uses too.

    python3 scripts/make_report.py examples/report.json out/report.pdf
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aurora.reports import client_report  # noqa: E402
from aurora.risk import report as risk_report  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print("usage: make_report.py <input.json> <output.pdf>")
        return 2
    payload = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    weights = {a["symbol"]: float(a.get("weight", 0)) for a in payload["allocations"]}
    risk = risk_report.build(weights) if payload.get("include_risk", True) else None
    document = client_report.render_html(payload.get("client", "مشتری"),
                                         payload.get("currency", "IRR"),
                                         float(payload.get("capital", 0)),
                                         payload["allocations"], risk,
                                         payload.get("date_fa", ""))
    result = client_report.to_pdf(document, argv[2])
    print(f"OK {result['path']} · {result['bytes']} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
