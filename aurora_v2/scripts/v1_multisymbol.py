"""V1 · one frozen rule, 24 symbols, 20 years — with trade-level out-of-sample results.

This closes the gap the gate exposed: earlier V1 reports recorded portfolio Sharpe but never the
out-of-sample trade count or profit factor, so the gate could not be evaluated at all.

PRE-REGISTERED BEFORE THE RUN (no parameter was searched; trials = 1):
  universe   24 liquid proxies across equity, bonds, credit, commodities, crypto
  signal     12-month return skipping the most recent month
  cadence    monthly (21 trading days), long/cash only, equal weight across sleeves
  cost       4 bps per unit of turnover
  split      first 70% of the common calendar in-sample, last 30% out-of-sample
  gate       the seven conditions in aurora/governance/v1_gate.py

    python3 scripts/v1_multisymbol.py
"""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurora.data import clean_candles, fetch_yahoo
from aurora.research import multisymbol
from aurora.strategies.verdict import funding_verdict

UNIVERSE = [
    "SPY", "QQQ", "IWM", "EFA", "EEM", "EWJ", "EWU", "EWZ",
    "TLT", "IEF", "LQD", "HYG", "GLD", "SLV", "DBC", "USO",
    "XLE", "XLU", "VNQ", "UUP", "GDX", "XME", "EWI", "BTC-USD",
]
STUDY_KEY = "tsmom_multisymbol_24"


def load(symbol: str):
    candles, _ = fetch_yahoo(symbol, "1d", "20y", cache_dir="data_cache")
    clean, _ = clean_candles(candles, profile="generic")
    # align on the calendar date, not the timestamp: an ETF opens 13:30 UTC and crypto 00:00,
    # so timestamp keys would leave one asset class with no overlapping bars at all.
    return {datetime.fromtimestamp(c.ts, tz=timezone.utc).date(): c.close for c in clean}


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    closes = {}
    for symbol in UNIVERSE:
        try:
            closes[symbol] = load(symbol)
            print(f"  {symbol}: {len(closes[symbol])} bars")
        except Exception as exc:
            print(f"  {symbol}: skipped ({str(exc)[:60]})")
        time.sleep(1)

    if not closes:
        print("no data fetched; nothing written")
        return 1

    grid = sorted(closes["SPY"]) if "SPY" in closes else sorted(next(iter(closes.values())))
    results = [multisymbol.simulate_symbol(sym, multisymbol.forward_fill(grid, table))
               for sym, table in closes.items()]
    oos_start = int(len(grid) * 0.7)
    study = multisymbol.summarize(results, oos_start)

    portfolio = multisymbol.portfolio_daily(results)[oos_start:]
    verdict = funding_verdict(portfolio, [study.oos_sharpe], periods_per_year=252)

    trades = multisymbol.trades_after(results, oos_start)
    gross_profit = sum(t.net_return for t in trades if t.net_return > 0)
    top = max(trades, key=lambda t: t.net_return) if trades else None
    top_share = (100.0 * top.net_return / gross_profit) if top and gross_profit > 0 else 0.0

    lines = [
        "# V1 · یک قاعده ثابت روی ۲۴ نماد، ۲۰ سال (تولیدشده، دستی ویرایش نکنید)",
        "",
        "این فایل با `python3 scripts/v1_multisymbol.py` ساخته می‌شود. قاعده پیش از اجرا",
        "قفل شده بود: بازده ۱۲ ماهه با حذف ماه آخر، بازتوزین ماهانه، فقط خرید یا نقد،",
        "هزینه ۴ نقطه پایه در هر تغییر موقعیت، بدون جست‌وجوی پارامتر (trials = 1).",
        "",
        f"- نمادهای واردشده: **{study.symbols_used}** از {len(UNIVERSE)}",
        f"- سال داده: **{study.years}**",
        f"- معامله خارج‌نمونه (۳۰٪ آخر): **{study.oos_trades}**",
        f"- نسبت سود خارج‌نمونه: **{study.oos_profit_factor}**",
        f"- شارپ خارج‌نمونه: **{study.oos_sharpe}** · حداکثر افت: {study.max_drawdown_pct}٪",
        f"- شارپ تعدیل‌شده (DSR، trials=1): **{verdict.dsr:.3f}** · t: {verdict.t_stat:.2f}",
        "- PBO: اندازه‌گیری نشده — قاعده ثابت است و شبکه‌ای جست‌وجو نشده",
        f"- بزرگ‌ترین معامله: **{top.symbol}** با {100.0 * top.net_return:+.0f}٪ که "
        f"{top_share:.0f}٪ سود ناخالص را می‌سازد" if top else "- معامله‌ای بسته نشد",
        "",
        "> DSR با trials=1 یعنی هیچ پارامتری جست‌وجو نشده؛ انتخاب جهان نمادها (نقدشوندگی) "
        "در این عدد حساب نشده و باید در حکم نهایی دیده شود.",
        "",
        "| نماد | کندل | معامله خارج‌نمونه | نسبت سود | بازده خارج‌نمونه ٪ |",
        "| --- | --- | --- | --- | --- |",
    ]
    for result in sorted(results, key=lambda r: r.symbol):
        trades = multisymbol.trades_after([result], oos_start)
        pf = multisymbol.profit_factor(trades)
        growth = 1.0
        for r in result.daily_net[oos_start:]:
            growth *= 1.0 + r
        pf_text = "—" if not trades else (f"{pf:.2f}" if pf != float("inf") else "∞")
        lines.append(f"| {result.symbol} | {result.bars} | {len(trades)} | {pf_text} "
                     f"| {100.0 * (growth - 1.0):+.1f} |")
    lines += ["", f"*حکم دروازه V1: `python3 scripts/v1_gate.py`*", ""]

    (root / "docs/V1_MULTISYMBOL.md").write_text("\n".join(lines), encoding="utf-8")

    path = root / "docs/v1_studies.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    record = {
        "key": STUDY_KEY,
        "hypothesis": "مومنتوم زمانی ۱۲ ماهه با بازتوزین ماهانه روی ۲۴ نماد، قاعده ثابت",
        "source": "docs/V1_MULTISYMBOL.md (تولیدشده با scripts/v1_multisymbol.py)",
        "symbols": study.symbols_used,
        "years": study.years,
        "oos_trades": study.oos_trades,
        "oos_profit_factor": study.oos_profit_factor,
        "deflated_sharpe": round(verdict.dsr, 3),
        "trials": study.trials,
        "note": "PBO اندازه‌گیری نشده: قاعده ثابت است و شبکه‌ای جست‌وجو نشده.",
    }
    records = [r for r in records if r.get("key") != STUDY_KEY] + [record]
    path.write_text(json.dumps(records, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(f"study: {study.as_dict()}")
    print(f"DSR {verdict.dsr:.3f} · wrote docs/V1_MULTISYMBOL.md and {STUDY_KEY}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
