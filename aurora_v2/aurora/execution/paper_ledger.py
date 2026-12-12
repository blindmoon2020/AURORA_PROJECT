"""An append-only, hash-chained ledger of paper-trading sessions.

The V2 gate (docs/vision/AURORA_VISION_v1.3.md, section 4) promotes a strategy to
proven paper execution, and eventually to real capital, on evidence that only a
running paper session can produce: elapsed time, measured slippage against the
model's assumption, and a journal that matches the statement. Evidence a caller
can edit after the fact is not evidence, so every record is chained to its
predecessor with sha-256 over the canonical JSON of the record plus the previous
hash. Rewriting history then either breaks the chain at a visible index or
requires rewriting every record after the edit, and `verify_chain` reports the
first record where the chain no longer holds.

Design rules, inherited from the V1 gate:

* The ledger never invents numbers. A missing file replays to an empty summary,
  not an exception, because "nothing has happened yet" is a fact the gate must
  see and report as unmeasured — never as a pass.
* Slippage is signed the way a trader feels it: positive means filled worse than
  the decision price, whether the order was a buy or a sell. The arithmetic is
  reused from `aurora.calibration.slippage_bps` so the paper session and the
  cost calibration cannot drift apart.
* A fill that did not match its broker statement is kept and counted against
  reconciliation; deleting it would be exactly the quiet edit the chain exists
  to catch.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union

from ..calibration import slippage_bps

__all__ = ["DecisionRecord", "FillRecord", "LedgerSummary", "PaperLedger",
           "canonical_json", "record_hash", "verify_records", "GENESIS"]

# The `prev_hash` of the first record: there is nothing before the first record.
GENESIS = ""

# One record per line; the line is the canonical JSON of the record.
KIND_DECISION = "decision"
KIND_FILL = "fill"


@dataclass(frozen=True)
class DecisionRecord:
    """What the strategy decided, before any fill existed.

    `model_cost_bps` is the cost the model *assumed* when it made the decision.
    The V2 gate compares the slippage actually measured on the fills against
    this assumption, so it must travel with the decision, not live in a config
    file that can be quietly changed after the session.
    """

    ts: str
    symbol: str
    side: str                 # "buy" or "sell"
    decision_price: float
    quantity: float
    model_cost_bps: float
    order_id: str = ""


@dataclass(frozen=True)
class FillRecord:
    """One paper fill. `statement_match` is None until the statement was checked."""

    ts: str
    order_id: str
    fill_price: float
    quantity: float
    statement_match: Optional[bool] = None


@dataclass(frozen=True)
class LedgerSummary:
    """Everything the V2 gate reads from one paper session.

    All values come from the ledger only. A field that could not be measured is
    None: no fills means no mean slippage, no decisions means no model bps, and
    the gate reports those conditions as unmeasured rather than guessing.
    """

    path: str = ""
    session_start_ts: Optional[str] = None
    days_elapsed: Optional[float] = None
    decisions: int = 0
    fills: int = 0
    filled_ratio: float = 0.0
    mean_slippage_bps: Optional[float] = None
    model_bps: Optional[float] = None
    slippage_deviation_pct: Optional[float] = None
    reconciliation_pct: Optional[float] = None
    chain_broken: Optional[int] = None   # first record whose hash/link fails, None if intact

    @classmethod
    def empty(cls, path: str = "") -> "LedgerSummary":
        """The summary of a ledger that has no records yet — a fact, not an error."""
        return cls(path=path)

    def as_dict(self) -> Dict[str, object]:
        return dict(asdict(self))


def canonical_json(payload: Dict[str, object]) -> str:
    """One byte string per payload: sorted keys, no spaces, no escape games."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def record_hash(record: Dict[str, object], prev_hash: str) -> str:
    """sha-256 over the canonical JSON of the record (without its hash) + previous hash.

    The stored `hash` field and the stored `prev_hash` field are both excluded
    from the body: the hash is what we are computing, and the linkage is taken
    from the caller's trusted `prev_hash`, so a tampered `prev_hash` field shows
    up as a mismatch instead of validating itself.
    """
    body = {k: v for k, v in record.items() if k not in ("hash", "prev_hash")}
    body["prev_hash"] = prev_hash
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


def verify_records(records: Sequence[Optional[Dict[str, object]]]) -> Optional[int]:
    """Index of the first broken record (bad JSON, bad hash, or broken link), else None."""
    prev = GENESIS
    for index, record in enumerate(records):
        if record is None:
            return index
        expected = record_hash(record, prev)
        if record.get("hash") != expected:
            return index
        prev = record["hash"]
    return None


def _iso(ts: Union[str, datetime]) -> str:
    if isinstance(ts, datetime):
        return ts.isoformat()
    return str(ts)


