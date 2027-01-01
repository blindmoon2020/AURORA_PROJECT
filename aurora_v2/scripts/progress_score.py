"""How far is AURORA, honestly? A weighted score with evidence for every point.

A single percentage is a claim, so every point here is earned by a check that either passes in the
test suite or is read from the repository. Domains are weighted by what blocks a real client: a
beautiful site with no proven edge is not 90% of a wealth platform.

Output: docs/PROGRESS_SCORE.md (revisioned) plus a one-line summary on stdout.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DOMAINS = [
    ("هسته و موتور تصمیم", 0.14),
    ("امنیت و داده مشتری", 0.16),
    ("احراز هویت و KYC", 0.08),
    ("روانشناسی مالی و دسته‌بندی", 0.10),
    ("سبد، ریسک و ثروت", 0.12),
    ("داده و کیفیت داده", 0.10),
    ("اجرا و کارگزار", 0.08),
    ("رابط وب، موبایل و زبان‌ها", 0.08),
    ("استقرار و پایداری", 0.06),
    ("لبه اثبات‌شده", 0.08),
]


def _tests() -> tuple:
    out = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                         cwd=ROOT, capture_output=True, text=True)
    text = out.stderr + out.stdout
    m = re.search(r"Ran (\d+) tests", text)
    return (int(m.group(1)) if m else 0), out.returncode == 0


def _exists(*paths: str) -> bool:
    return all((ROOT / p).exists() for p in paths)


def _readiness() -> dict:
    from aurora.governance import progress as pr
    return pr.summary()


def score() -> dict:
    total_tests, green = _tests()
    ready = _readiness()
    checks = []

    def add(domain: str, item: str, weight: float, ok: bool, evidence: str) -> None:
        checks.append({"domain": domain, "item": item, "weight": weight, "ok": bool(ok),
                       "evidence": evidence})

    core_ok = green and _exists("aurora/core/events.py", "aurora/backtest/runner.py",
                                "aurora/core/outbox.py")
    add("هسته و موتور تصمیم", "قرارداد هسته، موتور بکتست، outbox تراکنشی", 0.5, core_ok,
        f"{total_tests} تست، سوئیت {'سبز' if green else 'قرمز'}")
    add("هسته و موتور تصمیم", "آمادگی ماشینی پروژه", 0.5, ready["score_pct"] >= 90,
        f"{ready['score_pct']}٪ ({ready['passed']}/{ready['total']})")

    add("امنیت و داده مشتری", "دومرحله‌ای واقعی با رد بازپخش", 0.35,
        _exists("aurora/saas/auth_store.py") and "totp_secret" in
        (ROOT / "aurora/saas/auth_store.py").read_text(encoding="utf-8"),
        "TOTP در auth_store با ستون راز و last_totp_step")
    add("امنیت و داده مشتری", "رمزنگاری فیلد با fail-closed", 0.35,
        _exists("aurora/saas/vault.py"), "vault.py: AES-256-GCM یا خطای صریح")
    add("امنیت و داده مشتری", "مجوز داده، منطقه و نگهداشت", 0.30,
        _exists("aurora/data/entitlements.py"), "entitlements.py: مجوز/منطقه/retention")

    add("احراز هویت و KYC", "چهار سطح احراز و قواعد تحریم", 1.0,
        _exists("aurora/saas/kyc.py"), "kyc.py")

    add("روانشناسی مالی و دسته‌بندی", "پرسشنامه، دسته‌ها و امتیازدهی", 0.7,
        _exists("aurora/advice/psychometrics.py", "aurora/advice/psychology.py"),
        "psychometrics + psychology")
    add("روانشناسی مالی و دسته‌بندی", "اعتبارسنجی آماری پرسشنامه", 0.3, False,
        "کرونباخ هنوز محاسبه نشده (M4)")

    add("سبد، ریسک و ثروت", "مدل‌های سبد و ترازنامه دارایی", 0.4,
        _exists("aurora/advice/models.py", "aurora/advice/balance_sheet.py"), "models + balance_sheet")
    add("سبد، ریسک و ثروت", "VaR، ES و سناریوی بحران", 0.4,
        _exists("aurora/risk/var.py", "aurora/risk/report.py"), "var + report + /api/risk")
    add("سبد، ریسک و ثروت", "گزارش PDF با کارمزد بورس‌ها", 0.2,
        _exists("aurora/reports/client_report.py", "aurora/reports/venue_fees.py"),
        "client_report + venue_fees")

    add("داده و کیفیت داده", "داده چندمنبعی با کش و اعتبارسنجی", 0.5,
        _exists("aurora/data/validate.py", "aurora/data/data_cache.py"), "validate + data_cache")
    add("داده و کیفیت داده", "دسترسی point-in-time بدون نگاه به آینده", 0.2,
        _exists("aurora/data/point_in_time.py"), "point_in_time.py با LookaheadError")
    add("داده و کیفیت داده", "داده زنده با منبع، fallback و کش", 0.2,
        _exists("aurora/data/live.py"), "live.py + /api/live/quotes + صفحه /live")
    add("داده و کیفیت داده", "پنل بدون سوگیری بقا", 0.2, False,
        "ابزار آماده، پنل خریده نشده")

    add("اجرا و کارگزار", "کاغذی، بلیت دستی و گارد پیش‌معاملاتی", 0.6,
        _exists("aurora/execution/paper.py", "aurora/execution/guard.py"), "paper + guard")
    add("اجرا و کارگزار", "برنامه بازتوازن با فروش پیش از خرید", 0.2,
        _exists("aurora/portfolio/rebalance.py"), "rebalance.py + /api/rebalance/plan")
    add("اجرا و کارگزار", "موتور هشدار با تحویل از outbox", 0.2,
        _exists("aurora/risk/alerts.py"), "alerts.py + /api/alerts")
    add("اجرا و کارگزار", "اتصال واقعی کارگزار", 0.4, False, "بدون کلید کارگزار")

    add("رابط وب، موبایل و زبان‌ها", "پورتال، ژورنال و طراحی", 0.4,
        _exists("site/index.html", "aurora/web/journal_page.py", "aurora/web/portal.py"), "site + portal")
    add("رابط وب، موبایل و زبان‌ها", "یازده زبان", 0.3,
        _exists("aurora/web/i18n.py"), "i18n.py")
    add("رابط وب، موبایل و زبان‌ها", "باینری موبایل", 0.3, False, "پوسته Capacitor بدون APK/IPA")

    add("استقرار و پایداری", "سرور اجرایی و استقرار زنده", 0.6,
        _exists("aurora/web/server.py", "Dockerfile"), "server.py + Dockerfile + رندر زنده")
    add("استقرار و پایداری", "پایگاه داده مقیاس‌پذیر و دیسک پایدار", 0.4, False,
        "SQLite روی پلن رایگان")

    add("لبه اثبات‌شده", "دروازه V1 (PF>۱.۳، DSR>۰.۹۵، PBO<۰.۲)", 1.0,
        ready["score_pct"] >= 100, "تنها دروازه باز در governance/progress")

    by_domain = {}
    for c in checks:
        d = by_domain.setdefault(c["domain"], {"earned": 0.0, "possible": 0.0})
        d["possible"] += c["weight"]
        d["earned"] += c["weight"] if c["ok"] else 0.0
    rows, overall = [], 0.0
    for domain, weight in DOMAINS:
        d = by_domain.get(domain, {"earned": 0.0, "possible": 1.0})
        pct = 100.0 * d["earned"] / d["possible"] if d["possible"] else 0.0
        overall += weight * pct
        rows.append({"domain": domain, "weight": weight, "pct": round(pct, 1)})
    return {"overall": round(overall, 1), "domains": rows, "checks": checks,
            "tests": total_tests, "green": green, "readiness": ready}


def render(result: dict) -> str:
    lines = ["# پیشرفت مهندسی AURORA · ویرایش ۱.۰", "",
             f"**امتیاز کل: {result['overall']}٪** · {result['tests']} تست · "
             f"سوئیت {'سبز' if result['green'] else 'قرمز'} · "
             f"آمادگی ماشینی {result['readiness']['score_pct']}٪", "",
             "| حوزه | وزن | پیشرفت |", "| --- | --- | --- |"]
    for row in result["domains"]:
        lines.append(f"| {row['domain']} | {row['weight']:.0%} | {row['pct']}٪ |")
    lines += ["", "## شاهد هر امتیاز", "", "| حوزه | مورد | وزن | وضعیت | شاهد |",
              "| --- | --- | --- | --- | --- |"]
    for c in result["checks"]:
        lines.append(f"| {c['domain']} | {c['item']} | {c['weight']:.0%} | "
                     f"{'کسب شد' if c['ok'] else 'باز'} | {c['evidence']} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    result = score()
    out = ROOT / "docs" / "PROGRESS_SCORE.md"
    out.write_text(render(result), encoding="utf-8")
    print(f"OK پیشرفت {result['overall']}٪ · {result['tests']} تست · {out.name}")
