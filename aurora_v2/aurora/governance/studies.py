"""Load the study ledger, and decide once whether each pre-registration still verifies.

The gate accepts "no search was made, so PBO does not apply" only for a study whose locked
record still matches its hash. That check lives here — in one place — so the report, the script
and the tests cannot drift into three different versions of it.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import List

from ..research import prereg
from .v1_gate import StudyEvidence


def load_ledger(root: str | Path) -> List[StudyEvidence]:
    root = Path(root)
    rows = json.loads((root / "docs/v1_studies.json").read_text(encoding="utf-8"))
    locked = {r["key"]: r for r in
              json.loads((root / "docs/prereg.json").read_text(encoding="utf-8"))}
    studies: List[StudyEvidence] = []
    for row in rows:
        row = dict(row)
        key = row.pop("prereg", None)          # names the locked record; not part of the evidence
        if key and key in locked and prereg.verify(locked[key]):
            row["prereg_digest"] = locked[key]["digest"]
            row["prereg_verified"] = True
        studies.append(StudyEvidence(**row))
    return studies