def _parse_ts(value: object) -> Optional[datetime]:
    """Parse to UTC, or None. Mixed timezone offsets must not crash the summary."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class PaperLedger:
    """An append-only JSONL ledger. There is no update and no delete method on purpose."""

    def __init__(self, path: Union[str, Path]) -> None:
        self.path = Path(path)

    # ------------------------------------------------------------------ write

    def _scan(self) -> Tuple[str, int]:
        """The current tip hash and record count, read from the file as it is."""
        tip, count = GENESIS, 0
        if self.path.exists():
            with self.path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    if not line.strip():
                        continue
                    count += 1
                    try:
                        tip = json.loads(line).get("hash", tip)
                    except json.JSONDecodeError:
                        pass
        return tip, count

    def _append(self, payload: Dict[str, object]) -> Dict[str, object]:
        tip, _ = self._scan()
        body = dict(payload)
        body["prev_hash"] = tip
        body["hash"] = record_hash(body, tip)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(canonical_json(body) + "\n")
        return body

    def append_decision(self, ts: Union[str, datetime], symbol: str, side: str,
                        decision_price: float, quantity: float, model_cost_bps: float,
                        order_id: str = "") -> DecisionRecord:
        """Append one decision. An empty order_id gets a sequential id, so fills can link."""
        _, count = self._scan()
        record = DecisionRecord(_iso(ts), str(symbol), str(side), float(decision_price),
                                float(quantity), float(model_cost_bps),
                                order_id or f"D{count + 1:06d}")
        self._append({"type": KIND_DECISION, **asdict(record)})
        return record

    def append_fill(self, ts: Union[str, datetime], order_id: str, fill_price: float,
                    quantity: float,
                    statement_match: Optional[bool] = None) -> FillRecord:
        """Append one fill. `statement_match` stays None until the statement was checked."""
        record = FillRecord(_iso(ts), str(order_id), float(fill_price), float(quantity),
                            statement_match if statement_match is None
                            else bool(statement_match))
        self._append({"type": KIND_FILL, **asdict(record)})
        return record

    # ------------------------------------------------------------------- read

    def read_records(self) -> List[Optional[Dict[str, object]]]:
        """Every non-empty line, parsed. An unparsable line stays as None at its index."""
        if not self.path.exists():
            return []
        records: List[Optional[Dict[str, object]]] = []
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    records.append(None)
        return records

    def verify_chain(self) -> Optional[int]:
        """The index of the first broken record, or None when the chain is intact."""
        return verify_records(self.read_records())

    def replay(self) -> LedgerSummary:
        """Replay the whole session into the summary the V2 gate evaluates.

        Integrity is part of the summary: `chain_broken` is computed here so a
        caller cannot evaluate a tampered ledger by forgetting to check it.
        """
        records = self.read_records()
        chain_broken = verify_records(records)

        decisions_by_order: Dict[str, Dict[str, object]] = {}
        model_sum, n_decisions = 0.0, 0
        n_fills, n_matched = 0, 0
        slippages: List[float] = []
        start_ts: Optional[str] = None
        first: Optional[datetime] = None
        last: Optional[datetime] = None

        for record in records:
            if record is None:
                continue
            ts = record.get("ts")
            moment = _parse_ts(ts)
            if moment is not None:
                if first is None:
                    first = moment
                    start_ts = str(ts)
                last = moment
            if record.get("type") == KIND_DECISION:
                n_decisions += 1
                try:
                    model_sum += float(record.get("model_cost_bps") or 0.0)
                except (TypeError, ValueError):
                    pass
                order_id = record.get("order_id")
                if order_id:
                    decisions_by_order[str(order_id)] = record
            elif record.get("type") == KIND_FILL:
                n_fills += 1
                if record.get("statement_match") is True:
                    n_matched += 1
                decision = decisions_by_order.get(str(record.get("order_id")))
                if decision is not None:
                    try:
                        slippages.append(slippage_bps(
                            float(decision["decision_price"]),
                            float(record["fill_price"]),
                            decision.get("side") == "buy"))
                    except (KeyError, TypeError, ValueError):
                        pass  # a malformed pair is skipped, never invented

        days_elapsed: Optional[float] = None
        if first is not None and last is not None:
            days_elapsed = (last - first).total_seconds() / 86400.0

        mean_slippage = sum(slippages) / len(slippages) if slippages else None
        model_bps = model_sum / n_decisions if n_decisions else None
        deviation: Optional[float] = None
        if mean_slippage is not None and model_bps not in (None, 0.0):
            deviation = abs(mean_slippage - model_bps) / model_bps * 100.0
        reconciliation = 100.0 * n_matched / n_fills if n_fills else None

        return LedgerSummary(
            path=str(self.path),
            session_start_ts=start_ts,
            days_elapsed=days_elapsed,
            decisions=n_decisions,
            fills=n_fills,
            filled_ratio=n_fills / n_decisions if n_decisions else 0.0,
            mean_slippage_bps=mean_slippage,
            model_bps=model_bps,
            slippage_deviation_pct=deviation,
            reconciliation_pct=reconciliation,
            chain_broken=chain_broken,
        )