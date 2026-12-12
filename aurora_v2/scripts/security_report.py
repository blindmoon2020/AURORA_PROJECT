"""Read the authentication audit trail and print the alerts it contains.

`aurora.saas.auth_store` now writes one row per authentication decision (login, failed login,
lockout, MFA enrol/confirm/disable, logout, revocation) to the `auth_events` table, and
`aurora.monitoring.security_events` is the rule engine that turns rows into alerts. This script
is the step between them, so the control is read instead of merely stored.

    python3 scripts/security_report.py [--db aurora.db] [--window 900] [--jsonl alerts.jsonl]

Exit code 0 when nothing critical fired, 1 when a critical alert fired, 2 when the database or
table is missing. A missing database is reported, never treated as "no events, all good".
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurora.data.db import Database
from aurora.monitoring import security_events as se


def load_events(db_path: str, limit: int = 5000) -> list:
    db = Database(db_path)
    tables = {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "auth_events" not in tables:
        raise LookupError("جدول auth_events وجود ندارد؛ هنوز هیچ رخدادی ثبت نشده است")
    rows = db.query(
        "SELECT ts, event, user_id, ip, ok, detail FROM auth_events ORDER BY id DESC LIMIT ?",
        (int(limit),),
    )
    return [{"ts": r["ts"], "event": r["event"], "user": r["user_id"], "ip": r["ip"],
             "ok": bool(r["ok"]), "detail": r["detail"]} for r in rows]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="AURORA security-event report")
    parser.add_argument("--db", default=os.environ.get("AURORA_DB", "aurora.db"))
    parser.add_argument("--window", type=int, default=se.WINDOW_SECONDS)
    parser.add_argument("--jsonl", default="", help="append the alerts to this file")
    args = parser.parse_args(argv)

    try:
        events = load_events(args.db)
    except LookupError as exc:
        print(f"no audit trail: {exc}")
        return 2

    now = int(time.time())
    alerts = se.evaluate(events, now, window_seconds=args.window)
    if not alerts:
        print(f"{len(events)} رخداد بررسی شد؛ هشداری فعال نیست")
        return 0

    sink = se.file_sink(args.jsonl) if args.jsonl else None
    critical = 0
    for alert in alerts:
        if alert.severity == "critical":
            critical += 1
        print(alert.line())
        if sink is not None:
            sink(alert)
    print(f"{len(events)} رخداد · {len(alerts)} هشدار · {critical} بحرانی")
    return 1 if critical else 0


if __name__ == "__main__":
    raise SystemExit(main())
