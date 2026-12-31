"""A machine-checked answer to "how far along is AURORA?".

Progress reports written by hand drift from the code within a week, so this module derives the
number from the running system: it imports the real modules, counts the real routes, and asks the
real catalogues. Every check carries the module that owns it, so a red line names its owner instead
of becoming a vague worry.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple


@dataclass(frozen=True)
class Check:
    key: str
    label: str
    ok: bool
    owner: str
    detail: str


def _safe(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def checks() -> List[Check]:
    out: List[Check] = []

    def add(key: str, label: str, fn, owner: str, minimum: float = 1.0) -> None:
        value = _safe(fn, 0) or 0
        out.append(Check(key, label, value >= minimum, owner, f"{value}"))

    add("segments", "دسته‌های از پیش تعریف‌شده روانشناسی",
        lambda: len(__import__("aurora.advice.psychometrics", fromlist=["x"]).SEGMENTS),
        "aurora/advice/psychometrics.py", 5)
    add("psych_items", "پرسش‌های روانشناسی (پایه + زندگی)",
        lambda: len(__import__("aurora.advice.psychometrics", fromlist=["x"]).ITEMS)
        + len(__import__("aurora.advice.psy_life_items", fromlist=["x"]).LIFE_ITEMS),
        "aurora/advice/psy_life_items.py", 30)
    add("models", "مدل‌های سبد سرمایه‌گذاری",
        lambda: len(__import__("aurora.advice.models", fromlist=["x"]).MODELS),
        "aurora/advice/models.py", 7)
    add("currencies", "ارزهای ورودی سرمایه",
        lambda: len(__import__("aurora.advice.models", fromlist=["x"]).CURRENCIES),
        "aurora/advice/models.py", 9)
    add("locales", "زبان‌های رابط کاربری",
        lambda: len(__import__("aurora.web.i18n", fromlist=["x"]).LOCALES),
        "aurora/web/i18n.py", 11)
    add("cadences", "دوره‌های پایش سبد",
        lambda: len(__import__("aurora.advice.review", fromlist=["x"]).CADENCES),
        "aurora/advice/review.py", 6)
    add("kyc_levels", "سطوح احراز هویت",
        lambda: len(__import__("aurora.saas.kyc", fromlist=["x"]).LEVEL_ORDER),
        "aurora/saas/kyc.py", 4)
    add("references", "پلتفرم‌های مرجع بررسی‌شده",
        lambda: len(__import__("aurora.governance.benchmark", fromlist=["x"]).REFERENCES),
        "aurora/governance/benchmark.py", 41)
    add("monitoring", "پایش انحراف (هفتگی + زنده)",
        lambda: int(hasattr(__import__("aurora.monitoring.weekly", fromlist=["x"]), "run_weekly"))
        + int(hasattr(__import__("aurora.monitoring.drift", fromlist=["x"]), "weekly_report")),
        "aurora/monitoring/weekly.py", 2)
    add("mobile", "مسیرهای اپ موبایل (PWA)",
        lambda: len(__import__("aurora.web.mobile", fromlist=["x"]).routes()),
        "aurora/web/mobile.py", 5)
    add("auth_store", "نشست پایدار در پایگاه داده",
        lambda: int(hasattr(__import__("aurora.saas.auth_store", fromlist=["x"]), "AuthStore")),
        "aurora/saas/auth_store.py", 1)
    add("journal", "ژورنال معاملات با نمودار",
        lambda: int(hasattr(__import__("aurora.web.journal_page", fromlist=["x"]), "render")),
        "aurora/web/journal_page.py", 1)
    add("balance_sheet", "دارایی و نیاز نقدینگی مشتری",
        lambda: int(hasattr(__import__("aurora.advice.balance_sheet", fromlist=["x"]), "investable")),
        "aurora/advice/balance_sheet.py", 1)
    add("broker", "مسیر کارگزار و تطبیق",
        lambda: sum(1 for name in ("PaperBroker", "ManualTicketBroker", "BrokerRouter")
                    if hasattr(__import__("aurora.execution.broker", fromlist=["x"]), name)),
        "aurora/execution/broker.py", 3)
    add("edge", "لبه اثبات‌شده برای سرمایه واقعی (دروازه V1)",
        lambda: 0, "aurora/governance/model_card.py", 1)
    return out


def summary() -> Dict[str, object]:
    rows = checks()
    passed = [c for c in rows if c.ok]
    failed = [c for c in rows if not c.ok]
    return {
        "score_pct": round(100 * len(passed) / len(rows), 1),
        "passed": len(passed),
        "total": len(rows),
        "blockers": [{"key": c.key, "label": c.label, "owner": c.owner} for c in failed],
        "checks": [{"key": c.key, "label": c.label, "ok": c.ok, "owner": c.owner,
                    "detail": c.detail} for c in rows],
    }


def render_markdown() -> str:
    data = summary()
    lines = [f"# چک‌لیست وجود قابلیت‌های AURORA — {data['passed']} از {data['total']} "
             f"({data['score_pct']}٪)", "",
             "> این عدد سنجهٔ آمادگی مهندسی، امنیت یا تولید نیست؛ فقط وجود نمادهای کد را "
             "می‌سنجد. ممیزی کامل: `docs/FULL_AUDIT_2026-12-30.md`.", ""]
    for c in data["checks"]:
        mark = "✅" if c["ok"] else "⛔"
        lines.append(f"| {mark} | {c['label']} | {c['detail']} | `{c['owner']}` |")
    if data["blockers"]:
        lines += ["", "## موانع باز", ""]
        lines += [f"- **{b['label']}** — `{b['owner']}`" for b in data["blockers"]]
    return "\n".join(lines) + "\n"
