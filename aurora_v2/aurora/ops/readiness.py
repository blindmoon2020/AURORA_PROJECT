"""Infrastructure readiness: real checks against a real server, not a checklist in a document.

Every check either drives the running system or recomputes a published number from the pinned
data. Nothing is mocked: the server is a real `ThreadingHTTPServer` on a temporary SQLite file,
the auth checks register a real user and log in over HTTP, and the research checks recompute the
study the gate approved. A check that cannot run counts as failed, never as skipped — that is
the difference between a readiness report and a sales brochure.

Score = the weight of the checks that passed, out of 100. `TARGET` is what "ready to run" means
for this repository.
"""
from __future__ import annotations

import contextlib
import http.client
import json
import re
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

TARGET = 99
MIN_PYTHON = (3, 10)


@dataclass(frozen=True)
class Check:
    key: str
    label: str
    weight: int
    passed: bool
    detail: str


@dataclass
class Readiness:
    checks: List[Check] = field(default_factory=list)

    @property
    def score(self) -> int:
        return sum(c.weight for c in self.checks if c.passed)

    @property
    def ready(self) -> bool:
        return self.score >= TARGET

    def failed(self) -> List[Check]:
        return [c for c in self.checks if not c.passed]

    def as_dict(self) -> Dict[str, object]:
        return {"score": self.score, "target": TARGET, "ready": self.ready,
                "checks": [{"key": c.key, "label": c.label, "weight": c.weight,
                            "passed": c.passed, "detail": c.detail} for c in self.checks]}

    def render_markdown(self, generated_at: str = "") -> str:
        lines = [
            "# آمادگی زیرساخت (تولیدشده، دستی ویرایش نکنید)",
            "",
            "این فایل با `python3 scripts/infra_readiness.py` ساخته می‌شود: هر بررسی یا خودِ",
            "سامانه را اجرا می‌کند یا عددی منتشرشده را از داده قفل‌شده بازمحاسبه می‌کند.",
            "",
            f"- **امتیاز: {self.score} از ۱۰۰** · آستانه: {TARGET}",
            f"- وضعیت: **{'آماده اجرا' if self.ready else 'آماده نیست'}**",
            "",
            "| بررسی | وزن | وضعیت | جزئیات |",
            "| --- | --- | --- | --- |",
        ]
        for c in self.checks:
            mark = "✅" if c.passed else "❌"
            lines.append(f"| {c.label} | {c.weight} | {mark} | {c.detail} |")
        if generated_at:
            lines += ["", f"*تولید: {generated_at}*"]
        return "\n".join(lines) + "\n"


def _call(ctx: Dict[str, object], method: str, path: str, body=None,
          headers: Optional[Dict[str, str]] = None) -> Tuple[int, str, Dict[str, str]]:
    conn = http.client.HTTPConnection("127.0.0.1", int(ctx["port"]), timeout=10)
    payload = json.dumps(body).encode("utf-8") if body is not None else None
    sent = dict(headers or {})
    if payload is not None:
        sent.setdefault("Content-Type", "application/json")
    conn.request(method, path, body=payload, headers=sent)
    res = conn.getresponse()
    text = res.read().decode("utf-8", "replace")
    out = {k.lower(): v for k, v in res.getheaders()}
    status = res.status
    conn.close()
    return status, text, out


def _login(ctx, user: str, password: str, totp=None):
    body = {"user_id": user, "password": password}
    if totp:
        body["totp"] = totp
    return _call(ctx, "POST", "/api/login", body)


# --------------------------------------------------------------------------- repository checks
def _runtime(ctx) -> Tuple[bool, str]:
    root: Path = ctx["root"]
    lines = [l.strip() for l in (root / "requirements.txt").read_text(encoding="utf-8").splitlines()
             if l.strip() and not l.strip().startswith("#")]
    version = ".".join(str(p) for p in sys.version_info[:3])
    return (sys.version_info[:2] >= MIN_PYTHON and not lines,
            f"python {version} · وابستگی شخص ثالث: {len(lines)}")


def _dataset(ctx) -> Tuple[bool, str]:
    grid, closes = ctx["dataset"]
    thin = min(len(t) for t in closes.values())
    return (len(closes) == 40 and len(grid) >= 5000 and thin >= 2500,
            f"{len(closes)} سری · {len(grid)} ردیف · کوتاه‌ترین سری {thin} کندل")


