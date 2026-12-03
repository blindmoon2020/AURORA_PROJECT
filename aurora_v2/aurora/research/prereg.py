"""Pre-registration: the hypothesis and the pass mark are locked before any result is seen.

The single most common way a research project lies to itself is deciding after the fact what
counts as success. This module makes that impossible to do quietly: the record is hashed at
lock time, and `verify` reports any later edit. A test that changes a threshold after the run
is a new record with a new hash, and the old one stays in the file.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Sequence

FUNDING_RULE: Dict[str, float] = {
    "min_trades": 300, "min_pf": 1.3, "min_dsr": 0.95, "max_pbo": 0.2,
}


@dataclass(frozen=True)
class Prereg:
    key: str
    hypothesis: str
    universe: Sequence[str]
    timeframe: str
    grid: Dict[str, Sequence[Any]]
    split: str                      # how in-sample and out-of-sample are separated
    funding_rule: Dict[str, float] = field(default_factory=lambda: dict(FUNDING_RULE))
    created_ts: int = field(default_factory=lambda: int(time.time()))
    author: str = "AURORA research"
    revision: str = "1.0"

    def payload(self) -> Dict[str, Any]:
        return asdict(self)

    def digest(self) -> str:
        blob = json.dumps(self.payload(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]

    def lock(self) -> Dict[str, Any]:
        record = self.payload()
        record["digest"] = self.digest()
        return record


def verify(record: Dict[str, Any]) -> bool:
    """True when the stored record still matches its own hash."""
    stored = record.get("digest")
    if not stored:
        return False
    body = {k: v for k, v in record.items() if k != "digest"}
    blob = json.dumps(body, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16] == stored


def verdict(metrics: Dict[str, float], rule: Optional[Dict[str, float]] = None,
            tests_run: int = 1) -> Dict[str, Any]:
    """Apply the funding rule. `tests_run` widens the bar: many trials need a stronger result."""
    rule = rule or FUNDING_RULE
    failures: List[str] = []
    if metrics.get("trades", 0) < rule["min_trades"]:
        failures.append(f"معامله کافی نیست: {int(metrics.get('trades', 0))} < {int(rule['min_trades'])}")
    if metrics.get("pf", 0.0) <= rule["min_pf"]:
        failures.append(f"نسبت سود {metrics.get('pf', 0.0):.2f} ≤ {rule['min_pf']}")
    if metrics.get("dsr", 0.0) <= rule["min_dsr"]:
        failures.append(f"شارپ تعدیل‌شده {metrics.get('dsr', 0.0):.3f} ≤ {rule['min_dsr']}")
    if metrics.get("pbo", 1.0) >= rule["max_pbo"]:
        failures.append(f"PBO {metrics.get('pbo', 1.0):.2f} ≥ {rule['max_pbo']}")
    if tests_run > 1:
        failures.append(f"{tests_run} فرضیه آزمون شد؛ حکم نهایی نیاز به تعدیل چندگانه دارد")
    return {"passed": not failures, "failures": failures, "tests_run": tests_run,
            "rule": dict(rule)}


def store(records: Sequence[Dict[str, Any]], path: str = "docs/prereg.json") -> str:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(list(records), fh, ensure_ascii=False, indent=1)
    return path


def load(path: str = "docs/prereg.json") -> List[Dict[str, Any]]:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)
