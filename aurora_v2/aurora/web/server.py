"""A runnable HTTP server, adopted from AURORA-CAPITAL-'s async_api idea and fixed.

Their `async_api.py` re-implemented three endpoints in a parallel router with no body cap, no
rate limit and no security headers: using it would have quietly removed every default the tested
router enforces. The right shape is the opposite: a thin socket layer that calls `app.handle`
and adds nothing of its own, so the audited behaviour is the behaviour in production.

Standard library only, threads not asyncio: SQLite writes are serialised anyway, and a thread per
connection is the honest model for that until Postgres arrives.
"""
from __future__ import annotations

import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, Optional, Tuple

from aurora.saas.auth_store import AuthStore
from aurora.web import app as router
from aurora.web import metrics

MAX_BODY_BYTES = router.MAX_BODY_BYTES
DRAIN_LIMIT_BYTES = 1024 * 1024
STATIC_ROUTES = {"/": "site/index.html", "/login": "site/login.html",
                 "/portal": "site/demo_portal.html"}


def _route_label(path: str) -> str:
    """Collapse ids so the metric cardinality stays bounded."""
    return path.split("?")[0][:64]


def build_handler(auth, limiter, static_root: str = "", suitability_store=None) -> type:
    class Handler(BaseHTTPRequestHandler):
        server_version = "AURORA"
        sys_version = ""
        protocol_version = "HTTP/1.1"

        def _dispatch(self, method: str) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY_BYTES:
                # Refuse before parsing, but drain what the client is already sending. Closing a
                # socket mid-upload gives the caller a reset instead of the 413 they need to read.
                self._drain(min(length, DRAIN_LIMIT_BYTES))
                self._send(413, json.dumps({"error": "حجم درخواست بیش از حد مجاز است"}),
                           {"Content-Type": "application/json", "Connection": "close"})
                return
            raw = self.rfile.read(length).decode("utf-8", "replace") if length else ""
            headers = {k.lower(): v for k, v in self.headers.items()}
            with metrics.timed(_route_label(self.path)) as t:
                res = router.handle(method, self.path, raw, headers, auth, limiter,
                                    client=self.client_address[0],
                                    suitability_store=suitability_store)
                t.status = res.status
            self._send(res.status, res.body, res.headers, getattr(res, "raw", None))

        def _drain(self, limit: int) -> None:
            remaining = limit
            while remaining > 0:
                chunk = self.rfile.read(min(65536, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)

        def _send(self, status: int, body: str, headers: Dict[str, str],
                  raw: Optional[bytes] = None) -> None:
            payload = raw if raw is not None else body.encode("utf-8")
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            if "Content-Type" not in headers:
                self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:            # noqa: N802
            if self.path.split("?")[0] == "/metrics" and os.environ.get("AURORA_METRICS_PUBLIC") == "1":
                text = metrics.METRICS.render()
                self._send(200, text, {"Content-Type": "text/plain; version=0.0.4"})
                return
            if self.path == "/healthz":
                self._send(200, json.dumps({"ok": True}), {"Content-Type": "application/json"})
                return
            self._dispatch("GET")

        def do_POST(self) -> None:           # noqa: N802
            self._dispatch("POST")

        def do_DELETE(self) -> None:         # noqa: N802
            self._dispatch("DELETE")

        def log_message(self, fmt: str, *args: object) -> None:
            return                            # the audit log is the record, not stderr

    return Handler


def make_server(host: str = "127.0.0.1", port: int = 8000, db_path: str = "aurora.db",
                limiter=None, suitability_ledger_path: str = "") -> Tuple[ThreadingHTTPServer, AuthStore]:
    from aurora.data.db import Database
    from aurora.institutional.suitability_store import DurableSuitabilityLedger
    from aurora.web.app import RateLimiter
    db = Database(db_path)
    db.migrate()
    auth = AuthStore(db)
    if not suitability_ledger_path:
        # The durable suitability ledger lives beside the main database unless overridden
        # (env AURORA_SUITABILITY_LEDGER or --suitability-ledger).
        base = os.path.abspath(str(db_path))
        suitability_ledger_path = os.environ.get("AURORA_SUITABILITY_LEDGER") or os.path.join(
            os.path.dirname(base), os.path.splitext(os.path.basename(base))[0] + "_suitability_ledger.sqlite3")
    suitability_store = DurableSuitabilityLedger(suitability_ledger_path)
    server = ThreadingHTTPServer((host, port), build_handler(
        auth, limiter or RateLimiter(), suitability_store=suitability_store))
    server.daemon_threads = True
    return server, auth


def main() -> int:
    parser = argparse.ArgumentParser(description="AURORA client server")
    # Free hosts inject PORT (Render, Fly, Railway); AURORA_PORT is our own override for a
    # local run. 0.0.0.0 is required inside a container, 127.0.0.1 stays the safe default here.
    default_host = os.environ.get("AURORA_HOST") or ("0.0.0.0" if os.environ.get("PORT") else "127.0.0.1")
    default_port = os.environ.get("PORT") or os.environ.get("AURORA_PORT") or "8000"
    parser.add_argument("--host", default=default_host)
    parser.add_argument("--port", type=int, default=int(default_port))
    parser.add_argument("--db", default=os.environ.get("AURORA_DB", "aurora.db"))
    parser.add_argument("--suitability-ledger", default=os.environ.get("AURORA_SUITABILITY_LEDGER", ""))
    args = parser.parse_args()
    server, _auth = make_server(args.host, args.port, args.db,
                                suitability_ledger_path=args.suitability_ledger)
    print(f"AURORA listening on http://{args.host}:{args.port} (db {args.db})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
