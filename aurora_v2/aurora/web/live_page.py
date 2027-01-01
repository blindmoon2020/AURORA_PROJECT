"""The live board: real quotes, their source, and the second they were fetched.

This page exists to find bugs, so it shows the ugly details a marketing page hides: provider name,
fetch timestamp, and a visible `null` for a symbol that failed. A blank cell is honest; a made-up
price is not.
"""
from __future__ import annotations

WATCHLIST = ("SPY", "GLD", "TLT", "EEM", "BTC-USD", "EURUSD=X")

_HTML = """<!DOCTYPE html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AURORA · داده زنده</title>
<style>
:root{--bg:#080b10;--panel:#0e131b;--line:#1e2937;--ink:#eef3fa;--muted:#8496ab;
--up:#22c58b;--down:#ef5a5a;--accent:#4f8ef7}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font-family:Vazirmatn,Tahoma,system-ui,sans-serif;line-height:1.8}
.wrap{max-width:980px;margin:0 auto;padding:24px 18px}
header{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:18px}
h1{font-size:19px;margin:0}.brand b{color:var(--accent)}
.meta{font-size:12px;color:var(--muted)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px}
.card{background:linear-gradient(180deg,#121a24,#0e131b);border:1px solid var(--line);
border-radius:14px;padding:14px 16px}
.sym{font-weight:700;letter-spacing:.5px}
.px{font-size:22px;font-weight:700;margin:4px 0}
.chg{font-size:13px}.up{color:var(--up)}.down{color:var(--down)}
.src{font-size:11px;color:var(--muted);margin-top:6px;border-top:1px dashed var(--line);padding-top:6px}
.fail{color:var(--down);font-size:13px}
button{background:var(--accent);color:#06101f;border:0;border-radius:10px;padding:9px 16px;
font-weight:700;font-size:13px;cursor:pointer}
.note{border:1px dashed var(--line);border-radius:10px;padding:10px 12px;color:var(--muted);
font-size:12px;margin-top:16px}
svg{display:block;width:100%;height:90px;margin-top:8px}
</style></head><body><div class="wrap">
<header>
  <div><h1><span class="brand"><b>AUR</b>ORA</span> · داده زنده بازار</h1>
  <div class="meta" id="status">در حال دریافت…</div></div>
  <button id="refresh">به‌روزرسانی</button>
</header>
<div class="grid" id="grid"></div>
<div class="card" style="margin-top:14px">
  <div class="sym">نمودار SPY · ۳۰ روز</div>
  <svg id="chart" viewBox="0 0 600 90" preserveAspectRatio="none"></svg>
  <div class="src" id="chartsrc"></div>
</div>
<div class="note">قیمت‌ها از منابع رایگان عمومی خوانده می‌شوند و ممکن است با تأخیر باشند.
هر کارت منبع و زمان دریافت را نشان می‌دهد. اگر یک نماد خطا بدهد، همان‌جا نوشته می‌شود؛
عدد ساختگی جای آن نمی‌گذاریم.</div>
</div>
<script>
const WATCH = %WATCH%;
function fmt(n){ return n==null ? "—" : Number(n).toLocaleString("fa-IR",{maximumFractionDigits:4}); }
function when(ts){ try { return new Date(ts*1000).toLocaleTimeString("fa-IR"); } catch(e){ return "—"; } }
async function load(){
  document.getElementById("status").textContent = "در حال دریافت…";
  const res = await fetch("/api/live/quotes?symbols=" + WATCH.join(","), {cache:"no-store"});
  const data = await res.json();
  const grid = document.getElementById("grid");
  grid.innerHTML = "";
  for (const sym of WATCH) {
    const q = data.quotes[sym];
    const card = document.createElement("div");
    card.className = "card";
    if (!q) {
      card.innerHTML = '<div class="sym">' + sym + '</div><div class="fail">دریافت نشد</div>' +
        '<div class="src">منبع پاسخ نداد؛ عددی جایگزین نشد</div>';
    } else {
      const chg = q.change_pct;
      const cls = chg == null ? "" : (chg >= 0 ? "up" : "down");
      const arrow = chg == null ? "" : (chg >= 0 ? "▲ " : "▼ ");
      card.innerHTML = '<div class="sym">' + sym + '</div>' +
        '<div class="px">' + fmt(q.price) + ' <span style="font-size:12px;color:var(--muted)">' +
        (q.currency || "") + '</span></div>' +
        '<div class="chg ' + cls + '">' + arrow + (chg == null ? "—" : fmt(chg) + "٪") + '</div>' +
        '<div class="src">منبع: ' + q.source + ' · دریافت ' + when(q.fetched_at) + '</div>';
    }
    grid.appendChild(card);
  }
  document.getElementById("status").textContent = "آخرین به‌روزرسانی: " + new Date().toLocaleTimeString("fa-IR");
}
async function chart(){
  try {
    const res = await fetch("/api/live/series?symbol=SPY&days=30", {cache:"no-store"});
    const data = await res.json();
    if (!data.points) return;
    const vals = data.points.map(p => p.close);
    const min = Math.min(...vals), max = Math.max(...vals);
    const pts = vals.map((v,i) => [i*(600/(vals.length-1)), 88-((v-min)/(max-min||1))*76]);
    const d = pts.map((p,i)=>(i?"L":"M")+p[0].toFixed(1)+" "+p[1].toFixed(1)).join(" ");
    document.getElementById("chart").innerHTML =
      '<path d="'+d+'" fill="none" stroke="#4f8ef7" stroke-width="2"/>';
    document.getElementById("chartsrc").textContent =
      "منبع: " + data.source + " · " + data.points.length + " نقطه روزانه";
  } catch(e) {}
}
document.getElementById("refresh").addEventListener("click", () => { load(); chart(); });
load(); chart();
setInterval(load, 60000);
</script></body></html>
"""


def render() -> str:
    watch = "[" + ",".join(f'"{s}"' for s in WATCHLIST) + "]"
    return _HTML.replace("%WATCH%", watch)
