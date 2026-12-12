"""Bridge the broker's statement to our hash-chained paper ledger.

The statement is the broker's record, not ours. That asymmetry is the whole
point of the V2 reconciliation condition: the journal can say whatever it
likes, but only the broker's fill file says what actually executed, at what
price, and in what size. This module is the one place where the two meet:

* `parse_statement` turns a broker CSV into plain `BrokerFill` values — nothing
  is invented, nothing is smoothed, and a malformed row is an error, never a
  guess.
* `ingest` appends each fill to the `PaperLedger` and stamps it with
  `statement_match`: True only when a decision with the same order id, side and
  quantity exists on the ledger. The price difference between the decision and
  the fill is the slippage the gate measures, so it must NOT take part in
  matching; a fill at a terrible price is still the same fill.
* A fill whose order id is already on the ledger is reported as a duplicate and
  skipped, so importing the same statement twice cannot double-count a fill.
  A fill that matches no decision is still appended — with `statement_match`
  False — and counted against reconciliation; deleting it would be exactly the
  quiet edit the hash chain exists to catch.
"""
from __future__ import annotations

import csv
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from .paper_ledger import KIND_DECISION, KIND_FILL, PaperLedger

__all__ = ["BrokerFill", "IngestReport", "parse_statement", "ingest",
           "STATEMENT_COLUMNS"]

# The six documented columns of a broker statement, in the order the owner's
# demo broker writes them. Extra columns in a real export are ignored.
STATEMENT_COLUMNS = ("order_id", "symbol", "side", "fill_price", "quantity", "ts")

# Quantities must agree to the last bit; the fill price is free to differ.
_QUANTITY_TOLERANCE = 1e-9

# The break line for a fill that matched no decision on the ledger.
BREAK_LINE = "order {order_id}: تصمیم متناظر با همان نماد/سو/مقدار یافت نشد"

_BOM = "\ufeff"


@dataclass(frozen=True)
class BrokerFill:
    """One fill exactly as the broker reported it. `ts` is the ISO string as given."""

    order_id: str
    symbol: str
    side: str        # "buy" or "sell", normalised to lower case
    fill_price: float
    quantity: float
    ts: str


@dataclass
class IngestReport:
    """What one statement import did to the ledger — nothing is hidden here."""

    appended: int = 0
    matched: int = 0
    breaks: List[str] = field(default_factory=list)
    duplicates: List[str] = field(default_factory=list)


def _cell(row: List[str], columns: Dict[str, int], name: str, data_row: int) -> str:
    """The stripped value of one required column, or a ValueError naming the row."""
    index = columns[name]
    if index >= len(row):
        raise ValueError(f"data row {data_row}: column {name} is missing")
    value = row[index].strip()
    if not value:
        raise ValueError(f"data row {data_row}: column {name} is empty")
    return value


def _number(row: List[str], columns: Dict[str, int], name: str, data_row: int) -> float:
    value = _cell(row, columns, name, data_row)
    try:
        number = float(value)
    except ValueError:
        raise ValueError(f"data row {data_row}: column {name} is not a number: "
                         f"{value!r}") from None
    if not math.isfinite(number):
        # NaN or inf would poison the slippage arithmetic downstream; it is a
        # malformed value, not a value.
        raise ValueError(f"data row {data_row}: column {name} is not a finite "
                         f"number: {value!r}")
    return number


def _parse_row(row: List[str], columns: Dict[str, int], data_row: int) -> BrokerFill:
    order_id = _cell(row, columns, "order_id", data_row)
    symbol = _cell(row, columns, "symbol", data_row)
    side = _cell(row, columns, "side", data_row).lower()
    if side not in ("buy", "sell"):
        raise ValueError(f"data row {data_row}: side must be buy or sell, got {side!r}")
    fill_price = _number(row, columns, "fill_price", data_row)
    quantity = _number(row, columns, "quantity", data_row)
    ts = _cell(row, columns, "ts", data_row)
    return BrokerFill(order_id, symbol, side, fill_price, quantity, ts)


def parse_statement(text: str) -> List[BrokerFill]:
    """Parse a broker statement CSV into fills.

    The header row names the columns; names are case-insensitive, surrounding
    spaces and a UTF-8 BOM are tolerated, and extra columns are ignored. Any
    malformed or missing value raises a `ValueError` naming the 1-based number
    of the data row (the first row after the header is data row 1), because a
    quiet skip would be a fabricated reconciliation.
    """
    if not text or not text.strip():
        raise ValueError("statement is empty: there is nothing to import")
    text = text.lstrip(_BOM)

    rows = list(csv.reader(text.splitlines()))

    header: Optional[List[str]] = None
    header_index = 0
    for index, row in enumerate(rows):
        if any(cell.strip() for cell in row):
            header, header_index = row, index
            break
    if header is None:
        raise ValueError("statement has no header row")

    columns: Dict[str, int] = {}
    for index, cell in enumerate(header):
        name = cell.strip().lstrip(_BOM).lower()
        if name and name not in columns:
            columns[name] = index
    missing = [name for name in STATEMENT_COLUMNS if name not in columns]
    if missing:
        raise ValueError("statement header is missing required columns: "
                         + ", ".join(missing))

    fills: List[BrokerFill] = []
    for data_row, row in enumerate(rows[header_index + 1:], start=1):
        if not any(cell.strip() for cell in row):
            continue
        fills.append(_parse_row(row, columns, data_row))
    return fills


def _decision_matches(decision: Optional[Dict[str, object]], fill: BrokerFill) -> bool:
    """Same order id, same side, same quantity. The price is deliberately absent:
    its difference from the decision price is the slippage, which the gate must
    measure rather than pre-judge here."""
    if decision is None:
        return False
    if str(decision.get("side", "")).strip().lower() != fill.side:
        return False
    try:
        quantity = float(decision.get("quantity"))
    except (TypeError, ValueError):
        return False
    return abs(quantity - fill.quantity) <= _QUANTITY_TOLERANCE


def ingest(ledger: PaperLedger, fills: Sequence[BrokerFill]) -> IngestReport:
    """Append the statement's fills to the ledger, matching each to its decision.

    Idempotent by construction: an order id already on the ledger (from an
    earlier import or from earlier in this same statement) is a duplicate, is
    reported as such, and is never appended twice. Unmatched fills are still
    appended with `statement_match` False so the reconciliation condition sees
    them and fails honestly.
    """
    records = [record for record in ledger.read_records() if record]
    decisions: Dict[str, Dict[str, object]] = {}
    seen_orders = set()
    for record in records:
        order_id = record.get("order_id")
        if not order_id:
            continue
        if record.get("type") == KIND_DECISION:
            decisions[str(order_id)] = record
        elif record.get("type") == KIND_FILL:
            seen_orders.add(str(order_id))

    report = IngestReport()
    for fill in fills:
        if fill.order_id in seen_orders:
            report.duplicates.append(fill.order_id)
            continue
        matched = _decision_matches(decisions.get(fill.order_id), fill)
        ledger.append_fill(fill.ts, fill.order_id, fill.fill_price, fill.quantity,
                           statement_match=matched)
        seen_orders.add(fill.order_id)
        report.appended += 1
        if matched:
            report.matched += 1
        else:
            report.breaks.append(BREAK_LINE.format(order_id=fill.order_id))
    return report