def _study(ctx) -> Tuple[bool, str]:
    from aurora.research import grid_study
    grid, closes = ctx["dataset"]
    records = {r["key"]: r for r in json.loads(
        (ctx["root"] / "docs/v1_studies.json").read_text(encoding="utf-8"))}
    grid_run = grid_study.study(grid, closes)
    single = grid_study.study(grid, closes, lookbacks=(252,), split=0.7)
    g, s = records["tsmom_weekly_grid_39"], records["tsmom_weekly_39"]
    ok = (g["oos_trades"] == grid_run.oos_trades
          and g["pbo"] == grid_run.pbo
          and s["oos_trades"] == single.oos_trades
          and abs(s["oos_profit_factor"] - single.oos_profit_factor) < 1e-9
          and abs(s["deflated_sharpe"] - single.dsr) < 1e-9)
    return ok, (f"شبکه {grid_run.oos_trades} معامله / PBO {grid_run.pbo} · "
                f"تک‌پیکربندی {single.oos_trades} معامله / DSR {single.dsr}")


def _prereg(ctx) -> Tuple[bool, str]:
    from aurora.research import prereg
    records = json.loads((ctx["root"] / "docs/prereg.json").read_text(encoding="utf-8"))
    bad = [r.get("key") for r in records if not prereg.verify(r)]
    return bool(records) and not bad, f"{len(records)} رکورد قفل‌شده · دست‌کاری‌شده: {len(bad)}"


def _gate(ctx) -> Tuple[bool, str]:
    from aurora.governance import studies as ledger, v1_gate
    reports = v1_gate.evaluate_all(ledger.load_ledger(ctx["root"]))
    approved = [r.study.key for r in reports if r.approved]
    rendered = v1_gate.render_markdown(reports)
    # The set of approved studies legitimately grows when a new locked study clears the bar, so
    # the check asserts the invariant instead of a fixed list: every approval is backed by a
    # verified pre-registration and has no failing condition. A study that sneaks past the gate
    # without its hash would still fail this.
    honest = all(r.study.prereg_verified and not r.failures() for r in reports if r.approved)
    ok = (bool(approved) and honest and all(len(r.conditions) == 7 for r in reports)
          and "تأیید" in rendered)
    return ok, f"{len(reports)} مطالعه · تأییدشده: {approved or 'هیچ'}"


