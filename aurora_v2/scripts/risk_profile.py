"""Write docs/RISK_PROFILE.md from the questionnaire, the segments and the model catalogue.

The suitability instrument is the part of the platform a client meets first, and it is the part
where a plausible-sounding number is easiest to invent. This report is generated from the code
that actually scores a client - item counts, reverse-scored items, segment cut points, the 1..7
risk level and the models each segment may receive - so a reader can check the document against
the scorer instead of trusting prose.

It publishes no reliability coefficient. Alpha needs at least 30 respondents and none have been
recorded yet; the section says so and names the file and format that would change it.

    python3 scripts/risk_profile.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurora.advice import models as mdl
from aurora.advice import psy_life_items as life
from aurora.advice import psychometrics as psy
from aurora.advice import reliability as rel

LIFE_LABELS = {
    life.EXPERIENCE: "تجربه واقعی بازار",
    life.LIQUIDITY: "نقدینگی لازم",
    life.OBLIGATIONS: "تعهدات غیرقابل‌توقف",
    life.HISTORY: "واکنش به ضرر گذشته",
}

SCORE_WEIGHTS = (("تحمل ریسک", 0.40), ("زیان‌گریزی (معکوس)", 0.20), ("افق زمانی", 0.10),
                 ("تأثیرپذیری از جمع (معکوس)", 0.10), ("دانش بازار", 0.10),
                 ("نظم اجرایی", 0.10))


def _counts():
    mapping = rel.item_dimension_map()
    psych = {d: sum(1 for it in psy.ITEMS if it.dimension == d) for d in psy.DIMENSIONS}
    life_counts = {d: sum(1 for it in life.LIFE_ITEMS if it.dimension == d)
                   for d in life.LIFE_DIMENSIONS}
    reverse = sum(1 for it in psy.ITEMS if it.reverse) + \
        sum(1 for it in life.LIFE_ITEMS if it.reverse)
    return mapping, psych, life_counts, reverse


def build_report() -> str:
    mapping, psych, life_counts, reverse = _counts()
    total_items = len(psy.ITEMS) + len(life.LIFE_ITEMS)

    lines = [
        "# پروفایل ریسک و پرسشنامه (تولیدشده، دستی ویرایش نکنید)",
        "",
        "این فایل با `python3 scripts/risk_profile.py` از خود کدِ امتیازدهی ساخته می‌شود؛ "
        "هر تغییر دستی در آن در اجرای بعدی از بین می‌رود.",
        "",
        f"- پرسش‌ها: **{total_items}** · ابعاد: **{len(set(mapping.values()))}** · "
        f"سگمنت: **{len(psy.SEGMENTS)}** · سطح ریسک: **{len(psy.RISK_LEVELS)}** · "
        f"مدل سبد: **{len(mdl.MODELS)}** · پرسش معکوس: **{reverse}**",
        "",
        "## ۱. دو بخش ابزار",
        "",
        "| بخش | پرسش | ابعاد | چه چیزی را می‌سنجد |",
        "| --- | --- | --- | --- |",
        f"| بخش ۱ (`psychometrics.py`) | {len(psy.ITEMS)} | {len(psy.DIMENSIONS)} | "
        "شخص: تحمل ریسک، زیان‌گریزی، نظم، دانش، افق، تأثیرپذیری از جمع |",
        f"| بخش ۲ (`psy_life_items.py`) | {len(life.LIFE_ITEMS)} | {len(life.LIFE_DIMENSIONS)} | "
        "زندگی: تجربه، نقدینگی لازم، تعهدات، واکنش به ضرر گذشته |",
        "",
        "بخش ۲ به‌عنوان **سقف** وارد می‌شود، نه تنبیه: افق کوتاه یک واقعیت است که ریسک را "
        "محدود می‌کند، نه نقطه‌ضعف شخصیت.",
        "",
        "در جادوگر وب (`/app`)، گام ۱ همان ۲۴ پرسش بخش ۱ را می‌پرسد؛ بخش ۲ (زندگی) در مسیر "
        "ظرفیت و دارایی (`aurora/advice/onboarding.py`) سنجیده می‌شود.",
        "",
        "## ۲. ابعاد و تعداد پرسش",
        "",
        "| بُعد | برچسب | پرسش |",
        "| --- | --- | --- |",
    ]
    for dim in psy.DIMENSIONS:
        lines.append(f"| `{dim}` | {psy.DIMENSION_LABELS[dim]} | {psych[dim]} |")
    for dim in life.LIFE_DIMENSIONS:
        lines.append(f"| `{dim}` | {LIFE_LABELS[dim]} | {life_counts[dim]} |")

    lines += [
        "",
        "## ۳. امتیازدهی (همان که در کد اجرا می‌شود)",
        "",
        "- هر بُعد ۰ تا ۱۰۰؛ پرسش معکوس قبل از میانگین‌گیری برمی‌گردد.",
        "- نمره کل = میانگین وزنی زیر، سپس کسر جریمه‌های ناسازگاری، محدود به بازه ۰ تا ۱۰۰.",
        "",
        "| مؤلفه | وزن |",
        "| --- | --- |",
    ]
    for label, weight in SCORE_WEIGHTS:
        lines.append(f"| {label} | {weight:.2f} |")

    lines += [
        "",
        "**جریمه‌های ناسازگاری (بدون استثنا):**",
        "",
        "| نشانه | جریمه |",
        "| --- | --- |",
        "| تحمل اعلامی بالا با زیان‌گریزی شدید | ۶ |",
        "| نظم پایین (نمره ≤ ۳۵) | ۵ |",
        "| تأثیرپذیری بالا از جمع (نمره ≥ ۶۵) | ۴ |",
        "| افق کوتاه با ریسک بالا | ۸ |",
        "| همه پاسخ‌ها یکسان (straight-lining) | نشانه ثبت می‌شود، عدد پنهان نمی‌شود |",
        "",
        "## ۴. سطح ریسک ۱ تا ۷",
        "",
        "| سطح | از نمره | برچسب |",
        "| --- | --- | --- |",
    ]
    for number, lower, label in psy.RISK_LEVELS:
        lines.append(f"| {number} | {lower:.0f} | {label} |")

    lines += [
        "",
        "## ۵. سگمنت و سبد مجاز",
        "",
        "| سگمنت | بازه نمره | سقف دارایی ریسکی | حداکثر افت اعلامی | مدل‌ها (اولی پیش‌فرض) |",
        "| --- | --- | --- | --- | --- |",
    ]
    for seg in psy.SEGMENTS:
        upper = "۱۰۰" if seg.max_score > 100 else f"{seg.max_score:.0f}"
        models = "، ".join(seg.models)
        lines.append(f"| {seg.label} (`{seg.key}`) | {seg.min_score:.0f}–{upper} | "
                     f"{seg.risk_asset_cap:.0%} | {seg.max_drawdown_pct:.0f}% | {models} |")

    lines += [
        "",
        "هر سگمنت فقط از میان مدل‌های منتشرشده در `aurora/advice/models.py` انتخاب می‌کند؛ "
        "سبد بعد از دیدن پاسخ‌ها ساخته نمی‌شود.",
        "",
        "## ۶. قابلیت اعتماد (آلفای کرونباخ)",
        "",
        f"- حداقل پاسخ‌دهنده برای انتشار عدد: **{rel.MIN_RESPONDENTS}**؛ "
        f"حداقل پرسش هر بُعد: **{rel.MIN_ITEMS}**.",
        "- باندها: " + "، ".join(f"≥ {t:.1f} «{label}»" for t, label in rel.BANDS) + ".",
        "- **عدد امروز منتشر نمی‌شود**، چون هیچ پاسخ واقعی ثبت نشده است. آلفا روی چند "
        "پاسخ، نویز با ظاهر شواهد است.",
        "",
        "برای فعال شدن عدد، پاسخ‌ها با این قالب در `journal/psy_responses.jsonl` ثبت می‌شوند "
        "(هر خط یک پاسخ‌دهنده، بی‌نام) و `python3 scripts/reliability.py` اجرا می‌شود:",
        "",
        '```json',
        '{"ts": 1796967914, "items": {"q1": 2, "q2": 1, "q3": 2, "L01": 3}}',
        '```',
        "",
        "## ۷. داده و رضایت",
        "",
        "- ارزیابی در همان درخواست امتیازدهی می‌شود؛ این نسخه پاسخ خام را در پایگاه داده "
        "ذخیره نمی‌کند.",
        "- برای آلفا فقط پاسخ پرسش‌ها لازم است، نه نام و نه شناسه؛ ثبت با شناسه انسانی "
        "ممنوع است.",
        "- نتیجه ارزیابی یک **محدودیت** است (سقف دارایی ریسکی و حداکثر افت)، نه وعده بازده.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    target = root / "docs/RISK_PROFILE.md"
    text = build_report()
    target.write_text(text, encoding="utf-8")
    print(f"wrote {target.relative_to(root)} · "
          f"{len(psy.ITEMS) + len(life.LIFE_ITEMS)} items · {len(psy.SEGMENTS)} segments")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
