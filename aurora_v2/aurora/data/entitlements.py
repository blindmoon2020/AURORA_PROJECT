"""Data entitlement, territory and retention, adopted from NEXORA's 0002/0008 migrations.

A wealth platform cannot store or resell what its licence does not allow, and cannot keep it
longer than the licence permits. This module makes the licence a runtime fact rather than a line
in a contract: every source declares its allowed territories and retention, and a request from a
territory the licence excludes is refused before the data is served.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence


@dataclass(frozen=True)
class Entitlement:
    source: str
    territories: Sequence[str]          # ISO alpha-2 codes, or ("*",) for global
    retention_days: int
    redistribution: bool = False
    note: str = ""

    def allows(self, territory: str) -> bool:
        code = (territory or "").upper()
        return "*" in self.territories or code in {t.upper() for t in self.territories}

    def to_dict(self) -> Dict[str, object]:
        return {"source": self.source, "territories": list(self.territories),
                "retention_days": self.retention_days, "redistribution": self.redistribution,
                "note": self.note}


# The honest state of our current free sources: public, global, no redistribution right.
REGISTRY: Dict[str, Entitlement] = {
    "yahoo": Entitlement("yahoo", ("*",), retention_days=3650, redistribution=False,
                         note="داده عمومی برای استفاده شخصی؛ بازفروش مجاز نیست"),
    "fred": Entitlement("fred", ("*",), retention_days=3650, redistribution=True,
                        note="داده عمومی؛ انتشار با ذکر منبع مجاز است"),
    "tsetmc": Entitlement("tsetmc", ("IR",), retention_days=1825, redistribution=False,
                          note="بورس تهران؛ استفاده برای مشتری مقیم ایران"),
    "eodhd": Entitlement("eodhd", ("*",), retention_days=1825, redistribution=False,
                         note="پلن پولی؛ بازتوزیع فقط با مجوز جداگانه"),
    "norgate": Entitlement("norgate", ("*",), retention_days=3650, redistribution=False,
                           note="پنل بدون سوگیری بقا؛ ذخیره محلی مجاز، بازتوزیع نه"),
}


class EntitlementError(PermissionError):
    pass


def require(source: str, territory: str, for_redistribution: bool = False) -> Entitlement:
    """Refuses with a reason, not a bare False: the caller must be able to tell the client why."""
    entry = REGISTRY.get(source)
    if entry is None:
        raise EntitlementError(f"منبع ناشناخته: {source}")
    if not entry.allows(territory):
        raise EntitlementError(
            f"مجوز {source} برای منطقه {territory} صادر نشده است")
    if for_redistribution and not entry.redistribution:
        raise EntitlementError(f"مجوز {source} اجازه بازتوزیع نمی‌دهد")
    return entry


def retention_cutoff(source: str, now_ts: int) -> int:
    """Oldest timestamp that may still be stored for this source."""
    entry = REGISTRY[source]
    return int(now_ts) - entry.retention_days * 86400


def purge_list(sources: Optional[Sequence[str]] = None) -> List[Dict[str, object]]:
    """The retention rules a scheduled job must enforce, in one place."""
    names = sources or list(REGISTRY)
    return [{"source": n, "retention_days": REGISTRY[n].retention_days,
             "redistribution": REGISTRY[n].redistribution} for n in names]
