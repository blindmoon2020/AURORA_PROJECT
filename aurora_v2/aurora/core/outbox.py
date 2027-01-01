"""Transactional outbox with quarantine, adopted from NEXORA and made SQLite-native.

NEXORA's 0013/0019 migrations solve a problem AURORA had without naming it: an event that is
written to the database but never delivered, or delivered twice. The rule is that the business row
and the event are written in the *same* transaction, and a worker claims the event with a lease so
two workers cannot both act on it. After repeated failures the event goes to quarantine instead of
retrying forever, because an infinite retry is a silent outage.

Nothing here dispatches an order. It moves messages.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from aurora.data.db import Database

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS outbox (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        topic TEXT NOT NULL,
        payload TEXT NOT NULL,
        created_ts INTEGER NOT NULL,
        available_ts INTEGER NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        lease_until INTEGER NOT NULL DEFAULT 0,
        claimed_by TEXT,
        delivered_ts INTEGER,
        quarantined_ts INTEGER,
        last_error TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS idx_outbox_ready ON outbox (delivered_ts, quarantined_ts, available_ts)",
    """CREATE TABLE IF NOT EXISTS outbox_quarantine (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        outbox_id INTEGER NOT NULL,
        topic TEXT NOT NULL,
        payload TEXT NOT NULL,
        attempts INTEGER NOT NULL,
        last_error TEXT,
        quarantined_ts INTEGER NOT NULL
    )""",
)

MAX_ATTEMPTS = 5


@dataclass
class Message:
    id: int
    topic: str
    payload: Dict[str, Any]
    attempts: int


class Outbox:
    def __init__(self, db: Database, clock=time.time) -> None:
        self.db = db
        self._clock = clock
        for statement in SCHEMA:
            db.execute(statement)

    def enqueue(self, topic: str, payload: Dict[str, Any],
                delay_seconds: int = 0) -> int:
        """Written in the caller's transaction: if the caller rolls back, the event never exists."""
        now = int(self._clock())
        with self.db.write() as conn:
            cur = conn.execute(
                "INSERT INTO outbox (topic, payload, created_ts, available_ts) VALUES (?,?,?,?)",
                (topic, json.dumps(payload, ensure_ascii=False, sort_keys=True), now,
                 now + max(0, delay_seconds)))
            return int(cur.lastrowid)

    def claim(self, worker: str, limit: int = 10, lease_seconds: int = 60) -> List[Message]:
        """Lease-based claim: a crashed worker's message becomes available again, not lost."""
        now = int(self._clock())
        claimed: List[Message] = []
        with self.db.write() as conn:
            rows = conn.execute(
                "SELECT id, topic, payload, attempts FROM outbox "
                "WHERE delivered_ts IS NULL AND quarantined_ts IS NULL "
                "AND available_ts <= ? AND lease_until <= ? ORDER BY id LIMIT ?",
                (now, now, limit)).fetchall()
            for row in rows:
                conn.execute("UPDATE outbox SET lease_until = ?, claimed_by = ?, attempts = attempts + 1 "
                             "WHERE id = ?", (now + lease_seconds, worker, row["id"]))
                claimed.append(Message(int(row["id"]), str(row["topic"]),
                                       json.loads(row["payload"]), int(row["attempts"]) + 1))
        return claimed

    def delivered(self, message_id: int) -> None:
        self.db.execute("UPDATE outbox SET delivered_ts = ?, lease_until = 0 WHERE id = ?",
                        (int(self._clock()), message_id))

    def failed(self, message_id: int, error: str, backoff_seconds: int = 30) -> str:
        """Retry with backoff, then quarantine. Returns 'retry' or 'quarantined'."""
        rows = self.db.query("SELECT id, topic, payload, attempts FROM outbox WHERE id = ?",
                             (message_id,))
        if not rows:
            raise KeyError("پیام یافت نشد")
        row = rows[0]
        now = int(self._clock())
        # count the failure itself, not only the claim: a worker that dies mid-handler must still
        # move the message toward quarantine instead of looping forever
        attempts = int(row["attempts"]) + 1
        self.db.execute("UPDATE outbox SET attempts = ? WHERE id = ?", (attempts, message_id))
        if attempts >= MAX_ATTEMPTS:
            with self.db.write() as conn:
                conn.execute("INSERT INTO outbox_quarantine (outbox_id, topic, payload, attempts, "
                             "last_error, quarantined_ts) VALUES (?,?,?,?,?,?)",
                             (row["id"], row["topic"], row["payload"], attempts, error, now))
                conn.execute("UPDATE outbox SET quarantined_ts = ?, last_error = ?, lease_until = 0 "
                             "WHERE id = ?", (now, error, message_id))
            return "quarantined"
        self.db.execute("UPDATE outbox SET last_error = ?, lease_until = 0, available_ts = ? WHERE id = ?",
                        (error, now + max(1, backoff_seconds), message_id))
        return "retry"

    def pending(self) -> int:
        rows = self.db.query("SELECT COUNT(*) AS n FROM outbox "
                             "WHERE delivered_ts IS NULL AND quarantined_ts IS NULL")
        return int(rows[0]["n"])

    def quarantined(self) -> List[Dict[str, Any]]:
        return [dict(r) for r in self.db.query(
            "SELECT outbox_id, topic, attempts, last_error FROM outbox_quarantine ORDER BY id")]
