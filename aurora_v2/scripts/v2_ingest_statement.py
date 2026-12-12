"""Import a broker statement into the paper ledger, then re-run the V2 gate.

A statement is the broker's record, not ours. Our journal can claim anything;
the CSV the broker exports is the only record of what actually executed, so
this script is the bridge between the two: it parses the statement
(`aurora.execution.statement.parse_statement`), appends every fill to the
hash-chained paper ledger with a `statement_match` flag
(`aurora.execution.statement.ingest`), replays the ledger through the V2 gate
and rewrites `docs/V2_GATE.md` exactly as `scripts/v2_gate.py` does. Re-importing
the same statement appends nothing: order ids already on the ledger are
duplicates, which keeps the ledger idempotent across retries and restarts.

Unmatched fills (no decision with the same order id, side and quantity) are
loud on purpose: each one prints a break line and the script exits with code 2,
because a broken import must never look like a clean one.

    python3 scripts/v2_ingest_statement.py <statement.csv> [--ledger journal/paper_ledger.jsonl]
"""
import argparse
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurora.execution.paper_ledger import PaperLedger
from aurora.execution.statement import ingest, parse_statement
from aurora.governance import v2_gate

DEFAULT_LEDGER = "journal/paper_ledger.jsonl"


def _relative_summary(summary, root: Path):
    """Show the ledger path relative to the repository, like scripts/v2_gate.py.

    The generated report is committed, so it must not carry an absolute path
    from whichever machine ran the import.
    """
    try:
        display = (str(Path(summary.path).relative_to(root))
                   if summary.path else summary.path)
    except ValueError:
        display = summary.path
    if display != summary.path:
        summary = replace(summary, path=display)
    return summary


def main(argv=None) -> int:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description="Import a broker statement CSV into the paper ledger and "
                    "re-run the V2 gate.")
    parser.add_argument("statement", type=Path,
                        help="broker statement CSV with columns "
                             "order_id,symbol,side,fill_price,quantity,ts")
    parser.add_argument("--ledger", default=DEFAULT_LEDGER,
                        help=f"path to the paper ledger (default: {DEFAULT_LEDGER})")
    args = parser.parse_args(argv)

    ledger_path = Path(args.ledger)
    if not ledger_path.is_absolute():
        ledger_path = root / ledger_path

    fills = parse_statement(args.statement.read_text(encoding="utf-8-sig"))
    ledger = PaperLedger(ledger_path)
    report = ingest(ledger, fills)

    for order_id in report.duplicates:
        print(f"duplicate: order {order_id} is already on the ledger — skipped")
    for break_line in report.breaks:
        print(f"break: {break_line}")
    print(f"ingest: appended={report.appended} matched={report.matched} "
          f"breaks={len(report.breaks)} duplicates={len(report.duplicates)}")

    summary = _relative_summary(ledger.replay(), root)
    gate_report = v2_gate.evaluate(summary)
    for condition in gate_report.conditions:
        detail = f" [{condition.detail}]" if condition.detail else ""
        print(f"{condition.key}: {condition.status}{detail} (bar: {condition.bar})")
    chain = ("intact" if summary.chain_broken is None
             else f"BROKEN at record {summary.chain_broken}")
    print(f"chain: {chain}")

    target = root / "docs/V2_GATE.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(v2_gate.render_markdown(gate_report), encoding="utf-8")

    print(f"verdict: {'approved' if gate_report.approved else 'rejected'} — "
          f"wrote {target.relative_to(root)}")
    # A statement with unmatched fills exits loudly: a broken import must not
    # look like a clean one.
    return 2 if report.breaks else 0


if __name__ == "__main__":
    raise SystemExit(main())