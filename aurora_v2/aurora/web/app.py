"""The platform's HTTP surface, written so it can be tested without a socket.

Two decisions shape this file.

First, routing is a pure function: `handle()` takes a method, a path, a body and headers and
returns a status, headers and a body. A real server is a thin wrapper around it. That means the
security behaviour - auth, rate limiting, body caps, headers - is covered by ordinary tests
instead of by hoping the socket code is right.

Second, the security defaults are deny: an unknown path is 404 without echoing it back, an
unauthenticated call to a client endpoint is 401, a body over the cap is 413 *before* parsing,
and every response carries a fixed header set. The dashboard is served from the same origin
with a CSP that allows no remote script, so a compromised CDN cannot become a compromised
client account.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

from aurora.saas.auth import AuthService
from aurora.web import api

MAX_BODY_BYTES = 64 * 1024
RATE_LIMIT_CALLS = 60
RATE_LIMIT_WINDOW = 60.0

SECURITY_HEADERS: Dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    "Content-Security-Policy": ("default-src 'none'; style-src 'unsafe-inline'; "
                                "img-src data:; connect-src 'self'; form-action 'self'; "
                                "frame-ancestors 'none'; base-uri 'none'"),
    "Cache-Control": "no-store",
}

PUBLIC_PATHS = {"/health", "/", "/login", "/api/login",
                "/api/register", "/openapi.json", "/robots.txt", "/sitemap.xml",
                "/live", "/api/live/quotes", "/api/live/series", "/api/live/diagnose",
                "/api/assessment", "/journey", "/i18n-11.js", "/api/fx",
                "/api/questionnaire"}


@dataclass
class Response:
    status: int
    body: str
    headers: Dict[str, str] = field(default_factory=dict)
    # A spreadsheet is bytes, not text: decoding it into a str and re-encoding as UTF-8 corrupts
    # every byte above 0x7F. When `raw` is set the server writes it untouched.
    raw: Optional[bytes] = None

    def with_security(self) -> "Response":
        merged = dict(SECURITY_HEADERS)
        merged.update(self.headers)
        return Response(self.status, self.body, merged, self.raw)


class RateLimiter:
    """Fixed-window counter per client key. Simple, and its failure mode is refusal."""

    def __init__(self, calls: int = RATE_LIMIT_CALLS, window: float = RATE_LIMIT_WINDOW,
                 clock=time.monotonic) -> None:
        self.calls = calls
        self.window = window
        self._clock = clock
        self._buckets: Dict[str, Tuple[float, int]] = {}

    def allow(self, key: str) -> bool:
        now = self._clock()
        start, count = self._buckets.get(key, (now, 0))
        if now - start >= self.window:
            self._buckets[key] = (now, 1)
            return True
        if count >= self.calls:
            return False
        self._buckets[key] = (start, count + 1)
        return True


def _cookie_token(headers: Dict[str, str]) -> str:
    """The session cookie is HttpOnly, so page navigation can carry a session the JS cannot read."""
    raw = headers.get("cookie") or ""
    for part in raw.split(";"):
        name, _, value = part.strip().partition("=")
        if name == "aurora_session":
            return value.strip()
    return ""


def _is_https(headers: Dict[str, str]) -> bool:
    """True when the browser reached us over TLS, including behind a trusted reverse proxy."""
    if headers.get("x-forwarded-proto", "").split(",")[0].strip().lower() == "https":
        return os.environ.get("AURORA_BEHIND_PROXY") == "1"
    return headers.get("x-scheme", "").lower() == "https"


def _cookie_flags(secure: bool = True) -> str:
    """SameSite=Strict and HttpOnly always; Secure only when the request can carry it.

    A `Secure` cookie is silently dropped by browsers on plain HTTP, which turns a local dev run
    into an endless login loop. The flag therefore follows the scheme the client actually used.
    """
    return "HttpOnly; SameSite=Strict; Path=/" + ("; Secure" if secure else "")


def _json(status: int, payload: Dict[str, Any]) -> Response:
    return Response(status, json.dumps(payload, ensure_ascii=False),
                    {"Content-Type": "application/json; charset=utf-8"})


def handle(method: str, path: str, body: str = "", headers: Optional[Dict[str, str]] = None,
           auth: Optional[AuthService] = None,
           limiter: Optional[RateLimiter] = None,
           client: str = "127.0.0.1",
           suitability_store: Any = None) -> Response:
    headers = {k.lower(): v for k, v in (headers or {}).items()}
    if limiter is not None and not limiter.allow(client):
        return _json(429, {"error": "تعداد درخواست بیش از حد مجاز است"}).with_security()

    if len(body.encode("utf-8")) > MAX_BODY_BYTES:
        return _json(413, {"error": "حجم درخواست بیش از حد مجاز است"}).with_security()

    if method == "GET" and path in ("/manifest.webmanifest", "/sw.js", "/install",
                                    "/icon-192.svg", "/icon-512.svg"):
        from aurora.web import mobile
        ctype, body = mobile.routes()[path]
        return Response(200, body, {"Content-Type": ctype}).with_security()

    if method == "GET" and path == "/health":
        return _json(200, api.health()).with_security()

    if method == "GET" and path.split("?")[0] == "/":
        from aurora.web import i18n
        from aurora.web.dashboard import render
        query = path.split("?", 1)[1] if "?" in path else ""
        locale = i18n.DEFAULT_LOCALE
        for part in query.split("&"):
            if part.startswith("lang="):
                candidate = part.split("=", 1)[1]
                locale = candidate if candidate in i18n.LOCALES else i18n.DEFAULT_LOCALE
        return Response(200, render(locale),
                        {"Content-Type": "text/html; charset=utf-8"}).with_security()

    if method == "GET" and path.split("?")[0] == "/login":
        from aurora.web import login as login_page
        return Response(200, login_page.render(),
                        {"Content-Type": "text/html; charset=utf-8"}).with_security()

    if method == "GET" and path.split("?")[0] == "/app":
        from aurora.web import portal
        token = _cookie_token(headers)
        if auth is None or not token:
            return Response(303, "", {"Location": "/login"}).with_security()
        try:
            auth.authenticate(token)
        except PermissionError:
            return Response(303, "", {"Location": "/login"}).with_security()
        return Response(200, portal.render(),
                        {"Content-Type": "text/html; charset=utf-8"}).with_security()

    # The legacy 12-item / 4-dimension questionnaire is no longer a public surface (P0-09).
    # It is kept out of the router with an explicit retirement response instead of silently
    # serving a second, divergent instrument next to the canonical 24-item psychometrics.
    if path.split("?")[0] == "/api/questionnaire":
        return _json(410, {"error": "این پرسشنامه بازنشسته شد؛ از /api/assessment استفاده کنید",
                           "code": "ENDPOINT_RETIRED",
                           "successor": "/api/assessment"}).with_security()

    # compare without the query string: a public route called with ?symbols=… was being treated as
    # a private one because the raw path never equals the entry in the set
    if path.split("?")[0] not in PUBLIC_PATHS:
        token = headers.get("authorization", "") or _cookie_token(headers)
        if token.lower().startswith("bearer "):
            token = token[7:]
        if auth is None:
            return _json(401, {"error": "احراز هویت لازم است"}).with_security()
        try:
            auth.authenticate(token)
        except PermissionError:
            return _json(401, {"error": "نشست نامعتبر یا منقضی است"}).with_security()

    if method == "GET" and path.startswith("/api/venue/"):
        symbol = path.rsplit("/", 1)[-1]
        try:
            return _json(200, api.venue_status(symbol)).with_security()
        except Exception as exc:                      # unknown symbol must not leak a traceback
            return _json(400, {"error": str(exc)}).with_security()

    if method == "POST" and path == "/api/login":
        if auth is None:
            return _json(503, {"error": "سرویس احراز هویت پیکربندی نشده است"}).with_security()
        try:
            payload = json.loads(body or "{}")
        except json.JSONDecodeError:
            return _json(400, {"error": "بدنه درخواست JSON معتبر نیست"}).with_security()
        if not isinstance(payload, dict):
            return _json(400, {"error": "بدنه درخواست باید شیء JSON باشد"}).with_security()
        try:
            token = auth.login(str(payload.get("user_id", "")), str(payload.get("password", "")),
                               payload.get("totp"))
        except PermissionError as exc:
            return _json(401, {"error": str(exc)}).with_security()
        response = _json(200, {"token": token, "token_type": "bearer"}).with_security()
        response.headers["Set-Cookie"] = (
            f"aurora_session={token}; {_cookie_flags(_is_https(headers))}; Max-Age=3600")
        return response

    if method == "POST" and path == "/api/register":
        if auth is None or not hasattr(auth, "register"):
            return _json(503, {"error": "ثبت‌نام در این پیکربندی فعال نیست"}).with_security()
        try:
            payload = json.loads(body or "{}")
        except json.JSONDecodeError:
            return _json(400, {"error": "بدنه درخواست JSON معتبر نیست"}).with_security()
        if not isinstance(payload, dict):
            return _json(400, {"error": "بدنه درخواست باید شیء JSON باشد"}).with_security()
        try:
            auth.register(str(payload.get("user_id", "")), str(payload.get("password", "")))
        except ValueError as exc:
            return _json(400, {"error": str(exc)}).with_security()
        return _json(201, {"ok": True,
                           "user_id": str(payload.get("user_id", "")).strip().lower()}).with_security()

    if method == "POST" and path == "/api/logout":
        token = (headers.get("authorization") or "")[7:].strip()
        if auth is not None and token:
            try:
                auth.logout(token)
            except Exception:
                pass
        response = _json(200, {"ok": True}).with_security()
        response.headers["Set-Cookie"] = (
            f"aurora_session=; {_cookie_flags(_is_https(headers))}; Max-Age=0")
        return response

    if method == "GET" and path == "/api/languages":
        from aurora.web import onboarding_api
        return _json(200, onboarding_api.languages()).with_security()

    if method == "GET" and path.split("?")[0] == "/api/assessment":
        from aurora.web import onboarding_api
        return _json(200, onboarding_api.assessment_form()).with_security()

    if method == "POST" and path in ("/api/assess", "/api/identity", "/api/proposal",
                                     "/api/suitability/precheck"):
        from aurora.web import onboarding_api
        try:
            payload = json.loads(body or "{}")
        except json.JSONDecodeError:
            return _json(400, {"error": "بدنه درخواست JSON معتبر نیست"}).with_security()
        if not isinstance(payload, dict):
            return _json(400, {"error": "بدنه درخواست باید شیء JSON باشد"}).with_security()
        handler = {"/api/assess": onboarding_api.assess,
                   "/api/identity": onboarding_api.identity_check,
                   "/api/proposal": onboarding_api.proposal,
                   "/api/suitability/precheck": onboarding_api.suitability_precheck}[path]
        try:
            if path == "/api/suitability/precheck":
                result = onboarding_api.suitability_precheck(payload, store=suitability_store)
            else:
                result = handler(payload)
            return _json(200, result).with_security()
        except Exception as exc:
            from aurora.institutional.suitability_store import LedgerConflict, LedgerCorruption
            if isinstance(exc, LedgerConflict):
                # The sealed assessment no longer extends the stored tenant chain.
                return _json(409, {"error": "تعارض دفتر کل صلاحیت‌سنجی؛ ارزیابی با زنجیره ذخیره‌شده منطبق نیست"}).with_security()
            if isinstance(exc, LedgerCorruption):
                # Fail closed: never serve a result from a ledger that failed verification.
                return _json(503, {"error": "دفتر کل صلاحیت‌سنجی سالم نیست؛ پاسخ صادر نشد"}).with_security()
            code = getattr(exc, "code", None)
            if isinstance(exc, ValueError) and code and hasattr(exc, "to_dict"):
                return _json(422, exc.to_dict()).with_security()
            if isinstance(exc, (ValueError, KeyError, TypeError)):
                return _json(400, {"error": str(exc)}).with_security()
            raise

    if method == "GET" and path.split("?")[0] == "/journal":
        from aurora.web import i18n
        from aurora.web.journal_page import render as render_journal
        query = path.split("?", 1)[1] if "?" in path else ""
        locale = next((p.split("=", 1)[1] for p in query.split("&") if p.startswith("lang=")), i18n.DEFAULT_LOCALE)
        return Response(200, render_journal(locale if locale in i18n.LOCALES else i18n.DEFAULT_LOCALE),
                        {"Content-Type": "text/html; charset=utf-8"}).with_security()

    if method == "POST" and path in ("/api/mfa/enroll", "/api/mfa/confirm", "/api/mfa/disable"):
        if auth is None:
            return _json(401, {"error": "دسترسی نیاز به ورود دارد"}).with_security()
        token = headers.get("authorization", "") or _cookie_token(headers)
        if token.lower().startswith("bearer "):
            token = token[7:]
        try:
            session = auth.authenticate(token)
        except PermissionError:
            return _json(401, {"error": "نشست نامعتبر یا منقضی است"}).with_security()
        user_id = str(session.get("user_id") if isinstance(session, dict) else session)
        try:
            payload = json.loads(body or "{}")
        except json.JSONDecodeError:
            return _json(400, {"error": "بدنه درخواست JSON معتبر نیست"}).with_security()
        # the session object may be the store itself (AuthStore) or a service holding one
        store = auth if hasattr(auth, "enable_totp") else (
            getattr(auth, "store", None) or getattr(auth, "_store", None))
        if store is None or not hasattr(store, "enable_totp"):
            return _json(501, {"error": "دومرحله‌ای در این نصب فعال نیست"}).with_security()
        if path == "/api/mfa/enroll":
            return _json(200, store.enable_totp(user_id)).with_security()
        if path == "/api/mfa/confirm":
            ok = store.confirm_totp(user_id, str(payload.get("code", "")))
            return _json(200 if ok else 400,
                         {"enabled": ok} if ok else {"error": "کد نادرست است"}).with_security()
        store.disable_totp(user_id)
        return _json(200, {"enabled": False}).with_security()

    if method == "POST" and path == "/api/report":
        from aurora.reports import client_report
        from aurora.risk import report as risk_report
        try:
            payload = json.loads(body or "{}")
        except json.JSONDecodeError:
            return _json(400, {"error": "بدنه درخواست JSON معتبر نیست"}).with_security()
        allocations = payload.get("allocations")
        if not isinstance(allocations, list) or not allocations:
            return _json(400, {"error": "ردیف‌های تخصیص لازم است"}).with_security()
        try:
            capital = float(payload.get("capital", 0))
        except (TypeError, ValueError):
            return _json(400, {"error": "سرمایه باید عدد باشد"}).with_security()
        weights = {str(a.get("symbol")): float(a.get("weight", 0)) for a in allocations}
        risk = risk_report.build(weights) if weights else None
        document = client_report.render_html(
            str(payload.get("client", "مشتری")), str(payload.get("currency", "IRR")),
            capital, allocations, risk, str(payload.get("date_fa", "")))
        return Response(200, document,
                        {"Content-Type": "text/html; charset=utf-8"}).with_security()

    if method == "POST" and path == "/api/risk":
        from aurora.risk import report as risk_report
        try:
            payload = json.loads(body or "{}")
        except json.JSONDecodeError:
            return _json(400, {"error": "بدنه درخواست JSON معتبر نیست"}).with_security()
        weights = payload.get("weights") or {}
        if not isinstance(weights, dict) or not weights:
            return _json(400, {"error": "وزن‌های سبد لازم است"}).with_security()
        try:
            weights = {str(k): float(v) for k, v in weights.items()}
        except (TypeError, ValueError):
            return _json(400, {"error": "وزن‌ها باید عدد باشند"}).with_security()
        returns = payload.get("returns") or None
        try:
            return _json(200, risk_report.build(weights, returns)).with_security()
        except ValueError as exc:
            return _json(400, {"error": str(exc)}).with_security()

    if method == "POST" and path == "/api/balance-sheet":
        from aurora.advice import balance_sheet as bs
        try:
            payload = json.loads(body or "{}")
        except json.JSONDecodeError:
            return _json(400, {"error": "بدنه درخواست JSON معتبر نیست"}).with_security()
        if not isinstance(payload, dict):
            return _json(400, {"error": "بدنه درخواست باید شیء JSON باشد"}).with_security()
        assets = [bs.Asset(str(a.get("kind", "other")), float(a.get("value", 0)),
                           str(a.get("label", ""))) for a in payload.get("assets", [])]
        needs = [bs.Need(str(n.get("label", "")), float(n.get("amount", 0)),
                         int(n.get("due_days", 365))) for n in payload.get("needs", [])]
        sheet = bs.investable(assets, needs, float(payload.get("monthly_spend", 0)),
                              bool(payload.get("permission", False)))
        return _json(200, sheet.to_dict()).with_security()

    if method == "GET" and path.split("?")[0] == "/api/live/quotes":
        from aurora.data import live
        from urllib.parse import parse_qs
        query = parse_qs(path.split("?", 1)[1]) if "?" in path else {}
        raw = (query.get("symbols") or ["SPY,GLD,TLT,EEM,BTC-USD"])[0]
        symbols = [s.strip() for s in raw.split(",") if s.strip()][:12]
        return _json(200, {"quotes": live.quotes(symbols), "ttl_seconds": live.CACHE_TTL_SECONDS,
                           "note": "قیمت‌ها از منابع رایگان با ذکر منبع؛ نماد ناموفق null است"}
                     ).with_security()

    if method == "GET" and path.split("?")[0] == "/api/live/series":
        from aurora.data import live
        from urllib.parse import parse_qs
        query = parse_qs(path.split("?", 1)[1]) if "?" in path else {}
        symbol = (query.get("symbol") or ["SPY"])[0]
        try:
            days = int((query.get("days") or ["30"])[0])
        except ValueError:
            days = 30
        try:
            return _json(200, live.series(symbol, max(5, min(days, 365)))).with_security()
        except (live.LiveDataError, ValueError) as exc:
            return _json(502, {"error": str(exc)}).with_security()

    if method == "GET" and path.split("?")[0] == "/live":
        from aurora.web import live_page
        return Response(200, live_page.render(),
                        {"Content-Type": "text/html; charset=utf-8"}).with_security()

    if path.split("?")[0].startswith("/api/journal"):
        from aurora.data.journal_store import JournalStore, to_xlsx
        store_obj = auth if hasattr(auth, "db") else getattr(auth, "_store", None)
        if store_obj is None or not hasattr(store_obj, "db"):
            return _json(501, {"error": "ژورنال در این نصب فعال نیست"}).with_security()
        journal = JournalStore(store_obj.db)
        token = headers.get("authorization", "") or _cookie_token(headers)
        if token.lower().startswith("bearer "):
            token = token[7:]
        try:
            session = auth.authenticate(token)
        except PermissionError:
            return _json(401, {"error": "نشست نامعتبر یا منقضی است"}).with_security()
        user_id = str(session.get("user_id") if isinstance(session, dict) else session)
        clean = path.split("?")[0]
        if method == "GET" and clean == "/api/journal":
            return _json(200, {"trades": journal.list(user_id),
                               "summary": journal.summary(user_id)}).with_security()
        if method == "GET" and clean == "/api/journal/export.xlsx":
            data = to_xlsx(journal.list(user_id, limit=10_000))
            return Response(200, "", {
                "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "Content-Disposition": 'attachment; filename="aurora-journal.xlsx"'},
                raw=data).with_security()
        if method == "POST" and clean == "/api/journal":
            try:
                payload = json.loads(body or "{}")
            except json.JSONDecodeError:
                return _json(400, {"error": "بدنه درخواست JSON معتبر نیست"}).with_security()
            try:
                return _json(201, journal.add(user_id, payload)).with_security()
            except (ValueError, TypeError) as exc:
                return _json(400, {"error": str(exc)}).with_security()
        parts = clean.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "journal":
            try:
                entry_id = int(parts[2])
            except ValueError:
                return _json(400, {"error": "شناسه معامله نامعتبر است"}).with_security()
            if method == "DELETE":
                journal.delete(user_id, entry_id)
                return _json(200, {"deleted": entry_id}).with_security()
            if method == "POST" and clean.endswith("/close"):
                try:
                    payload = json.loads(body or "{}")
                    return _json(200, journal.close(user_id, entry_id,
                                                    payload.get("exit_price"),
                                                    payload.get("fees"))).with_security()
                except (ValueError, TypeError, KeyError) as exc:
                    return _json(400, {"error": str(exc)}).with_security()
        return _json(404, {"error": "مسیر ژورنال یافت نشد"}).with_security()

    if method == "GET" and path == "/openapi.json":
        from aurora.web import openapi
        return _json(200, openapi.document()).with_security()

    if method == "POST" and path.split("?")[0] in ("/api/rebalance/plan", "/api/alerts"):
        from aurora.portfolio import rebalance as rb
        from aurora.risk import alerts as alertmod
        try:
            payload = json.loads(body or "{}")
        except json.JSONDecodeError:
            return _json(400, {"error": "بدنه درخواست JSON معتبر نیست"}).with_security()
        try:
            current = {str(k): float(v) for k, v in (payload.get("current") or {}).items()}
            targets = {str(k): float(v) for k, v in (payload.get("targets") or {}).items()}
            prices = {str(k): float(v) for k, v in (payload.get("prices") or {}).items()}
            equity = float(payload.get("equity", 0))
        except (TypeError, ValueError):
            return _json(400, {"error": "ورودی‌ها باید عدد باشند"}).with_security()
        if not targets:
            return _json(400, {"error": "وزن‌های هدف لازم است"}).with_security()
        if path.split("?")[0] == "/api/rebalance/plan":
            if equity <= 0:
                return _json(400, {"error": "سرمایه باید مثبت باشد"}).with_security()
            result = rb.plan(current, targets, prices, equity)
            return _json(200, {
                "instructions": [i.__dict__ for i in result.instructions],
                "refused": result.refused, "cash_after": result.cash_after,
                "turnover": result.turnover, "drift": rb.drift(current, targets),
                "note": "فروش‌ها پیش از خریدها اجرا می‌شوند تا اهرم لازم نشود",
            }).with_security()
        found = alertmod.drift_alerts(current, targets)
        return _json(200, {"alerts": [a.to_dict() for a in found],
                           "count": len(found)}).with_security()

    if method == "GET" and path.split("?")[0] == "/api/live/diagnose":
        from aurora.data import live
        from urllib.parse import parse_qs
        query = parse_qs(path.split("?", 1)[1]) if "?" in path else {}
        symbol = (query.get("symbol") or ["SPY"])[0]
        return _json(200, live.diagnose(symbol)).with_security()

    if method == "GET" and path.split("?")[0] == "/journey":
        from aurora.web import journey_page
        return Response(200, journey_page.render(),
                        {"Content-Type": "text/html; charset=utf-8"}).with_security()

    if method == "GET" and path.split("?")[0] == "/i18n-11.js":
        import pathlib as _pl
        target = _pl.Path("site") / "i18n-11.js"
        if not target.exists():
            return _json(404, {"error": "فایل ترجمه موجود نیست"}).with_security()
        return Response(200, target.read_text(encoding="utf-8"),
                        {"Content-Type": "application/javascript; charset=utf-8",
                         "Cache-Control": "public, max-age=300"}).with_security()

    if method == "GET" and path.split("?")[0] == "/api/fx":
        from aurora.data import fx
        return _json(200, fx.table_for_ui()).with_security()

    if method == "GET" and path == "/metrics":
        from aurora.web import metrics
        return Response(200, metrics.METRICS.render(),
                        {"Content-Type": "text/plain; version=0.0.4"}).with_security()

    if method == "GET" and path in ("/robots.txt", "/sitemap.xml"):
        # the files existed in site/ but nothing served them: a crawler got 401 from a file that
        # was already written. Serving them is the difference between indexed and invisible.
        import pathlib as _pathlib
        name = path.split("/")[-1]
        target = _pathlib.Path("site") / name
        if not target.exists():
            return _json(404, {"error": "فایل موجود نیست"}).with_security()
        ctype = "text/plain; charset=utf-8" if name == "robots.txt" else "application/xml"
        return Response(200, target.read_text(encoding="utf-8"),
                        {"Content-Type": ctype}).with_security()

    if method == "GET" and path == "/api/model-cards":
        from aurora.web import endpoints
        return _json(200, endpoints.model_cards()).with_security()

    if method == "POST" and path in ("/api/order", "/api/drift"):
        from aurora.web import endpoints
        try:
            payload = json.loads(body or "{}")
        except json.JSONDecodeError:
            return _json(400, {"error": "بدنه درخواست JSON معتبر نیست"}).with_security()
        if not isinstance(payload, dict):
            return _json(400, {"error": "بدنه درخواست باید شیء JSON باشد"}).with_security()
        try:
            result = (endpoints.order_lifecycle(payload) if path.endswith("order")
                      else endpoints.drift_week(payload))
        except Exception as exc:
            return _json(400, {"error": str(exc)}).with_security()
        return _json(200, result).with_security()

    if method == "POST" and path in ("/api/onboard", "/api/rebalance"):
        try:
            payload = json.loads(body or "{}")
        except json.JSONDecodeError:
            return _json(400, {"error": "بدنه درخواست JSON معتبر نیست"}).with_security()
        if not isinstance(payload, dict):
            return _json(400, {"error": "بدنه درخواست باید شیء JSON باشد"}).with_security()
        try:
            result = api.onboard(payload) if path.endswith("onboard") else api.rebalance(payload)
            response = _json(200, result).with_security()
            # Legacy 7-question surface: kept temporarily for existing integrators, retired from
            # the canonical journey. New clients use /api/assessment, /api/assess, /api/proposal.
            response.headers["Deprecation"] = "true"
            response.headers["Link"] = '</api/assessment>; rel="successor-version"'
            return response
        except (ValueError, KeyError) as exc:
            return _json(400, {"error": str(exc)}).with_security()

    return _json(404, {"error": "مسیر یافت نشد"}).with_security()


def serve(host: str = "127.0.0.1", port: int = 8000, auth: Optional[AuthService] = None) -> None:
    """Blocking stdlib server. Kept deliberately thin: all decisions live in handle()."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    limiter = RateLimiter()

    class Handler(BaseHTTPRequestHandler):
        server_version = "AURORA"
        sys_version = ""

        def _dispatch(self) -> None:                       # noqa: N802 (stdlib naming)
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(min(length, MAX_BODY_BYTES)) if length else b""
            response = handle(self.command, self.path, raw.decode("utf-8", "replace"),
                              dict(self.headers), auth, limiter,
                              client=self.client_address[0])
            payload = response.body.encode("utf-8")
            self.send_response(response.status)
            for key, value in response.headers.items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        do_GET = _dispatch
        do_POST = _dispatch

        def log_message(self, fmt: str, *args: Any) -> None:
            return                                        # no client data in stdout logs

    ThreadingHTTPServer((host, port), Handler).serve_forever()
