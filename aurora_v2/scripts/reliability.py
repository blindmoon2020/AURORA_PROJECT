"""Report the questionnaire's internal consistency, or say plainly that there is not enough data.

The panel review (docs/PANEL_REVIEW_v1.md, W09) asked for Cronbach's alpha. Computing it is the
easy half; the easy way to fake it is to compute it on a handful of rows and print a confident
number. This script refuses that: below ``MIN_RESPONDENTS`` it prints one line saying alpha is not
reported and exits successfully, because "not enough responses yet" is a valid, honest state.

    python3 scripts/reliability.py [journal/psy_responses.jsonl]

Each line of the input is ``{"ts": 1796967914, "items": {"q1": 4, "q2": 3, ...}}``. Respondents
who skipped an item are dropped per dimension (complete-case), never imputed: alpha compares item
variances within the same people, so filling a blank would manufacture the consistency it measures.
"""
import json
import sys
from pathlib import Path
from typing import Dict, List, Mapping, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurora.advice import reliability

DEFAULT_PATH = "journal/psy_responses.jsonl"


def insufficient_message(n: int) -> str:
    """The one line the script prints when a coefficient would be noise dressed as evidence."""
    return (f"داده کافی نیست (n={n}، حداقل {reliability.MIN_RESPONDENTS}) — "
            "آلفا گزارش نمی‌شود")


def load_records(path: str | Path) -> List[Dict[str, float]]:
    """Read responses; a missing file is zero responses, not an error."""
    target = Path(path)
    if not target.exists():
        return []
    records: List[Dict[str, float]] = []
    for line in target.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        payload = json.loads(line)
        items = payload.get("items", payload)
        if isinstance(items, Mapping):
            records.append(dict(items))
    return records


def item_order(records: Sequence[Mapping[str, float]]) -> List[str]:
    """Every item that at least one respondent answered, in the questionnaire's own order."""
    seen = {key for record in records for key in record}
    mapping = reliability.item_dimension_map()
    ordered = [key for key in mapping if key in seen]
    ordered += sorted(key for key in seen if key not in mapping)
    return ordered


def _alpha_or_none(records: Sequence[Mapping[str, float]], keys: Sequence[str]) -> float | None:
    rows = reliability.complete_rows(records, keys)
    if len(rows) < reliability.MIN_RESPONDENTS:
        return None
    return reliability.cronbach_alpha(rows)


def report(records: Sequence[Mapping[str, float]], stream=None) -> int:
    """Print the coefficient per dimension, or the explicit insufficient-data line. Always 0."""
    out = stream or sys.stdout
    n = len(records)
    if n < reliability.MIN_RESPONDENTS:
        print(insufficient_message(n), file=out)
        return 0

    keys = item_order(records)
    overall = _alpha_or_none(records, keys)
    if overall is None:
        print(insufficient_message(0), file=out)
        return 0

    print(f"پاسخ‌دهنده: {n} · آیتم: {len(keys)}", file=out)
    print(f"{'بُعد':<20}{'آیتم':>6}{'n':>6}{'آلفا':>9}  تفسیر", file=out)
    print("-" * 58, file=out)
    print(f"{'کل پرسشنامه':<20}{len(keys):>6}{n:>6}{overall:>9.3f}  "
          f"{reliability.interpret(overall)}", file=out)
    for dimension in reliability.ALL_DIMENSIONS:
        dim_keys = [key for key in keys
                    if reliability.item_dimension_map().get(key) == dimension]
        if len(dim_keys) < reliability.MIN_ITEMS:
            print(f"{dimension:<20}{len(dim_keys):>6}{'-':>6}{'-':>9}  آیتم کافی ندارد", file=out)
            continue
        rows = reliability.complete_rows(records, dim_keys)
        alpha = reliability.cronbach_alpha(rows) if len(rows) >= 2 else None
        if alpha is None:
            print(f"{dimension:<20}{len(dim_keys):>6}{len(rows):>6}{'-':>9}  داده کافی نیست",
                  file=out)
            continue
        print(f"{dimension:<20}{len(dim_keys):>6}{len(rows):>6}{alpha:>9.3f}  "
              f"{reliability.interpret(alpha)}", file=out)
    print("", file=out)
    print("آلفای زیر ۰.۷ نقص ابزار است، نه چیزی که به «تقریباً قابل قبول» گرد شود.", file=out)
    return 0


def main(argv: Sequence[str]) -> int:
    path = argv[1] if len(argv) > 1 else DEFAULT_PATH
    return report(load_records(path))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
