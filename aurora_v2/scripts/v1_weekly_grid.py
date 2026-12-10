"""V1 · the locked grid of trend horizons on 39 real symbols, measured once.

PRE-REGISTERED IN docs/prereg.json (key `tsmom_weekly_grid_39`, digest verified before the run):
  dataset    datasets/v1_weekly_closes.csv — a pinned snapshot of real Yahoo daily closes
  universe   39 liquid proxies across equities, sectors, bonds, credit, commodities, FX, crypto
  signal     12/6/3/1-month return skipping the most recent month, re-decided weekly
  selection  the horizon with the best in-sample Sharpe (first 60% of the calendar)
  measure    out-of-sample trades, profit factor, Sharpe, PBO on the same grid, deflated Sharpe
  cost       4 bps per unit of turnover

    python3 scripts/v1_weekly_grid.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurora.research import grid_study, prereg

STUDY_KEY = "tsmom_weekly_grid_39"


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    records = json.loads((root / "docs/prereg.json").read_text(encoding="utf-8"))
    locked = next((r for r in records if r.get("key") == STUDY_KEY), None)
    if locked is None:
        print("no pre-registration for this study; refusing to run")
        return 1
    if not prereg.verify(locked):
        print("pre-registration digest does not verify; the record was edited after locking")
        return 1
    print(f"pre-registration verified: {locked['digest']}")

    grid, closes = grid_study.load_dataset(root / grid_study.DATASET)
    result = grid_study.study(grid, closes)

    rows = [
        "# V1 · شبکه قفل‌شده افق‌های روند روی ۳۹ نماد واقعی (تولیدشده، دستی ویرایش نکنید)",
        "",
        "این فایل با `python3 scripts/v1_weekly_grid.py` ساخته می‌شود. فرضیه و شبکه پیش از اجرا در",
        f"`docs/prereg.json` قفل شده بود (کلید `{STUDY_KEY}`، اثر انگشت `{locked['digest']}`) و",
        "اسکریپت پیش از محاسبه، اثر انگشت را بررسی می‌کند.",
        "",
        f"- داده: `{grid_study.DATASET}` — عکس فوری بستهٔ نهایی کندل روزانه واقعی یاهو",
        f"- نمادها: **{result.symbols_used}** · سال: **{result.years}**",
        f"- افق برنده درون‌نمونه: **{result.selected}** (فقط با شارپ درون‌نمونه انتخاب شد)",
        f"- معامله بیرون‌نمونه (۴۰٪ آخر): **{result.oos_trades}**",
        f"- نسبت سود بیرون‌نمونه: **{result.oos_profit_factor}**",
        f"- شارپ بیرون‌نمونه: **{result.oos_sharpe}** · حداکثر افت: {result.max_drawdown_pct}٪",
        f"- شارپ تعدیل‌شده (DSR، trials={result.trials}): **{result.dsr}**",
        f"- PBO روی همان شبکه: **{result.pbo}** ({result.pbo_combinations} ترکیب CSCV)",
        f"- MinBTL لازم برای {result.trials} آزمایش: **{result.min_btl_years}** سال",
        "",
        "| افق | شارپ درون‌نمونه | شارپ بیرون‌نمونه | معامله بیرون‌نمونه | نسبت سود |",
        "| --- | --- | --- | --- | --- |",
    ]
    for run in result.runs:
        rows.append(f"| {run.config.lookback} روز | {run.is_sharpe} | {run.oos_sharpe} "
                    f"| {run.oos_trades} | {run.oos_profit_factor} |")
    rows += [
        "",
        "> افق برنده با شارپ **درون‌نمونه** انتخاب شد و اعداد بالا از همان افق در دوره‌ای است که",
        "> در انتخاب هیچ نقشی نداشت. PBO و DSR هر دو هزینهٔ چهار آزمایش را می‌پردازند؛ اگر عدد",
        "> ضعیف باشد، حکم دروازه ضعیف است و همین گزارش می‌گوید.",
        "",
        "*حکم دروازه V1: `python3 scripts/v1_gate.py`*",
        "",
    ]
    (root / "docs/V1_WEEKLY_GRID.md").write_text("\n".join(rows), encoding="utf-8")

    path = root / "docs/v1_studies.json"
    studies = json.loads(path.read_text(encoding="utf-8"))
    record = {
        "key": STUDY_KEY,
        "hypothesis": locked["hypothesis"],
        "source": "docs/V1_WEEKLY_GRID.md (تولیدشده با scripts/v1_weekly_grid.py)",
        "symbols": result.symbols_used,
        "years": result.years,
        "oos_trades": result.oos_trades,
        "oos_profit_factor": result.oos_profit_factor,
        "deflated_sharpe": result.dsr,
        "pbo": result.pbo,
        "trials": result.trials,
        "note": f"افق برنده {result.selected}؛ شبکه پیش از اجرا قفل شده بود (prereg {locked['digest']}).",
    }
    studies = [r for r in studies if r.get("key") != STUDY_KEY] + [record]
    path.write_text(json.dumps(studies, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(json.dumps(result.as_dict(), ensure_ascii=False, indent=1))
    print(f"wrote docs/V1_WEEKLY_GRID.md and {STUDY_KEY}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
