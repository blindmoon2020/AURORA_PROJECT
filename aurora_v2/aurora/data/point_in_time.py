"""Point-in-time data access, adopted from NEXORA's 0007 migration.

The most expensive bug in research is not a wrong formula, it is a number that did not exist yet
on the day the decision was made. A revised GDP figure, a restated earnings number, a price
published after the close: any of them turns a mediocre rule into a fake edge.

Every observation therefore carries `available_ts` (when a human could have known it) separately
from `period_ts` (what it describes). Reads take an `as_of` and see only what was available then.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional


@dataclass(frozen=True)
class Observation:
    key: str
    period_ts: int          # what the number describes
    available_ts: int       # when it became knowable
    value: float
    revision: int = 1
    source: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"key": self.key, "period_ts": self.period_ts, "available_ts": self.available_ts,
                "value": self.value, "revision": self.revision, "source": self.source}


class LookaheadError(RuntimeError):
    """Raised when a caller asks for a value that did not exist at the decision time."""


def as_of(observations: Iterable[Observation], decision_ts: int) -> List[Observation]:
    """The latest revision of each key that was available at `decision_ts`, in period order.

    Revisions of the same key are collapsed to the newest one available then, which is exactly
    what an analyst reading a terminal that day would have seen.
    """
    best: Dict[str, Observation] = {}
    for obs in observations:
        if obs.available_ts > decision_ts:
            continue
        current = best.get(obs.key)
        if current is None or (obs.available_ts, obs.revision) > (current.available_ts,
                                                                  current.revision):
            best[obs.key] = obs
    return sorted(best.values(), key=lambda o: (o.period_ts, o.key))


def value_at(observations: Iterable[Observation], key: str, decision_ts: int) -> Optional[float]:
    """One value as known then, or None. None means unknown, never zero."""
    chosen = [o for o in as_of(observations, decision_ts) if o.key == key]
    return chosen[0].value if chosen else None


def guard(observations: Iterable[Observation], decision_ts: int) -> List[Observation]:
    """Strict variant for tests and research runs: refuses the whole set if any row leaks future
    information, instead of quietly filtering it and hiding the mistake."""
    rows = list(observations)
    leaked = [o for o in rows if o.available_ts > decision_ts]
    if leaked:
        raise LookaheadError(
            f"{len(leaked)} مشاهده در زمان تصمیم در دسترس نبود: {leaked[0].key}")
    return rows


def series(observations: Iterable[Observation], key: str,
           decision_ts: int) -> List[float]:
    """A value series as it would have looked on the decision date, revision by revision."""
    rows = [o for o in observations if o.key == key and o.available_ts <= decision_ts]
    return [o.value for o in sorted(rows, key=lambda o: (o.period_ts, o.available_ts))]
