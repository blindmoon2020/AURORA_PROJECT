"""Multi-tenant Outbox event store (SQLite default, PostgreSQL-ready DSN config)."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class OutboxEvent:
    event_id: int
    tenant_id: str
    topic: str
    idempotency_key: str
    payload_json: str
    payload_hash: str
    status: str
    created_at: int


class OutboxStore:
    """Tenant-isolated transactional outbox for paper execution & audit events."""

    def __init__(self, db_path: str | Path = ":memory:", pg_dsn: Optional[str] = None) -> None:
        self.db_path = str(db_path)
        self.pg_dsn = pg_dsn
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._migrate()

    def _migrate(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS outbox_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL,
                topic TEXT NOT NULL,
                idempotency_key TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                payload_hash TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING',
                created_at INTEGER NOT NULL,
                UNIQUE(tenant_id, idempotency_key)
            )
            """
        )
        self._conn.commit()

    def publish(self, tenant_id: str, topic: str, idempotency_key: str,
                payload: Dict[str, Any], ts: Optional[int] = None) -> OutboxEvent:
        if not tenant_id or not idempotency_key:
            raise ValueError("tenant_id and idempotency_key are required")
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        h = hashlib.sha256(f"{tenant_id}|{topic}|{raw}".encode("utf-8")).hexdigest()
        now = int(ts or time.time())
        try:
            cur = self._conn.execute(
                "INSERT INTO outbox_events(tenant_id, topic, idempotency_key, payload_json, payload_hash, status, created_at)"
                " VALUES (?,?,?,?,?,'PENDING',?)",
                (tenant_id, topic, idempotency_key, raw, h, now),
            )
            self._conn.commit()
            eid = int(cur.lastrowid)
        except sqlite3.IntegrityError:
            row = self._conn.execute(
                "SELECT * FROM outbox_events WHERE tenant_id=? AND idempotency_key=?",
                (tenant_id, idempotency_key),
            ).fetchone()
            return OutboxEvent(**dict(row))
        row = self._conn.execute("SELECT * FROM outbox_events WHERE event_id=?", (eid,)).fetchone()
        return OutboxEvent(**dict(row))

    def pending(self, tenant_id: str) -> List[OutboxEvent]:
        rows = self._conn.execute(
            "SELECT * FROM outbox_events WHERE tenant_id=? AND status='PENDING' ORDER BY event_id ASC",
            (tenant_id,),
        ).fetchall()
        return [OutboxEvent(**dict(r)) for r in rows]

    def mark_processed(self, tenant_id: str, event_id: int) -> None:
        self._conn.execute(
            "UPDATE outbox_events SET status='PROCESSED' WHERE tenant_id=? AND event_id=?",
            (tenant_id, event_id),
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()
