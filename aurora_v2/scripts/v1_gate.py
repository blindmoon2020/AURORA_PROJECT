"""Write docs/V1_GATE.md from the evidence each study recorded.

The numbers live in docs/v1_studies.json, each row naming the report it came from. This script
does not fetch data and does not re-run a study: it applies the fixed seven conditions to what
was measured and prints the verdict. A study that did not record a number is reported as
unmeasured, which is never the same as passing.

A study that names a pre-registration record gets its hash verified here; only then may its PBO
condition be reported as "not applicable — no search was made" instead of "not measured".

    python3 scripts/v1_gate.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurora.governance import studies as ledger, v1_gate


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    studies = ledger.load_ledger(root)
    reports = v1_gate.evaluate_all(studies)
    target = root / "docs/V1_GATE.md"
    target.write_text(v1_gate.render_markdown(reports), encoding="utf-8")

    approved = sum(1 for r in reports if r.approved)
    best = max(reports, key=lambda r: r.met)
    print(f"studies: {len(reports)} · approved for capital: {approved}")
    for r in reports:
        na = f", pbo n/a" if r.not_applicable() else ""
        print(f"  {r.study.key}: {r.met}/7 met, {r.measured}/7 measured{na}, "
              f"{'approved' if r.approved else 'rejected'}")
    print(f"best: {best.study.key} at {best.met}/7 — wrote {target.relative_to(root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
