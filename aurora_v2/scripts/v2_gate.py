"""Write docs/V2_GATE.md from the paper ledger named on the command line.

The V2 gate does not run on backtest output; it runs on the append-only paper
ledger (`journal/paper_ledger.jsonl` by default). This script replays that
ledger into a summary, applies the three conditions fixed in
`docs/vision/AURORA_VISION_v1.3.md` §4, writes the generated Persian report to
`docs/V2_GATE.md`, and prints one line per condition plus the verdict. A
condition with no data behind it prints as `unmeasured`, which is never a pass;
a broken hash chain prints the first bad record index and blocks approval.

    python3 scripts/v2_gate.py [path/to/paper_ledger.jsonl]
"""
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurora.execution.paper_ledger import PaperLedger
from aurora.governance import v2_gate


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    arg = sys.argv[1] if len(sys.argv) > 1 else "journal/paper_ledger.jsonl"
    ledger_path = Path(arg)
    if not ledger_path.is_absolute():
        ledger_path = root / ledger_path

    summary = PaperLedger(ledger_path).replay()
    # The generated report is committed, so it must not carry an absolute path from whichever
    # machine ran it: show the ledger relative to the repository when it lives inside it.
    try:
        display = str(Path(summary.path).relative_to(root)) if summary.path else summary.path
    except ValueError:
        display = summary.path
    if display != summary.path:
        summary = replace(summary, path=display)
    report = v2_gate.evaluate(summary)

    target = root / "docs/V2_GATE.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(v2_gate.render_markdown(report), encoding="utf-8")

    for condition in report.conditions:
        detail = f" [{condition.detail}]" if condition.detail else ""
        print(f"{condition.key}: {condition.status}{detail} (bar: {condition.bar})")
    chain = ("intact" if summary.chain_broken is None
             else f"BROKEN at record {summary.chain_broken}")
    print(f"chain: {chain}")
    print(f"verdict: {'approved' if report.approved else 'rejected'} — "
          f"wrote {target.relative_to(root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())