"""Programme-level evidence: what the approved studies look like when charged for each other.

The V1 gate judges one study at a time, on purpose: a single declared rule either cleared the
seven conditions or it did not. But a reader who sees "three approved" is entitled to ask a
different question — if the whole trend programme is charged for every rule it ran, does the
number survive? `scripts/v1_tsmom_39.py` already answers that for one family. This script
answers it for every study whose out-of-sample series can be recomputed from the pinned dataset.

It reports, per study: its own DSR, the DSR after charging the programme, and the verdict under
that charge. It cannot recompute the four legacy studies whose inputs came from live feeds
(EURUSD, the 98-stock value panel); they are listed as not chargeable rather than silently
dropped, because a programme-level number that hides four studies is the same dishonesty as a
per-study number that hides one.

    python3 scripts/v1_programme.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurora.governance import studies as ledger, v1_gate
from aurora.research import cross_section, grid_study
from aurora.stats import sharpe
from aurora.strategies.verdict import funding_verdict

SPLIT = 0.7
NOT_CHARGEABLE = {
    "ema_cross_eurusd_daily": "داده EURUSD از فید زنده آمده و در اسنپ‌شات قفل‌شده نیست",
    "tsmom_global_39": "جهان ۳۹ بازار جهانی با اسنپ‌شات ۳۹ ETF یکسان نیست",
    "tsmom_15": "جهان ۱۵ نمادی شامل جفت‌ارز و رمزارز در اسنپ‌شات نیست",
    "value_trend_98": "پنل ۹۸ سهم و داده بنیادی در اسنپ‌شات نیست",
}


def oos_series(root: Path) -> dict:
    """Out-of-sample daily returns for every study the pinned dataset can reproduce."""
    grid, closes = grid_study.load_dataset(root / grid_study.DATASET)
    out = {}

    single = grid_study.study(grid, closes, lookbacks=(252,), split=SPLIT)
    out["tsmom_weekly_39"] = single.runs[0].daily[single.oos_start:]

    grid_run = grid_study.study(grid, closes)
    out["tsmom_weekly_grid_39"] = grid_run.runs[
        [r.config.key for r in grid_run.runs].index(grid_run.selected)].daily[grid_run.oos_start:]

    for key, book in cross_section.RULES.items():
        daily, _ = cross_section.simulate(
            {s: cross_section.forward_fill(grid, closes[s])
             for s in grid_study.UNIVERSE if s in closes},
            book.signal, book.config)
        out[key] = daily[int(len(daily) * SPLIT):]
    return out


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    series = oos_series(root)
    sharpes = {k: round(sharpe(v, 252), 3) for k, v in series.items()}
    trial_sharpes = list(sharpes.values())
    registered = {s.key: s for s in ledger.load_ledger(root)}

    rows = []
    for key, daily in series.items():
        own = funding_verdict(daily, [sharpes[key]], periods_per_year=252)
        charged = funding_verdict(daily, trial_sharpes, periods_per_year=252)
        study = registered.get(key)
        approved = bool(study) and v1_gate.evaluate(study).approved
        rows.append({
            "key": key,
            "own_dsr": round(own.dsr, 3),
            "charged_dsr": round(charged.dsr, 3),
            "own_verdict": "تأیید" if approved else "رد",
            "charged_verdict": "تأیید" if charged.dsr >= 0.95 else "رد",
        })

    approved_own = [r["key"] for r in rows if r["own_verdict"] == "تأیید"]
    approved_charged = [r["key"] for r in rows if r["charged_verdict"] == "تأیید"]
    n = len(series)

    lines = [
        "# V1 · تأیید برنامه‌ای (تولیدشده، دستی ویرایش نکنید)",
        "",
        "این فایل با `python3 scripts/v1_programme.py` ساخته می‌شود. دروازه V1 هر مطالعه را جدا",
        "می‌سنجد؛ این گزارش همان مطالعه‌ها را یک‌جا شارژ می‌کند تا معلوم شود حکم «تأیید» با",
        "تعدیل چندگانه هم می‌ماند یا نه.",
        "",
        f"- مطالعه‌های قابل بازمحاسبه: **{n}** · آزمایش‌های شارژشده: **{n}**",
        f"- تأیید به‌صورت مطالعه‌به‌مطالعه: **{len(approved_own)}** — {', '.join(approved_own) or 'هیچ'}",
        f"- تأیید پس از شارژ برنامه‌ای: **{len(approved_charged)}** — {', '.join(approved_charged) or 'هیچ'}",
        "",
        "| مطالعه | DSR خودش | DSR با شارژ برنامه | حکم خودش | حکم با شارژ |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in sorted(rows, key=lambda x: -x["own_dsr"]):
        lines.append(f"| {r['key']} | {r['own_dsr']} | {r['charged_dsr']} | "
                     f"{r['own_verdict']} | {r['charged_verdict']} |")

    lines += ["", "## مطالعه‌هایی که در این شارژ نیستند", ""]
    for key, why in NOT_CHARGEABLE.items():
        lines.append(f"- **{key}** — {why}")
    lines += [
        "",
        "> حکم صادقانه: اگر عدد برنامه‌ای ضعیف‌تر از حکم تک‌مطالعه باشد، تصمیم سرمایه باید بر",
        "> اساس عدد برنامه‌ای گرفته شود. دروازه عوض نمی‌شود؛ خواندنِ آن سخت‌گیرانه‌تر می‌شود.",
        "",
    ]
    target = root / "docs/V1_PROGRAMME.md"
    target.write_text("\n".join(lines), encoding="utf-8")

    print(json.dumps({"studies": n, "approved_own": approved_own,
                      "approved_charged": approved_charged}, ensure_ascii=False))
    for r in rows:
        print(f"  {r['key']}: own {r['own_dsr']} · charged {r['charged_dsr']} · {r['charged_verdict']}")
    print(f"wrote {target.relative_to(root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
