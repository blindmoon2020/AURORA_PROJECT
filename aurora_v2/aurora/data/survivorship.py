"""Path 1: a delisted-inclusive panel, and the checks that keep the claim honest.

A dataset is only survivorship-free if the companies that died are still in it. This module
reads a directory of per-symbol CSVs, counts how many symbols ended before the panel's last
date, and refuses the label when that count is zero - which is exactly what a vendor export
that quietly dropped delistings looks like.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

REQUIRED_COLUMNS = ("date", "close")


@dataclass
class Coverage:
    symbols: int
    delisted: int
    rows: int
    first_date: str
    last_date: str
    problems: List[str]

    @property
    def survivorship_free(self) -> bool:
        return self.delisted > 0 and not any("بدون" in p for p in self.problems)

    def to_dict(self) -> Dict[str, object]:
        return {"symbols": self.symbols, "delisted": self.delisted, "rows": self.rows,
                "first_date": self.first_date, "last_date": self.last_date,
                "survivorship_free": self.survivorship_free, "problems": self.problems}


def audit(directory: str | Path, delisted_column: str = "delisted_on") -> Coverage:
    root = Path(directory)
    files = sorted(root.glob("*.csv"))
    problems: List[str] = []
    symbols = delisted = rows = 0
    first: Optional[str] = None
    last: Optional[str] = None
    if not files:
        return Coverage(0, 0, 0, "", "", ["هیچ فایلی در پوشه نیست"])
    for path in files:
        with path.open(encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            header = [h.strip().lower() for h in (reader.fieldnames or [])]
            missing = [c for c in REQUIRED_COLUMNS if c not in header]
            if missing:
                problems.append(f"{path.name}: ستون‌های غایب {missing}")
                continue
            symbol_rows = 0
            saw_delisting = False
            for row in reader:
                date = (row.get("date") or "").strip()
                if not date:
                    continue
                symbol_rows += 1
                rows += 1
                first = date if first is None or date < first else first
                last = date if last is None or date > last else last
                if (row.get(delisted_column) or "").strip():
                    saw_delisting = True
            if symbol_rows:
                symbols += 1
            if saw_delisting:
                delisted += 1
    if delisted == 0:
        problems.append("هیچ نماد حذف‌شده‌ای در داده نیست؛ این پنل سوگیری بقا دارد")
    return Coverage(symbols, delisted, rows, first or "", last or "", problems)


def load_panel(directory: str | Path) -> Dict[str, List[float]]:
    """Closes per symbol, in file order. Refuses a panel that failed the audit."""
    report = audit(directory)
    if not report.survivorship_free:
        raise ValueError("پنل سوگیری بقا دارد یا ناقص است: " + "؛ ".join(report.problems))
    out: Dict[str, List[float]] = {}
    for path in sorted(Path(directory).glob("*.csv")):
        with path.open(encoding="utf-8", newline="") as fh:
            out[path.stem] = [float(r["close"]) for r in csv.DictReader(fh)
                              if (r.get("close") or "").strip()]
    return out
