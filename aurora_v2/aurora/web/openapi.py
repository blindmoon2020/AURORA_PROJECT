"""An OpenAPI document generated from the routes that actually exist.

AURORA-CAPITAL- shipped a hand-written `openapi.py` whose info block advertised "proven edge".
No strategy in either repository passes the funding gate, so publishing that sentence would be a
written claim we cannot support. Here the document is derived from the route table and states the
measured verdict in the description instead of a marketing line.
"""
from __future__ import annotations

from typing import Any, Dict, List

# path -> (methods, auth required, summary)
ROUTES: Dict[str, tuple] = {
    "/health": (["get"], False, "Liveness and version"),
    "/api/languages": (["get"], False, "Supported locales"),
    "/api/register": (["post"], False, "Create a client account"),
    "/api/login": (["post"], False, "Sign in, sets an HttpOnly session cookie"),
    "/api/logout": (["post"], True, "End the session"),
    "/api/assess": (["post"], True, "Score answers into a segment"),
    "/api/identity": (["post"], True, "KYC checks and level"),
    "/api/proposal": (["post"], True, "Model portfolios sized to capital"),
    "/api/suitability/precheck": (["post"], True, "Psychometric score + fail-closed suitability governance precheck (opens human review only; never authorises allocation)"),
    "/api/balance-sheet": (["post"], True, "Assets, needs and investable capital"),
    "/api/portfolio": (["get"], True, "Current holdings and weights"),
    "/api/order": (["post"], True, "Submit an order through the broker router"),
    "/api/drift": (["post"], True, "Drift against target weights"),
    "/api/model-cards": (["get"], True, "Model cards with assumptions"),
    "/api/i18n": (["get"], True, "Translation bundle"),
    "/journal": (["get"], True, "Trade journal page"),
    "/app": (["get"], True, "Client portal"),
    "/metrics": (["get"], False, "Prometheus metrics"),
}

VERDICT = ("Edge status: not proven. Out-of-sample PF, DSR and PBO are published in "
           "docs/STATUS.md and the nightly ledger; no return is promised by this API.")


def document(version: str = "1.0.0") -> Dict[str, Any]:
    paths: Dict[str, Any] = {}
    for path, (methods, secured, summary) in ROUTES.items():
        entry: Dict[str, Any] = {}
        for method in methods:
            op: Dict[str, Any] = {"summary": summary, "responses": {
                "200": {"description": "Success"},
                "400": {"description": "Malformed request"},
                "401": {"description": "Session required"},
                "413": {"description": "Body over the cap"},
                "429": {"description": "Rate limited"},
            }}
            if secured:
                op["security"] = [{"sessionCookie": []}]
            entry[method] = op
        paths[path] = entry
    return {
        "openapi": "3.1.0",
        "info": {"title": "AURORA client API", "version": version, "description": VERDICT},
        "servers": [{"url": "http://127.0.0.1:8000"}],
        "components": {"securitySchemes": {"sessionCookie": {
            "type": "apiKey", "in": "cookie", "name": "aurora_session"}}},
        "paths": paths,
    }


def missing_routes(handled_paths: List[str]) -> List[str]:
    """Paths the router serves but the document omits. Must stay empty; a test enforces it."""
    known = set(ROUTES)
    return sorted(p for p in handled_paths if p not in known and p.startswith("/api/"))
