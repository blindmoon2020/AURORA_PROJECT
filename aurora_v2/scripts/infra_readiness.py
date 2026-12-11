"""Measure how ready this installation is to run, and write docs/INFRA_READINESS.md.

    python3 scripts/infra_readiness.py            # prints the score, writes the report
    python3 scripts/infra_readiness.py --strict   # exits 1 below the target

Every check is executed for real: the server boots on a temporary database, a user registers and
logs in over HTTP, the second factor is enrolled and confirmed with a real code, and the
research numbers are recomputed from the pinned dataset.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurora.ops import readiness


def main(argv) -> int:
    root = Path(__file__).resolve().parents[1]
    report = readiness.run(root)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    (root / "docs/INFRA_READINESS.md").write_text(report.render_markdown(stamp), encoding="utf-8")

    print(f"readiness: {report.score}/100 (target {readiness.TARGET}) — "
          f"{'ready' if report.ready else 'not ready'}")
    for check in report.checks:
        print(f"  {'ok  ' if check.passed else 'FAIL'} {check.key:12s} {check.weight:3d}  {check.detail}")
    print(f"wrote docs/INFRA_READINESS.md")
    if "--strict" in argv and not report.ready:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