def _deploy(ctx) -> Tuple[bool, str]:
    root: Path = ctx["root"]
    repo: Path = ctx["repo"]
    dockerfiles = [root / "Dockerfile", repo / "Dockerfile"]
    texts = [p.read_text(encoding="utf-8") for p in dockerfiles if p.exists()]
    paths = {m.group(1) for t in texts for m in re.finditer(r"urlopen\('http://[^/]+(/[^']*)'", t)}
    probed = {p: _call(ctx, "GET", p)[0] for p in paths}
    ci = (repo / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    ok = (len(texts) == 2
          and all("USER aurora" in t for t in texts)
          and bool(probed) and all(status == 200 for status in probed.values())
          and (repo / "render.yaml").exists()
          and (root / "fly.toml").exists()
          and "unittest" in ci)
    return ok, (f"Dockerfile غیرroot {len(texts)} · مسیر سلامت {probed} · "
                f"render.yaml و fly.toml و CI")


# ------------------------------------------------------------------------------- server checks
def _server(ctx) -> Tuple[bool, str]:
    status, text, _ = _call(ctx, "GET", "/health")
    payload = json.loads(text) if status == 200 else {}
    return (status == 200 and payload.get("status") == "ok" and payload.get("instruments", 0) > 0,
            f"/health {status} · {payload.get('instruments', 0)} ابزار")


def _headers(ctx) -> Tuple[bool, str]:
    status, _, headers = _call(ctx, "GET", "/")
    ok = (status == 200 and "content-security-policy" in headers
          and "x-frame-options" in headers and "referrer-policy" in headers)
    return ok, f"/ {status} · CSP={'content-security-policy' in headers}"


def _auth(ctx) -> Tuple[bool, str]:
    user, password = "ready.user", "CorrectHorse9!"
    registered = _call(ctx, "POST", "/api/register", {"user_id": user, "password": password})[0]
    status, text, headers = _login(ctx, user, password)
    token = json.loads(text).get("token", "") if status == 200 else ""
    cookie = headers.get("set-cookie", "")
    authed = _call(ctx, "GET", "/api/assessment",
                   headers={"Cookie": f"aurora_session={token}"})[0] if token else 0
    logged_out = _call(ctx, "POST", "/api/logout",
                       headers={"Authorization": f"Bearer {token}"})[0] if token else 0
    after = _call(ctx, "GET", "/api/assessment",
                  headers={"Authorization": f"Bearer {token}"})[0] if token else 0
    ok = (registered, status, authed, logged_out, after) == (201, 200, 200, 200, 401) \
        and "HttpOnly" in cookie and "aurora_session=" in cookie
    return ok, (f"ثبت‌نام {registered} · ورود {status} · نشست {authed} · "
                f"خروج {logged_out} · پس از خروج {after}")


def _mfa(ctx) -> Tuple[bool, str]:
    user, password = "ready.mfa", "CorrectHorse9!"
    _call(ctx, "POST", "/api/register", {"user_id": user, "password": password})
    status, text, _ = _login(ctx, user, password)
    token = json.loads(text).get("token", "") if status == 200 else ""
    auth = {"Authorization": f"Bearer {token}"}
    enrolled = _call(ctx, "POST", "/api/mfa/enroll", {}, headers=auth)
    secret = json.loads(enrolled[1]).get("secret", "") if enrolled[0] == 200 else ""
    store = ctx["auth"]
    confirmed = _call(ctx, "POST", "/api/mfa/confirm",
                      {"code": store.totp_at(secret, time.time())}, headers=auth)[0] if secret else 0
    without = _login(ctx, user, password)[0]
    with_code = _login(ctx, user, password, store.totp_at(secret, time.time() + 30))[0] if secret else 0
    ok = (status, enrolled[0], confirmed, without, with_code) == (200, 200, 200, 401, 200)
    return ok, f"ثبت {enrolled[0]} · تأیید {confirmed} · بدون کد {without} · با کد {with_code}"


def _body_cap(ctx) -> Tuple[bool, str]:
    status, _, _ = _call(ctx, "POST", "/api/login", {"user_id": "x" * 70_000, "password": "y"})
    return status == 413, f"بدنه ۷۰ کیلوبایتی → {status}"


def _metrics(ctx) -> Tuple[bool, str]:
    from aurora.web import metrics
    before = sum(metrics.METRICS.requests.values())
    _call(ctx, "GET", "/health")
    after = sum(metrics.METRICS.requests.values())
    return after > before, f"شمارنده درخواست {before} → {after}"


def _persistence(ctx) -> Tuple[bool, str]:
    from aurora.data.db import Database
    from aurora.saas.auth_store import AuthStore
    user, password = "ready.persist", "CorrectHorse9!"
    _call(ctx, "POST", "/api/register", {"user_id": user, "password": password})
    status, text, _ = _login(ctx, user, password)
    token = json.loads(text).get("token", "") if status == 200 else ""
    fresh = AuthStore(Database(ctx["db_path"]))
    session = fresh.authenticate(token) if token else None
    return bool(session), f"نشست پس از بازخوانی از دیسک: {'بازیابی شد' if session else 'گم شد'}"


def _lockout(ctx) -> Tuple[bool, str]:
    user, password = "ready.lock", "CorrectHorse9!"
    _call(ctx, "POST", "/api/register", {"user_id": user, "password": password})
    for _ in range(5):
        _login(ctx, user, "wrong-password")
    status = _login(ctx, user, password)[0]
    return status == 401, f"پس از پنج خطا، ورود درست → {status}"


CHECKS: List[Tuple[str, str, int, Callable[[Dict[str, object]], Tuple[bool, str]]]] = [
    ("runtime", "زمان اجرا و وابستگی‌ها", 5, _runtime),
    ("dataset", "داده قفل‌شده پژوهش", 7, _dataset),
    ("study", "بازتولید مطالعه‌های منتشرشده", 10, _study),
    ("prereg", "یکپارچگی پیش‌ثبت", 5, _prereg),
    ("gate", "دروازه V1 و دفتر مطالعه‌ها", 6, _gate),
    ("server", "سرور و نقطه سلامت", 10, _server),
    ("headers", "سرآیندهای امنیتی", 8, _headers),
    ("auth", "مسیر کامل احراز هویت", 12, _auth),
    ("mfa", "دومرحله‌ای واقعی", 8, _mfa),
    ("body_cap", "سقف بدنه درخواست", 5, _body_cap),
    ("metrics", "سنجه‌های زنده", 5, _metrics),
    ("persistence", "ماندگاری نشست روی دیسک", 6, _persistence),
    ("deploy", "کیت استقرار و CI", 8, _deploy),
    ("lockout", "قفل حساب پس از خطاهای پی‌درپی", 5, _lockout),
]


@contextlib.contextmanager
def _live_server(db_path: Path):
    from aurora.web.server import make_server
    server, auth = make_server("127.0.0.1", 0, str(db_path))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1], auth
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def run(project_root: str | Path | None = None) -> Readiness:
    from aurora.research import grid_study
    root = Path(project_root or Path(__file__).resolve().parents[2])
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "readiness.db"
        with _live_server(db_path) as (port, auth):
            ctx: Dict[str, object] = {"root": root, "repo": root.parent, "port": port,
                                      "auth": auth, "db_path": db_path}
            ctx["dataset"] = grid_study.load_dataset(root / grid_study.DATASET)
            report = Readiness()
            for key, label, weight, fn in CHECKS:
                try:
                    passed, detail = fn(ctx)
                except Exception as exc:            # a check that cannot run has failed
                    passed, detail = False, f"{type(exc).__name__}: {str(exc)[:120]}"
                report.checks.append(Check(key, label, weight, bool(passed), detail))
    return report
