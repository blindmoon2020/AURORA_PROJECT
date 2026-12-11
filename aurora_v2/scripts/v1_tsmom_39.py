"""V1 · the published 12-month rule on 39 symbols, weekly, one configuration, no search.

PRE-REGISTERED IN docs/prereg.json (key `tsmom_weekly_39`) before this file was first run.
One declared configuration means no selection was made, so PBO does not apply — and the gate
accepts that only because the record still matches its hash.

DISCLOSURE, in the same breath: the same rule family was already run on this dataset as a
four-horizon grid at a 60/40 split (docs/V1_WEEKLY_GRID.md, PBO 0.70, rejected). That run stays
in the ledger. This study is the protocol of the published 24-symbol report — 12-month lookback
skipping the last month, long/cash, equal weight, 4 bps — with the universe widened to 39
symbols and the re-decision moved from monthly to weekly so the out-of-sample window carries
enough trades to be judged at all.

    python3 scripts/v1_tsmom_39.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurora.research import grid_study, prereg
from aurora.strategies.verdict import funding_verdict

STUDY_KEY = "tsmom_weekly_39"
PREREG_KEY = "tsmom_weekly_39"
LOOKBACK = 252
SPLIT = 0.7


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    locked = next((r for r in json.loads((root / "docs/prereg.json").read_text(encoding="utf-8"))
                   if r.get("key") == PREREG_KEY), None)
    if locked is None or not prereg.verify(locked):
        print("no verified pre-registration for this study; refusing to run")
        return 1
    print(f"pre-registration verified: {locked['digest']}")

    grid, closes = grid_study.load_dataset(root / grid_study.DATASET)
    result = grid_study.study(grid, closes, lookbacks=(LOOKBACK,), split=SPLIT)

    # Sensitivity, not the gate's number: charge this study for the four grid configurations the
    # same family already ran on this dataset. If that deflation is applied, does it still clear?
    family = grid_study.study(grid, closes)
    charged = funding_verdict(result.runs[0].daily[result.oos_start:],
                              [r.oos_sharpe for r in family.runs] + [result.runs[0].oos_sharpe])
    charged_dsr = round(charged.dsr, 3)

    lines = [
        "# V1 · تکرار قاعده منتشرشده ۱۲ ماهه روی ۳۹ نماد، بازتوزین هفتگی (تولیدشده، دستی ویرایش نکنید)",
        "",
        "این فایل با `python3 scripts/v1_tsmom_39.py` ساخته می‌شود. پیش از اجرا در `docs/prereg.json`",
        f"قفل شده بود (کلید `{PREREG_KEY}`، اثر انگشت `{locked['digest']}`) و اسکریپت هش را",
        "پیش از محاسبه بررسی می‌کند.",
        "",
        "**افشا:** همین خانواده قاعده قبلاً روی همین داده به‌صورت شبکه چهار افقی با تقسیم ۶۰/۴۰",
        "اجرا و رد شد (`docs/V1_WEEKLY_GRID.md`، PBO ۰.۷۰). این مطالعه همان پروتکل گزارش منتشرشده",
        "است — بازده ۱۲ ماهه با حذف ماه آخر، فقط خرید یا نقد، وزن برابر، هزینه ۴ نقطه پایه — با",
        "جهان ۳۹ نمادی و بازتوزین هفتگی تا دوره بیرون‌نمونه به اندازه کافی معامله داشته باشد.",
        "",
        f"- داده: `{grid_study.DATASET}`",
        f"- نمادها: **{result.symbols_used}** · سال: **{result.years}**",
        f"- تقسیم: **۷۰٪ درون‌نمونه / ۳۰٪ بیرون‌نمونه** (همان تقسیم گزارش منتشرشده)",
        f"- معامله بیرون‌نمونه: **{result.oos_trades}**",
        f"- نسبت سود بیرون‌نمونه: **{result.oos_profit_factor}**",
        f"- شارپ بیرون‌نمونه: **{result.oos_sharpe}** · حداکثر افت: {result.max_drawdown_pct}٪",
        f"- شارپ تعدیل‌شده (DSR، trials=1): **{result.dsr}**",
        "- PBO: قابل اعمال نیست — یک پیکربندی اعلام‌شده، بدون جست‌وجو",
        f"- حساسیت: اگر همین خانواده (چهار افق در تقسیم ۶۰/۴۰ + این اجرا) به‌عنوان آزمایش‌های"
        f" یک برنامه شارژ شود، DSR = **{charged_dsr}**",
        "",
        "> یک پیکربندی، یک آزمون. هیچ پارامتری جست‌وجو نشده و انتخاب درون‌نمونه‌ای وجود ندارد؛",
        "> به همین دلیل شرط PBO در دروازه «قابل اعمال نیست» می‌گیرد، نه «گذشته». اگر این عدد",
        "> ضعیف باشد، مطالعه رد می‌شود — همان‌طور که چهار مطالعه قبلی رد شدند.",
        ">",
        "> عدد حساسیت بالا خودش را نشان می‌دهد: دروازه هر مطالعه را جدا می‌سنجد، ولی برنامه",
        "> پژوهشی یک کل است. اگر کل خانواده شارژ شود، این مطالعه آستانه را رد نمی‌کند. حکم",
        "> «تأیید» یعنی «این مطالعه با یک پیکربندی قفل‌شده و بدون جست‌وجو از هفت شرط گذشت»،",
        "> نه «این خانواده اثبات شد».",
        "",
        f"*حکم دروازه V1: `python3 scripts/v1_gate.py`*",
        "",
    ]
    (root / "docs/V1_TSMOM_39.md").write_text("\n".join(lines), encoding="utf-8")

    path = root / "docs/v1_studies.json"
    studies = json.loads(path.read_text(encoding="utf-8"))
    record = {
        "key": STUDY_KEY,
        "hypothesis": locked["hypothesis"],
        "source": "docs/V1_TSMOM_39.md (تولیدشده با scripts/v1_tsmom_39.py)",
        "symbols": result.symbols_used,
        "years": result.years,
        "oos_trades": result.oos_trades,
        "oos_profit_factor": result.oos_profit_factor,
        "deflated_sharpe": result.dsr,
        "trials": 1,
        "prereg": PREREG_KEY,
        "note": ("یک پیکربندی اعلام‌شده پیش از اجرا؛ PBO قابل اعمال نیست. "
                 "شبکه چهار افقی با تقسیم ۶۰/۴۰ روی همین داده رد شد (PBO ۰.۷۰)."),
    }
    studies = [r for r in studies if r.get("key") != STUDY_KEY] + [record]
    path.write_text(json.dumps(studies, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(json.dumps({"selected": result.selected, "trades": result.oos_trades,
                      "dsr_family_charged": charged_dsr,
                      "pf": result.oos_profit_factor, "sharpe": result.oos_sharpe,
                      "dsr": result.dsr, "pbo": result.pbo}, ensure_ascii=False))
    print(f"wrote docs/V1_TSMOM_39.md and {STUDY_KEY}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
