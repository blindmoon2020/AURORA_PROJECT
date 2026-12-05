"""The client report: one branded page, in Persian, printable to PDF.

A report is the only artefact a client keeps. It must name each line exactly (instrument, venue,
weight, cost), carry the revision number, and state what is not proven. Persian text needs a real
font, so the PDF is produced by Chrome printing the HTML we generate rather than by a PDF library
that would either need a bundled font or silently drop the language.
"""
from __future__ import annotations

import html
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

from aurora.reports import venue_fees

REVISION = "1.0"
DISCLAIMER = ("این گزارش پیشنهاد سرمایه‌گذاری است، نه وعده بازده. لبه سامانه تا رسیدن به "
              "PF>۱.۳ و DSR>۰.۹۵ اثبات‌نشده است و ارقام ریسک بر پایه داده تاریخی‌اند.")
CHROME_CANDIDATES = ("google-chrome", "chromium", "chromium-browser", "chrome")


def _money(x: float) -> str:
    return f"{x:,.0f}"


def render_html(client: str, currency: str, capital: float,
                allocations: List[Dict[str, object]],
                risk: Optional[Dict[str, object]] = None,
                date_fa: str = "") -> str:
    """Branded RTL report. Every number comes from the caller; nothing is invented here."""
    costs = venue_fees.allocation_cost(allocations, capital)
    rows = []
    for line in costs["lines"]:
        problem = line.get("problem")
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(line.get('symbol', '')))}</td>"
            f"<td>{html.escape(str(line.get('venue', '')))}</td>"
            f"<td>{float(line.get('weight', 0)) * 100:.1f}٪</td>"
            f"<td>{_money(capital * float(line.get('weight', 0)))}</td>"
            f"<td>{'—' if problem else _money(float(line['cost']))}</td>"
            f"<td>{'—' if problem else line['round_trip_bps']}</td>"
            f"<td>{html.escape(problem or ('تأییدشده' if line.get('verified') else 'تأییدنشده'))}</td>"
            "</tr>")
    risk_block = ""
    if risk:
        var = risk.get("var") or {}
        scenarios = "".join(
            f"<li>{html.escape(str(s['name']))}: {float(s['loss']) * 100:.1f}٪</li>"
            for s in risk.get("scenarios", []))
        risk_block = f"""
        <section class="card">
          <h2>ریسک سبد</h2>
          <div class="grid">
            <div><b>VaR ۹۵٪</b><span>{float(var.get('var_95', 0)) * 100:.2f}٪</span></div>
            <div><b>ES ۹۵٪</b><span>{float(var.get('es_95', 0)) * 100:.2f}٪</span></div>
            <div><b>VaR ۹۹٪</b><span>{float(var.get('var_99', 0)) * 100:.2f}٪</span></div>
            <div><b>ریسک دنباله</b><span>{float(risk.get('tail_loss') or 0) * 100:.1f}٪</span></div>
          </div>
          <h3>سناریوهای بحران</h3><ul>{scenarios}</ul>
          <p class="verdict">{html.escape(str(risk.get('verdict', {}).get('reason', '')))}</p>
        </section>"""
    return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8"><title>AURORA · گزارش مشتری</title>
<style>
@page {{ size: A4; margin: 16mm 14mm; }}
* {{ box-sizing: border-box; }}
body {{ font-family: Vazirmatn, Tahoma, sans-serif; color:#10151d; font-size:11.5pt; line-height:1.9; }}
header {{ display:flex; justify-content:space-between; align-items:flex-start;
  border-bottom:2px solid #4f8ef7; padding-bottom:10px; margin-bottom:16px; }}
.brand {{ font-weight:700; font-size:16pt; letter-spacing:.5px; }}
.brand span {{ color:#4f8ef7; }}
.meta {{ font-size:9pt; color:#5b6b7f; text-align:left; }}
h2 {{ font-size:12.5pt; margin:0 0 8px; }}
h3 {{ font-size:11pt; margin:12px 0 4px; }}
.card {{ border:1px solid #dfe6ef; border-radius:8px; padding:12px 14px; margin-bottom:14px; }}
table {{ width:100%; border-collapse:collapse; font-size:9.5pt; }}
th,td {{ border-bottom:1px solid #e8eef6; padding:6px 4px; text-align:right; }}
th {{ color:#5b6b7f; font-weight:600; }}
.grid {{ display:flex; gap:10px; flex-wrap:wrap; }}
.grid div {{ border:1px solid #e8eef6; border-radius:6px; padding:8px 12px; min-width:110px; }}
.grid b {{ display:block; font-size:8.5pt; color:#5b6b7f; font-weight:600; }}
.grid span {{ font-size:12pt; font-weight:700; }}
.verdict {{ background:#f2f7ff; border-radius:6px; padding:8px 10px; margin:10px 0 0; }}
ul {{ margin:4px 18px 0 0; padding:0; }}
footer {{ border-top:1px solid #dfe6ef; margin-top:18px; padding-top:8px;
  font-size:8.5pt; color:#5b6b7f; }}
</style></head><body>
<header>
  <div class="brand">AUR<span>O</span>RA<div style="font-size:9pt;color:#5b6b7f;font-weight:400">
    گزارش تخصیص و ریسک</div></div>
  <div class="meta">مشتری: {html.escape(client)}<br>تاریخ: {html.escape(date_fa)}<br>
    سرمایه: {_money(capital)} {html.escape(currency)}<br>ویرایش گزارش: {REVISION}</div>
</header>
<section class="card">
  <h2>تخصیص پیشنهادی</h2>
  <table><thead><tr><th>نماد</th><th>بورس</th><th>وزن</th><th>مبلغ</th>
    <th>هزینه رفت‌وبرگشت</th><th>bps</th><th>وضعیت هزینه</th></tr></thead>
  <tbody>{''.join(rows)}</tbody></table>
  <p style="font-size:9pt;color:#5b6b7f">جمع هزینه: {_money(costs['total_cost'])} {html.escape(currency)}
    · میانگین وزنی: {costs['weighted_bps']} bps · {html.escape(costs['note'])}</p>
</section>
{risk_block}
<footer>{html.escape(DISCLAIMER)}<br>AURORA · گزارش شماره {REVISION} · تولیدشده از هسته ممیزی‌شده</footer>
</body></html>"""


def find_chrome() -> Optional[str]:
    for name in CHROME_CANDIDATES:
        path = shutil.which(name)
        if path:
            return path
    return None


def to_pdf(document: str, out_path: str) -> Dict[str, object]:
    """Print the HTML to PDF with headless Chrome. Refuses loudly when Chrome is absent."""
    chrome = find_chrome()
    if chrome is None:
        raise RuntimeError("Chrome برای تولید PDF لازم است و در این محیط نیست")
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as fh:
        fh.write(document)
        src = fh.name
    target = Path(out_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run([chrome, "--headless", "--no-sandbox", "--disable-gpu",
                           "--no-pdf-header-footer", f"--print-to-pdf={target}", f"file://{src}"],
                          capture_output=True, text=True, timeout=120)
    Path(src).unlink(missing_ok=True)
    if proc.returncode != 0 or not target.exists():
        raise RuntimeError(f"چاپ PDF شکست خورد: {proc.stderr[-300:]}")
    data = target.read_bytes()
    if not data.startswith(b"%PDF"):
        raise RuntimeError("خروجی فایل PDF معتبر نیست")
    return {"path": str(target), "bytes": len(data), "chrome": chrome}
