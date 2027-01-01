"""The real trading journal: stored per user, exportable to Excel.

A journal that lives only in the browser is a notebook that disappears with the cache. Entries are
stored against the account that owns them, and the export is a real .xlsx (not a CSV renamed), so
the file opens in Excel with typed columns and no import wizard.

The xlsx writer is deliberately small: a workbook is a zip of XML parts, and writing those parts
directly keeps the project's zero-dependency promise while producing a file Excel accepts.
"""
from __future__ import annotations

import io
import json
import time
import zipfile
from typing import Any, Dict, List, Optional

from aurora.data.db import Database

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS trade_journal (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT NOT NULL,
        opened_ts INTEGER NOT NULL,
        closed_ts INTEGER,
        symbol TEXT NOT NULL,
        side TEXT NOT NULL,
        units REAL NOT NULL,
        entry_price REAL NOT NULL,
        exit_price REAL,
        fees REAL NOT NULL DEFAULT 0,
        venue TEXT NOT NULL DEFAULT '',
        reason TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '',
        tags TEXT NOT NULL DEFAULT '[]'
    )""",
    "CREATE INDEX IF NOT EXISTS idx_journal_user ON trade_journal (user_id, opened_ts)",
)

COLUMNS = ["id", "opened", "closed", "symbol", "side", "units", "entry", "exit", "fees",
           "venue", "pnl", "return_pct", "reason", "notes", "tags"]


def _pnl(row: Dict[str, Any]) -> Optional[float]:
    exit_price = row.get("exit_price")
    if exit_price is None:
        return None
    direction = 1.0 if str(row["side"]).lower() in ("buy", "long") else -1.0
    return round(direction * (float(exit_price) - float(row["entry_price"])) * float(row["units"])
                 - float(row.get("fees") or 0), 4)


class JournalStore:
    def __init__(self, db: Database, clock=time.time) -> None:
        self.db = db
        self._clock = clock
        for statement in SCHEMA:
            db.execute(statement)

    # ------------------------------------------------------------------- writes
    def add(self, user_id: str, entry: Dict[str, Any]) -> Dict[str, Any]:
        user_id = str(user_id or "").strip().lower()
        if not user_id:
            raise ValueError("کاربر لازم است")
        symbol = str(entry.get("symbol") or "").strip().upper()
        side = str(entry.get("side") or "").strip().lower()
        if not symbol:
            raise ValueError("نماد لازم است")
        if side not in ("buy", "sell", "long", "short"):
            raise ValueError("جهت معامله باید خرید یا فروش باشد")
        try:
            units = float(entry.get("units"))
            entry_price = float(entry.get("entry_price"))
        except (TypeError, ValueError):
            raise ValueError("تعداد و قیمت ورود باید عدد باشند")
        if units <= 0 or entry_price <= 0:
            raise ValueError("تعداد و قیمت باید مثبت باشند")
        exit_price = entry.get("exit_price")
        exit_price = None if exit_price in (None, "") else float(exit_price)
        closed_ts = None if exit_price is None else int(entry.get("closed_ts") or self._clock())
        tags = entry.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        new_id = self.db.execute(
            "INSERT INTO trade_journal (user_id, opened_ts, closed_ts, symbol, side, units, "
            "entry_price, exit_price, fees, venue, reason, notes, tags) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (user_id, int(entry.get("opened_ts") or self._clock()), closed_ts, symbol, side,
             units, entry_price, exit_price, float(entry.get("fees") or 0),
             str(entry.get("venue") or ""), str(entry.get("reason") or ""),
             str(entry.get("notes") or ""), json.dumps(tags, ensure_ascii=False)))
        return self.get(user_id, int(new_id))

    def close(self, user_id: str, entry_id: int, exit_price: float,
              fees: Optional[float] = None) -> Dict[str, Any]:
        row = self.get(user_id, entry_id)
        self.db.execute(
            "UPDATE trade_journal SET exit_price = ?, closed_ts = ?, fees = COALESCE(?, fees) "
            "WHERE id = ? AND user_id = ?",
            (float(exit_price), int(self._clock()), fees, entry_id, str(user_id).lower()))
        return self.get(user_id, entry_id)

    def delete(self, user_id: str, entry_id: int) -> bool:
        self.db.execute("DELETE FROM trade_journal WHERE id = ? AND user_id = ?",
                        (entry_id, str(user_id).lower()))
        return True

    # -------------------------------------------------------------------- reads
    def get(self, user_id: str, entry_id: int) -> Dict[str, Any]:
        rows = self.db.query("SELECT * FROM trade_journal WHERE id = ? AND user_id = ?",
                             (entry_id, str(user_id).lower()))
        if not rows:
            raise KeyError("معامله یافت نشد")
        return self._decorate(dict(rows[0]))

    def list(self, user_id: str, limit: int = 500) -> List[Dict[str, Any]]:
        rows = self.db.query(
            "SELECT * FROM trade_journal WHERE user_id = ? ORDER BY opened_ts DESC LIMIT ?",
            (str(user_id).lower(), int(limit)))
        return [self._decorate(dict(r)) for r in rows]

    def summary(self, user_id: str) -> Dict[str, Any]:
        rows = self.list(user_id, limit=10_000)
        closed = [r for r in rows if r["pnl"] is not None]
        wins = [r for r in closed if r["pnl"] > 0]
        losses = [r for r in closed if r["pnl"] <= 0]
        gross_win = sum(r["pnl"] for r in wins)
        gross_loss = abs(sum(r["pnl"] for r in losses))
        return {"trades": len(rows), "closed": len(closed), "open": len(rows) - len(closed),
                "wins": len(wins), "losses": len(losses),
                "win_rate": round(len(wins) / len(closed), 4) if closed else None,
                "net_pnl": round(sum(r["pnl"] for r in closed), 4),
                "profit_factor": round(gross_win / gross_loss, 4) if gross_loss else None}

    @staticmethod
    def _decorate(row: Dict[str, Any]) -> Dict[str, Any]:
        row["pnl"] = _pnl(row)
        if row["pnl"] is not None and row["entry_price"]:
            cost = float(row["entry_price"]) * float(row["units"])
            row["return_pct"] = round(row["pnl"] / cost, 6) if cost else None
        else:
            row["return_pct"] = None
        try:
            row["tags"] = json.loads(row.get("tags") or "[]")
        except json.JSONDecodeError:
            row["tags"] = []
        return row


# --------------------------------------------------------------------- Excel
def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{value}"
    text = str(value)
    escaped = (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    return f'<c t="inlineStr"><is><t xml:space="preserve">{escaped}</t></is></c>'


def _sheet_xml(rows: List[Dict[str, Any]]) -> str:
    header = "".join(f'<c t="inlineStr"><is><t>{name}</t></is></c>' for name in COLUMNS)
    body = []
    for row in rows:
        cells = []
        for name in COLUMNS:
            value = row.get(name)
            if name == "tags" and isinstance(value, list):
                value = ", ".join(str(t) for t in value)
            cells.append(_cell(value))
        body.append(f"<row>{''.join(cells)}</row>")
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<row>{header}</row>{"".join(body)}</worksheet>')


def to_xlsx(rows: List[Dict[str, Any]], sheet_name: str = "Journal") -> bytes:
    """A minimal but valid .xlsx: [Content_Types].xml, workbook, one worksheet."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml",
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                    '<Default Extension="xml" ContentType="application/xml"/>'
                    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                    '</Types>')
        zf.writestr("_rels/.rels",
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                    '</Relationships>')
        zf.writestr("xl/workbook.xml",
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                    f'<sheets><sheet name="{sheet_name}" sheetId="1" r:id="rId1"/></sheets></workbook>')
        zf.writestr("xl/_rels/workbook.xml.rels",
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                    '</Relationships>')
        zf.writestr("xl/worksheets/sheet1.xml", _sheet_xml(rows))
    return buffer.getvalue()
