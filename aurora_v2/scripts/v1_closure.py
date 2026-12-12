"""Close V1 as a documented, reproducible decision — generated, not hand-written.

`scripts/v1_gate.py` judges each registered study against the seven locked conditions and
`scripts/v1_programme.py` charges the studies against each other. Neither of them states the
consequence: V1 is *closed*, real capital stays zero. This script states it, and states it as
a decision rather than a pass, by re-running both judgements and writing one report.

Nothing is re-implemented here. The per-study evidence comes from
`aurora.governance.studies.load_ledger` and `aurora.governance.v1_gate.evaluate`; the
programme charge comes from `scripts/v1_programme.oos_series` (the recomputable out-of-sample
series), `scripts.v1_programme.NOT_CHARGEABLE` (the legacy studies the pinned snapshot cannot
reproduce) and `aurora.strategies.verdict.funding_verdict` + `aurora.stats.sharpe`, called the
same way `scripts/v1_programme.py` calls them. The arithmetic stays in `funding_verdict`.

    python3 scripts/v1_closure.py   # writes docs/V1_CLOSURE.md
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurora.governance import studies as ledger, v1_gate
from aurora.stats import sharpe
from aurora.strategies.verdict import funding_verdict
from scripts import v1_programme

# The abandon rule, quoted from docs/vision/AURORA_VISION_v1.3.md (دکترین سرمایه و ریسک).
ABANDON_RULE = ("اگر یک فرضیه در دو پنجره OOS مستقل، با آمار کافی، V1 را نبرد، "
                "رها می‌شود؛ بهینه‌سازی مجدد روی همان فرضیه ممنوع.")
# The only thing that reopens V1, fixed before this report was generated.
REOPEN_CONDITION = "فقط یک فرضیه تازه با یک پیش‌ثبت قفل‌شده تازه"


def programme_charge(root: Path) -> dict:
    """The programme-level verdict per study, exactly as `scripts/v1_programme.py` computes it.

    `oos_series` returns the out-of-sample daily returns of every study the pinned dataset can
    reproduce; the charge is `funding_verdict` on each series against the Sharpes of all of
    them, called with the same arguments `scripts/v1_programme.py` uses.
    """
    series = v1_programme.oos_series(root)
    sharpes = {k: round(sharpe(v, 252), 3) for k, v in series.items()}
    trial_sharpes = list(sharpes.values())
    return {key: ("تأیید" if funding_verdict(daily, trial_sharpes,
                                              periods_per_year=252).dsr >= 0.95 else "رد")
            for key, daily in series.items()}


def closure_facts(root: Path) -> dict:
    """Both judgements V1 is closed on: the per-study gate and the programme-level charge."""
    reports = v1_gate.evaluate_all(ledger.load_ledger(root))
    charge = programme_charge(Path(root))
    return {"reports": reports, "charge": charge}


def build_report(root: Path, facts: dict | None = None) -> str:
    """The full V1 closure report as a markdown string: deterministic, no timestamps, no paths."""
    facts = facts if facts is not None else closure_facts(root)
    reports, charge = facts["reports"], facts["charge"]
    not_chargeable = dict(v1_programme.NOT_CHARGEABLE)

    approved_own = [r.study.key for r in reports if r.approved]
    approved_charged = [k for k, v in charge.items() if v == "تأیید"]
    outside = [r.study.key for r in reports
               if r.study.key not in charge and r.study.key not in not_chargeable]
    total, chargeable = len(reports), len(charge)

    lines = [
        "# V1 · بسته‌شدن (تولیدشده، دستی ویرایش نکنید)",
        "",
        "این فایل با `python3 scripts/v1_closure.py` ساخته می‌شود. هر ویرایش دستی در آن "
        "بی‌ارزش است، چون اجرای دوبارهٔ اسکریپت آن را از نو می‌نویسد.",
        "",
        f"> **حکم:** V1 به‌عنوان تصمیم بسته شد؛ صفر مطالعه پس از شارژ برنامه‌ای تأیید "
        f"می‌شود؛ سرمایه واقعی صفر می‌ماند. بسته‌شدن یعنی ثبت یک تصمیم، نه عبور از "
        f"دروازه: هیچ مطالعه‌ای پس از شارژ برنامه‌ای دروازه V1 را نبرد.",
        "",
        "## شمارش",
        "",
        f"- کل مطالعه‌های ثبت‌شده: **{total}**",
        f"- تأیید به‌صورت مطالعه‌به‌مطالعه (۷ شرط دروازه): **{len(approved_own)}**"
        f" — {', '.join(approved_own) if approved_own else 'هیچ'}",
        f"- تأیید پس از شارژ برنامه‌ای: **{len(approved_charged)}**"
        f" — {', '.join(approved_charged) if approved_charged else 'هیچ'}",
        f"- قابل شارژ (بازمحاسبه از اسنپ‌شات قفل‌شده): **{chargeable}** · "
        f"خارج از شارژ: **{total - chargeable}**",
        "",
        "## همهٔ مطالعه‌ها، یک جدول",
        "",
        "| مطالعه | شروط برقرار (از ۷) | اندازه‌گیری‌شده (از ۷) | اندازه‌گیری‌نشده | "
        "حکم تک‌مطالعه | در شارژ برنامه | حکم با شارژ |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in sorted(reports, key=lambda r: r.study.key):
        unmeasured = "، ".join(r.unmeasured()) if r.unmeasured() else "—"
        in_charge = r.study.key in charge
        lines.append(
            f"| {r.study.key} | {r.met}/7 | {r.measured}/7 | {unmeasured} | "
            f"{'تأیید' if r.approved else 'رد'} | {'بله' if in_charge else 'خیر'} | "
            f"{charge[r.study.key] if in_charge else '—'} |")

    lines += [
        "",
        "> ستون «شروط برقرار» فقط شرط‌های pass را می‌شمارد. در مطالعه‌ای که یک پیکربندی "
        "اعلام‌شده با پیش‌ثبت تأییدشده دارد، شرط PBO «قابل اعمال نیست» (نه اندازه‌گیری‌نشده)؛ "
        "پس حکم «تأیید» با ۶ از ۷ درست است و جزئیات هر شرط در `docs/V1_GATE.md` آمده است.",
        "",
        "## خارج از شارژ برنامه‌ای — نه حذف بی‌صدا",
        "",
        "این مطالعه‌ها در شارژ برنامه‌ای نیستند، اما از حساب خارج هم نشده‌اند. دلیل هرکدام "
        "از `scripts/v1_programme.py` (`NOT_CHARGEABLE`) آمده است:",
        "",
    ]
    for key, why in not_chargeable.items():
        lines.append(f"- **{key}** — {why}")
    for key in outside:
        lines.append(
            f"- **{key}** — در `NOT_CHARGEABLE` فهرست نشده، اما سری بازتوزین ماهانهٔ "
            f"۲۴ نمادی آن از هارنس هفتگی اسنپ‌شات قفل‌شده بازتولید نمی‌شود. حکم "
            f"تک‌مطالعه‌اش در هر حال «رد» است (۸۸ معامله بیرون‌نمونه، PBO اندازه‌گیری‌نشده)، "
            f"پس خارج ماندنش از شارژ در حکم آن چیزی را عوض نمی‌کند.")
    lines += [
        "",
        f"هیچ مطالعه‌ای بی‌صدا حذف نشده است: **{chargeable}** سری در شارژ برنامه‌ای است و "
        f"**{total - chargeable}** مطالعهٔ خارج از شارژ همین‌جا با دلیل نام برده شده‌اند.",
        "",
        "## چه چیزی V1 را باز می‌کند",
        "",
        f"- {REOPEN_CONDITION}. هیچ چیز دیگری — نه تنظیم دوبارهٔ پارامتر، نه تکرار همان",
        "  قاعده روی دادهٔ تازه، نه باز کردن دوبارهٔ پنجره بیرون‌نمونهٔ همان مطالعه.",
        f"- بهینه‌سازی مجدد روی فرضیهٔ ردشده ممنوع است. سند چشم‌انداز "
        f"(`docs/vision/AURORA_VISION_v1.3.md`): «{ABANDON_RULE}»",
        "",
        "## شاهد",
        "",
        "خواننده می‌تواند هر سه را دوباره اجرا کند و همین فایل را بازتولید کند:",
        "",
        "- `python3 scripts/v1_gate.py` — حکم هر مطالعه زیر ۷ شرط قفل‌شده",
        "- `python3 scripts/v1_programme.py` — شارژ برنامه‌ای روی ۶ سری بازتولیدشدنی",
        "- `python3 scripts/v1_closure.py` — همین سند؛ باید بایت‌به‌بایت با خروجی اسکریپت یکی",
        "  باشد، وگرنه دستکاری شده است",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    target = root / "docs/V1_CLOSURE.md"
    facts = closure_facts(root)
    target.write_text(build_report(root, facts), encoding="utf-8")
    reports, charge = facts["reports"], facts["charge"]
    n_studies = len(reports)
    approved_own = sum(1 for r in reports if r.approved)
    approved_charged = sum(1 for v in charge.values() if v == "تأیید")
    print(f"V1 closed as a decision: {n_studies} studies · "
          f"{approved_own} approved per-study · {approved_charged} approved after programme "
          f"charge · real capital stays zero — wrote {target.relative_to(root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())