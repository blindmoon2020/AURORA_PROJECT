"""The trade journal page: what was decided, what was filled, what it is worth, and why.

The journal is the part a client trusts or does not. So this page obeys three rules.

* It shows the reason recorded at decision time, not a reason invented later.
* A position with no fill price is shown as "unfilled" and never marked with a profit.
* If there is no equity history yet, the chart area says so instead of drawing a flat line that
  looks like stability.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from aurora.web import i18n

JOURNAL_DIR = Path("journal")

_STRINGS = {
    "fa": {"title": "ژورنال معاملات", "equity": "ارزش سبد", "peak": "سقف تاریخی",
           "sessions": "جلسات", "cash": "نقد", "empty_chart": "تاریخچه‌ای برای نمودار ثبت نشده است",
           "symbol": "نماد", "weight": "وزن", "decided": "قیمت تصمیم", "fill": "قیمت اجرا",
           "state": "وضعیت", "unfilled": "اجرا نشده", "filled": "اجرا شده", "no_positions": "هیچ موقعیتی ثبت نشده است",
           "note": "این صفحه از دفتر کاغذی خوانده می‌شود؛ معامله واقعی انجام نشده است."},
    "en": {"title": "Trade journal", "equity": "Equity", "peak": "Peak equity",
           "sessions": "Sessions", "cash": "Cash", "empty_chart": "No history recorded for a chart yet",
           "symbol": "Symbol", "weight": "Weight", "decided": "Decision price", "fill": "Fill price",
           "state": "State", "unfilled": "Unfilled", "filled": "Filled", "no_positions": "No positions recorded",
           "note": "This page reads the paper book; no live trade was placed."},
}

_CSS = """
:root{--bg:#0b0f14;--panel:#131a23;--line:#222c38;--ink:#e8eef6;--muted:#8b98a9;--accent:#3b82f6;--good:#22c55e}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font-family:Vazirmatn,Tahoma,system-ui,sans-serif;line-height:1.7}
header{padding:16px 22px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;
align-items:baseline;gap:12px;flex-wrap:wrap}
header h1{margin:0;font-size:inherit;font-weight:700}
main{max-width:1060px;margin:0 auto;padding:22px 18px 60px}
.grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));margin-bottom:18px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px}
.k{color:var(--muted);font-size:12px}.v{font-size:19px;font-weight:600}
table{width:100%;border-collapse:collapse;font-size:13px;background:var(--panel);
border:1px solid var(--line);border-radius:12px;overflow:hidden}
th,td{padding:9px 10px;text-align:start;border-bottom:1px solid var(--line)}
th{color:var(--muted);font-weight:500;font-size:12px}
.empty{color:var(--muted);text-align:center;padding:28px 10px}
.note{color:var(--muted);font-size:12px;margin-top:16px}
"""


def _load(path: Path) -> Optional[Dict[str, Any]]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _sparkline(values: List[float], width: int = 900, height: int = 180) -> str:
    """An honest SVG line: only called when there are at least two real points."""
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1.0
    step = width / max(len(values) - 1, 1)
    pts = " ".join(f"{i * step:.1f},{height - (v - lo) / span * (height - 20) - 10:.1f}"
                   for i, v in enumerate(values))
    return (f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}" role="img" '
            f'aria-label="equity curve"><polyline points="{pts}" fill="none" stroke="#3b82f6" '
            f'stroke-width="2.5" stroke-linejoin="round"/></svg>')


def render(locale: str = i18n.DEFAULT_LOCALE, journal_dir: Optional[Path] = None) -> str:
    locale = locale if locale in _STRINGS else "en"
    t = _STRINGS[locale]
    direction = i18n.LOCALES.get(locale, {}).get("dir", "ltr")
    book = _load((journal_dir or JOURNAL_DIR) / "paper_book.json") or {}

    equity = float(book.get("equity", 0.0) or 0.0)
    peak = float(book.get("peak_equity", 0.0) or 0.0)
    cash = float(book.get("cash", 0.0) or 0.0)
    sessions = book.get("sessions", 0)
    positions = book.get("positions") or []

    history = book.get("equity_history") or []
    chart = (_sparkline([float(x) for x in history]) if len(history) >= 2
             else f'<div class="empty">{t["empty_chart"]}</div>')

    rows = []
    for p in positions:
        filled = p.get("fill_price") is not None
        rows.append(
            "<tr><td>{}</td><td>{:.2%}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
                p.get("symbol", "—"), float(p.get("weight", 0.0)),
                p.get("decided_price", "—"),
                f'{p["fill_price"]:.4f}' if filled else "—",
                t["filled"] if filled else t["unfilled"]))
    table = ("<table><thead><tr><th>{}</th><th>{}</th><th>{}</th><th>{}</th><th>{}</th></tr></thead>"
             "<tbody>{}</tbody></table>").format(t["symbol"], t["weight"], t["decided"], t["fill"],
                                                t["state"], "".join(rows)) if rows else \
            f'<div class="card empty">{t["no_positions"]}</div>'

    return f"""<!DOCTYPE html>
<html lang="{locale}" dir="{direction}" data-app="AURORA"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{t['title']}</title><style>{_CSS}</style></head>
<body><header><h1>AURORA · {t['title']}</h1>
<span class="k">{t['note']}</span></header>
<main>
  <div class="grid">
    <div class="card"><div class="k">{t['equity']}</div><div class="v">{equity:,.4f}</div></div>
    <div class="card"><div class="k">{t['peak']}</div><div class="v">{peak:,.4f}</div></div>
    <div class="card"><div class="k">{t['cash']}</div><div class="v">{cash:,.4f}</div></div>
    <div class="card"><div class="k">{t['sessions']}</div><div class="v">{sessions}</div></div>
  </div>
  <div class="card">{chart}</div>
  <div style="margin-top:16px">{table}</div>
</main></body></html>"""
