"""Run one declared cross-sectional rule and write its report plus its ledger row.

The rule and its configuration are locked in ``docs/prereg.json`` before this script runs, and
the hash is verified here — the same contract as ``scripts/v1_tsmom_39.py``. Two published
formations exist (see ``aurora/research/cross_section.py``); each is a separate study because
the gate judges studies, not families.

    python3 scripts/v1_cross_section.py xsec_momentum_12_1
    python3 scripts/v1_cross_section.py high_52_week
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurora.research import cross_section, grid_study, prereg

DOCS = {
    "xsec_momentum_12_1": ("docs/V1_XSEC_MOMENTUM.md", "مومنتوم مقطعی ۱۲ منهای ۱ ماه"),
    "high_52_week": ("docs/V1_HIGH52.md", "نزدیکی به سقف ۵۲ هفته"),
    "dual_momentum_39": ("docs/V1_DUAL_MOMENTUM.md", "مومنتوم دوگانه روی ۳۹ نماد"),
    "faber_sma210": ("docs/V1_FABER_SMA.md", "قاعده میانگین متحرک ۱۰ ماهه روی ۳۹ نماد"),
}
SPLIT = 0.7

# Stated in the ledger, not only in the report: which studies share a formation. The gate judges
# studies one by one by design; this note is what stops a reader from counting one signal twice.
NOTES = {
    "xsec_momentum_12_1": "قاعده منتشرشده و ثابت، بازتصمیم هفتگی اعلام‌شده، بدون جست‌وجوی پارامتر؛ PBO قابل اعمال نیست.",
    "high_52_week": "قاعده منتشرشده و ثابت، بازتصمیم هفتگی اعلام‌شده، بدون جست‌وجو؛ PBO قابل اعمال نیست.",
    "dual_momentum_39": "گونه‌ای از همان شکل‌دهی مومنتوم مقطعی با فیلتر مطلق؛ تأیید جداگانه آن یک سیگنال را دو بار نمی‌شمارد — بخش «تأیید برنامه‌ای» را بخوانید.",
    "faber_sma210": "قاعده منتشرشده و ثابت قیمت در برابر میانگین ۲۱۰ روزه، بازتصمیم هفتگی، بدون جست‌وجو.",
}


def main(argv) -> int:
    if len(argv) < 2 or argv[1] not in cross_section.RULES:
        print(f"usage: {Path(argv[0]).name} <{'|'.join(sorted(cross_section.RULES))}>")
        return 2
    key = argv[1]
    book = cross_section.RULES[key]
    root = Path(__file__).resolve().parents[1]

    locked = next((r for r in json.loads((root / "docs/prereg.json").read_text(encoding="utf-8"))
                   if r.get("key") == key), None)
    if locked is None or not prereg.verify(locked):
        print("no verified pre-registration for this study; refusing to run")
        return 1
    print(f"pre-registration verified: {locked['digest']}")

    grid, closes = grid_study.load_dataset(root / grid_study.DATASET)
    result = cross_section.study(grid, closes, grid_study.UNIVERSE, book.signal, key,
                                 book.config, split=SPLIT)
    doc, title = DOCS[key]

    if book.config.top_fraction >= 1.0:
        hold = "هر نمادی که سیگنال مثبت دارد، وزن برابر، بقیه نقد"
    elif book.config.min_score is None:
        hold = "نیمه قوی‌تر جهان، وزن برابر، بقیه نقد"
    else:
        hold = "نیمه قوی‌تر جهان با فیلتر مطلق (فقط سیگنال مثبت)، وزن برابر، بقیه نقد"
    disclosure = [
        "**افشا، پیش از خواندن حکم:** بازتصمیم هفتگی یک انتخاب اجرایی اعلام‌شده است، نه پارامتری",
        "که جست‌وجو شده باشد. با بازتصمیم ماهانه، همین قاعده رتبه‌بندی روی همین داده ۱۴۷ معامله",
        "بیرون‌نمونه می‌داد که ساختاراً زیر آستانه ۳۰۰ معامله دروازه است و دروازه اجازه جابه‌جایی",
        "ندارد. این عدد در گزارش ثبت شده تا خواننده بداند چرا هفتگی انتخاب شد.",
    ]

    lines = [
        f"# V1 · {title} (تولیدشده، دستی ویرایش نکنید)",
        "",
        f"این فایل با `python3 scripts/v1_cross_section.py {key}` ساخته می‌شود. قاعده پیش از اجرا",
        f"در `docs/prereg.json` قفل شده بود (کلید `{key}`، اثر انگشت `{locked['digest']}`).",
        "",
        f"- قاعده منتشرشده: {book.citation}",
        f"- داده: `{grid_study.DATASET}`",
        f"- نمادها: **{result.symbols_used}** · سال: **{result.years}**",
        f"- بازتصمیم: **هفتگی** (گام {book.config.step} روز معاملاتی) · نگهداشت: {hold}",
        f"- تقسیم: **۷۰٪ درون‌نمونه / ۳۰٪ بیرون‌نمونه**",
        f"- معامله بیرون‌نمونه: **{result.oos_trades}**",
        f"- نسبت سود بیرون‌نمونه: **{result.oos_profit_factor}**",
        f"- شارپ بیرون‌نمونه: **{result.oos_sharpe}** · حداکثر افت: {result.max_drawdown_pct}٪",
        f"- شارپ تعدیل‌شده (DSR، trials=1): **{result.dsr}**",
        "- PBO: قابل اعمال نیست — یک پیکربندی اعلام‌شده، بدون جست‌وجو",
        "",
        *disclosure,
        "",
        "> یک قاعده، یک پیکربندی، یک آزمون. اگر عدد ضعیف باشد، مطالعه رد می‌شود — همان‌طور که",
        "> چهار مطالعه قبلی این مخزن رد شدند و در دفتر ماندند.",
        "",
        "*حکم دروازه V1: `python3 scripts/v1_gate.py`*",
        "",
    ]
    (root / doc).write_text("\n".join(lines), encoding="utf-8")

    path = root / "docs/v1_studies.json"
    studies = json.loads(path.read_text(encoding="utf-8"))
    record = {
        "key": key,
        "hypothesis": locked["hypothesis"],
        "source": f"{doc} (تولیدشده با scripts/v1_cross_section.py {key})",
        "symbols": result.symbols_used,
        "years": result.years,
        "oos_trades": result.oos_trades,
        "oos_profit_factor": result.oos_profit_factor,
        "deflated_sharpe": result.dsr,
        "trials": 1,
        "prereg": key,
        "note": NOTES.get(key, "قاعده منتشرشده و ثابت، بدون جست‌وجوی پارامتر؛ PBO قابل اعمال نیست."),
    }
    studies = [r for r in studies if r.get("key") != key] + [record]
    path.write_text(json.dumps(studies, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(json.dumps({"study": key, "trades": result.oos_trades, "pf": result.oos_profit_factor,
                      "sharpe": result.oos_sharpe, "dsr": result.dsr}, ensure_ascii=False))
    print(f"wrote {doc} and {key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
