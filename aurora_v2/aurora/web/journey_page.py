"""The customer journey as one page: account, test, category, capital, portfolio, journal.

The order is fixed by the product: the psychology test comes before any proposal, and the category
it produces caps what the proposal is allowed to hold. Capital is typed by hand in any of the
fifteen supported currencies (the eleven site languages' currencies plus the stablecoins and
bitcoin), because a client who has to convert their own money into dollars first is a client the
product has already failed.

Every label carries `data-i18n`, so the switcher changes words, not just direction.
"""
from __future__ import annotations

from aurora.web import i18n_pack

_HTML = """<!DOCTYPE html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AURORA · مسیر مشتری</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<style>
:root{--bg:#070a10;--panel:#0f1520;--line:#1f2a3a;--ink:#eef4fb;--muted:#8598ae;
--accent:#4f8ef7;--ok:#22c58b;--bad:#ef5a5a;--gold:#e9b949}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(1200px 600px at 80% -10%,#132033 0%,var(--bg) 60%);
color:var(--ink);font-family:Vazirmatn,Tahoma,system-ui,sans-serif;line-height:1.85}
.wrap{max-width:1020px;margin:0 auto;padding:22px 16px 60px}
header{display:flex;flex-wrap:wrap;gap:12px;justify-content:space-between;align-items:center;
margin-bottom:18px}
.brand{font-size:20px;font-weight:800;letter-spacing:.5px}.brand b{color:var(--accent)}
.tag{font-size:12px;color:var(--muted)}
#langBar{display:flex;flex-wrap:wrap;gap:6px}
.langbtn{background:#131c29;color:var(--muted);border:1px solid var(--line);border-radius:999px;
padding:4px 10px;font-size:11.5px;cursor:pointer}
.langbtn.active{background:var(--accent);color:#04101f;border-color:var(--accent);font-weight:700}
.steps{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:18px;font-size:11.5px;color:var(--muted)}
.steps span{padding:5px 10px;border:1px solid var(--line);border-radius:999px}
.steps span.on{color:var(--ink);border-color:var(--accent);background:#0e1b2c}
.card{background:linear-gradient(180deg,#111a26,#0d1420);border:1px solid var(--line);
border-radius:16px;padding:16px 18px;margin-bottom:14px}
.card h2{margin:0 0 10px;font-size:15px}
label{display:block;font-size:12px;color:var(--muted);margin:10px 0 4px}
input,select,textarea{width:100%;background:#0a111a;border:1px solid var(--line);color:var(--ink);
border-radius:10px;padding:10px 12px;font-size:13.5px;font-family:inherit}
.row{display:flex;gap:10px;flex-wrap:wrap}.row>*{flex:1;min-width:150px}
button{background:var(--accent);color:#04101f;border:0;border-radius:10px;padding:10px 16px;
font-weight:700;font-size:13px;cursor:pointer;font-family:inherit}
button.ghost{background:#141d2b;color:var(--ink);border:1px solid var(--line)}
button.danger{background:#2a1418;color:#ef8a8a;border:1px solid #48222a}
button:disabled{opacity:.5;cursor:not-allowed}
.q{border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin-bottom:10px}
.q .qt{font-size:13.5px;margin-bottom:8px}
.opts{display:flex;flex-wrap:wrap;gap:8px}
.opt{border:1px solid var(--line);border-radius:999px;padding:6px 12px;font-size:12px;cursor:pointer;
background:#0b131d;color:var(--muted)}
.opt.sel{background:#12283f;color:var(--ink);border-color:var(--accent)}
table{width:100%;border-collapse:collapse;font-size:12.5px}
th,td{border-bottom:1px solid #1a2434;padding:7px 5px;text-align:start}
th{color:var(--muted);font-weight:600;font-size:11.5px}
.badge{display:inline-block;background:#12283f;color:#a9c8f5;border-radius:999px;padding:2px 10px;
font-size:11.5px}
.kpis{display:flex;gap:10px;flex-wrap:wrap;margin:8px 0 12px}
.kpi{border:1px solid var(--line);border-radius:12px;padding:8px 14px;min-width:120px}
.kpi b{display:block;font-size:11px;color:var(--muted);font-weight:600}
.kpi span{font-size:17px;font-weight:800}
.msg{font-size:12.5px;padding:8px 12px;border-radius:10px;margin-top:10px}
.msg.err{background:#2a1418;color:#f0a0a0;border:1px solid #48222a}
.msg.ok{background:#0f2a22;color:#8fe0c0;border:1px solid #1e4a3c}
.muted{color:var(--muted);font-size:11.5px}
.hide{display:none}
.plan{border:1px solid var(--line);border-radius:14px;padding:12px 14px;margin-bottom:12px}
.plan h3{margin:0 0 4px;font-size:14px}
.bar{height:6px;background:#0a111a;border-radius:999px;overflow:hidden;margin:6px 0 10px}
.bar i{display:block;height:100%;background:linear-gradient(90deg,#4f8ef7,#22c58b)}
</style></head><body><div class="wrap">
<header>
  <div><div class="brand"><b>AUR</b>ORA</div>
  <div class="tag" data-i18n="tagline">مدیریت ثروت شفاف</div></div>
  <div id="langBar"></div>
</header>
<div class="steps">
  <span class="on" data-i18n="step1">۱ · حساب</span>
  <span data-i18n="step2">۲ · آزمون روانشناسی</span>
  <span data-i18n="step3">۳ · دسته شما</span>
  <span data-i18n="step4">۴ · سرمایه</span>
  <span data-i18n="step5">۵ · سبد پیشنهادی</span>
  <span data-i18n="step6">۶ · ژورنال معاملات</span>
</div>

<div class="card" id="authCard">
  <h2 data-i18n="step1">۱ · حساب</h2>
  <div class="row">
    <div><label data-i18n="username">نام کاربری</label>
      <input id="uid" autocomplete="username"></div>
    <div><label data-i18n="password">گذرواژه</label>
      <input id="pwd" type="password" autocomplete="current-password"></div>
  </div>
  <div class="row" style="margin-top:12px">
    <button id="btnRegister" data-i18n="register">ساخت حساب</button>
    <button id="btnLogin" class="ghost" data-i18n="login">ورود</button>
    <button id="btnLogout" class="ghost hide" data-i18n="logout">خروج</button>
  </div>
  <div class="msg hide" id="authMsg"></div>
</div>

<div class="card" id="testCard">
  <h2 data-i18n="step2">۲ · آزمون روانشناسی</h2>
  <p class="muted" data-i18n="test_intro"></p>
  <div id="questions"></div>
  <div class="row" style="margin-top:10px">
    <button id="btnAssess" data-i18n="submit_test">ثبت پاسخ‌ها</button>
    <span class="muted" id="progress"></span>
  </div>
  <div class="msg hide" id="testMsg"></div>
</div>

<div class="card hide" id="resultCard">
  <h2 data-i18n="step3">۳ · دسته شما</h2>
  <div class="kpis">
    <div class="kpi"><b data-i18n="your_category">دسته شما</b><span id="segLabel">—</span></div>
    <div class="kpi"><b data-i18n="overall_score">امتیاز کل</b><span id="score">—</span></div>
    <div class="kpi"><b data-i18n="risk_cap">سقف دارایی پرریسک</b><span id="cap">—</span></div>
  </div>
  <div id="dims"></div>
</div>

<div class="card hide" id="capitalCard">
  <h2 data-i18n="capital_title">سرمایه خود را وارد کنید</h2>
  <p class="muted" data-i18n="capital_hint"></p>
  <div class="row">
    <div><label data-i18n="amount">مبلغ</label>
      <input id="capital" inputmode="decimal" placeholder="100000000" autocomplete="off"></div>
    <div><label data-i18n="currency">ارز</label><select id="currency"></select></div>
  </div>
  <div class="row" style="margin-top:12px">
    <button id="btnProposal" data-i18n="calculate">محاسبه سبد</button>
    <span class="muted" id="fxNote"></span>
  </div>
  <div class="msg hide" id="capMsg"></div>
</div>

<div class="card hide" id="proposalCard">
  <h2 data-i18n="proposal_title">سبد پیشنهادی</h2>
  <div id="plans"></div>
  <p class="muted" data-i18n="disclaimer"></p>
</div>

<div class="card hide" id="journalCard">
  <h2 data-i18n="journal_title">ژورنال معاملات</h2>
  <div class="row">
    <div><label data-i18n="symbol">نماد</label><input id="jSymbol" placeholder="GLD"></div>
    <div><label data-i18n="side">جهت</label><select id="jSide">
      <option value="buy">buy</option><option value="sell">sell</option></select></div>
    <div><label data-i18n="units">تعداد</label><input id="jUnits" inputmode="decimal"></div>
    <div><label data-i18n="entry">قیمت ورود</label><input id="jEntry" inputmode="decimal"></div>
  </div>
  <div class="row">
    <div><label data-i18n="exit">قیمت خروج</label><input id="jExit" inputmode="decimal"></div>
    <div><label data-i18n="fees">کارمزد</label><input id="jFees" inputmode="decimal" value="0"></div>
    <div><label data-i18n="venue">بورس</label><input id="jVenue" placeholder="XNYS"></div>
    <div><label data-i18n="reason">دلیل</label><input id="jReason"></div>
  </div>
  <div class="row" style="margin-top:12px">
    <button id="btnAddTrade" data-i18n="save">ذخیره</button>
    <button id="btnExport" class="ghost" data-i18n="export_excel">خروجی اکسل</button>
  </div>
  <div class="msg hide" id="jMsg"></div>
  <div class="kpis" id="jSummary"></div>
  <div id="jTable"></div>
</div>
<p class="muted" data-i18n="demo_note"></p>
</div>
<script src="/i18n-11.js"></script>
<script>
const S = { token: null, answers: {}, segment: null, assessment: null, lang: "fa" };
const $ = id => document.getElementById(id);
function lang() { return (window.AURORA_I18N && AURORA_I18N.current()) || "fa"; }
function t(k) { return window.AURORA_I18N ? AURORA_I18N.t(k, lang()) : k; }
function fmt(n, d) { return window.AURORA_I18N ? AURORA_I18N.fmtNumber(n, lang(), d) : String(n); }
function msg(el, text, ok) { el.textContent = text; el.className = "msg " + (ok ? "ok" : "err"); }
async function api(path, opts) {
  opts = opts || {};
  const headers = { "Content-Type": "application/json" };
  if (S.token) headers["Authorization"] = "Bearer " + S.token;
  const res = await fetch(path, { method: opts.method || "GET", headers,
    body: opts.body ? JSON.stringify(opts.body) : undefined });
  let data = null;
  try { data = await res.json(); } catch (e) {}
  return { status: res.status, data: data };
}
function show(id, on) { $(id).classList.toggle("hide", !on); }

// ---------------------------------------------------------------- auth
$("btnRegister").addEventListener("click", async () => {
  const r = await api("/api/register", { method: "POST",
    body: { user_id: $("uid").value.trim(), password: $("pwd").value } });
  if (r.status === 201) { msg($("authMsg"), t("register") + " ✓", true); await doLogin(); }
  else msg($("authMsg"), (r.data && r.data.error) || t("error"), false);
});
$("btnLogin").addEventListener("click", doLogin);
async function doLogin() {
  const r = await api("/api/login", { method: "POST",
    body: { user_id: $("uid").value.trim(), password: $("pwd").value } });
  if (r.status !== 200) { msg($("authMsg"), (r.data && r.data.error) || t("error"), false); return; }
  S.token = r.data.token;
  try { localStorage.setItem("aurora_token", S.token); } catch (e) {}
  msg($("authMsg"), t("login") + " ✓", true);
  show("btnLogout", true); show("capitalCard", true); show("journalCard", true);
  loadJournal();
}
$("btnLogout").addEventListener("click", () => {
  S.token = null; try { localStorage.removeItem("aurora_token"); } catch (e) {}
  show("btnLogout", false); show("capitalCard", false); show("journalCard", false);
  show("proposalCard", false); show("resultCard", false);
  msg($("authMsg"), t("logout") + " ✓", true);
});

// ---------------------------------------------------------------- test
let FORM = null;
async function loadForm() {
  const r = await api("/api/assessment");
  FORM = r.data;
  const box = $("questions");
  box.innerHTML = "";
  FORM.items.forEach((item, idx) => {
    const card = document.createElement("div");
    card.className = "q";
    const q = document.createElement("div");
    q.className = "qt";
    q.textContent = (idx + 1) + ". " + item.text;
    card.appendChild(q);
    const opts = document.createElement("div");
    opts.className = "opts";
    item.options.forEach(opt => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "opt"; b.textContent = opt.label;
      b.addEventListener("click", () => {
        S.answers[item.id] = opt.index;
        opts.querySelectorAll(".opt").forEach(o => o.classList.remove("sel"));
        b.classList.add("sel");
        updateProgress();
      });
      opts.appendChild(b);
    });
    card.appendChild(opts);
    box.appendChild(card);
  });
  updateProgress();
}
function updateProgress() {
  const done = Object.keys(S.answers).length;
  const total = FORM ? FORM.items.length : 0;
  $("progress").textContent = t("question") + " " + fmt(done) + " " + t("of_total") + " " + fmt(total);
}
$("btnAssess").addEventListener("click", async () => {
  const missing = FORM.items.filter(i => S.answers[i.id] === undefined).length;
  if (missing) { msg($("testMsg"), t("question") + " " + fmt(missing) + " ✗", false); return; }
  const r = await api("/api/assess", { method: "POST",
    body: { answers: S.answers, consent: true } });
  if (r.status !== 200) { msg($("testMsg"), (r.data && r.data.error) || t("error"), false); return; }
  S.assessment = r.data;
  S.segment = r.data.segment;
  const seg = (FORM.segments || []).find(s => s.key === r.data.segment);
  $("segLabel").textContent = r.data.segment_label || r.data.segment;
  $("score").textContent = fmt(r.data.overall, 1);
  $("cap").textContent = seg ? fmt(seg.risk_cap * 100, 0) + "٪" : "—";
  const dims = $("dims"); dims.innerHTML = "";
  Object.entries(r.data.scores || {}).forEach(([k, v]) => {
    const row = document.createElement("div");
    row.className = "bar";
    const i = document.createElement("i");
    i.style.width = Math.max(2, Math.min(100, Number(v))) + "%";
    row.appendChild(i); dims.appendChild(row);
  });
  if (r.data.flags && r.data.flags.length) msg($("testMsg"), r.data.flags.join(" · "), false);
  show("resultCard", true); show("capitalCard", true); show("journalCard", true);
});

// ---------------------------------------------------------------- capital
async function loadCurrencies() {
  const r = await api("/api/fx");
  const sel = $("currency");
  sel.innerHTML = "";
  const rows = (r.data && r.data.currencies) || [];
  rows.forEach(c => {
    const o = document.createElement("option");
    o.value = c.code;
    o.textContent = c.code + " · " + c.label;
    if (c.code === "IRR") o.selected = true;
    sel.appendChild(o);
  });
  if (r.data) $("fxNote").textContent = t("rate_source") + ": " + r.data.source;
}
$("btnProposal").addEventListener("click", async () => {
  const raw = $("capital").value.replace(/[,\\s٬]/g, "");
  const amount = Number(raw);
  if (!raw || !isFinite(amount) || amount <= 0) {
    msg($("capMsg"), t("manual_entry") + " ✗", false); return;
  }
  const r = await api("/api/proposal", { method: "POST",
    body: { answers: S.answers, consent: true, capital: amount, currency: $("currency").value } });
  if (r.status !== 200) { msg($("capMsg"), (r.data && r.data.error) || t("error"), false); return; }
  renderPlans(r.data);
  show("proposalCard", true);
  $("proposalCard").scrollIntoView({ behavior: "smooth" });
});
function renderPlans(data) {
  const box = $("plans"); box.innerHTML = "";
  (data.plans || []).forEach(plan => {
    const card = document.createElement("div");
    card.className = "plan";
    const head = document.createElement("h3");
    head.textContent = plan.label + " · " + (plan.horizon || "");
    card.appendChild(head);
    const sum = document.createElement("div");
    sum.className = "muted";
    sum.textContent = plan.summary || "";
    card.appendChild(sum);
    const w = document.createElement("div");
    w.className = "muted";
    w.textContent = t("weights") + ": " + Object.entries(plan.weights || {})
      .map(([k, v]) => k + " " + fmt(v * 100, 1) + "٪").join(" · ");
    card.appendChild(w);
    const table = document.createElement("table");
    table.innerHTML = "<thead><tr><th>" + t("symbol") + "</th><th>" + t("venue") + "</th><th>" +
      t("weight") + "</th><th>" + t("value") + "</th></tr></thead>";
    const body = document.createElement("tbody");
    (plan.holdings || []).forEach(h => {
      const tr = document.createElement("tr");
      tr.innerHTML = "<td>" + h.symbol + "</td><td>" + (h.venue || "—") + "</td><td>" +
        fmt(h.weight * 100, 1) + "٪</td><td>" + fmt(h.notional, 0) + " " + data.currency + "</td>";
      body.appendChild(tr);
    });
    table.appendChild(body);
    card.appendChild(table);
    if (plan.notes && plan.notes.length) {
      const n = document.createElement("div");
      n.className = "muted"; n.textContent = plan.notes.join(" · ");
      card.appendChild(n);
    }
    box.appendChild(card);
  });
}

// ---------------------------------------------------------------- journal
async function loadJournal() {
  if (!S.token) return;
  const r = await api("/api/journal");
  if (r.status !== 200) return;
  const sum = $("jSummary"); sum.innerHTML = "";
  [["trades", r.data.summary.trades], ["win_rate",
    r.data.summary.win_rate === null ? "—" : fmt(r.data.summary.win_rate * 100, 0) + "٪"],
   ["net_pnl", fmt(r.data.summary.net_pnl, 2)],
   ["profit_factor", r.data.summary.profit_factor === null ? "—" : fmt(r.data.summary.profit_factor, 2)]
  ].forEach(([k, v]) => {
    const d = document.createElement("div");
    d.className = "kpi";
    d.innerHTML = "<b>" + t(k) + "</b><span>" + v + "</span>";
    sum.appendChild(d);
  });
  const box = $("jTable");
  if (!r.data.trades.length) { box.innerHTML = '<p class="muted">' + t("empty_journal") + "</p>"; return; }
  const table = document.createElement("table");
  table.innerHTML = "<thead><tr><th>" + t("symbol") + "</th><th>" + t("side") + "</th><th>" +
    t("units") + "</th><th>" + t("entry") + "</th><th>" + t("exit") + "</th><th>P&L</th><th></th></tr></thead>";
  const body = document.createElement("tbody");
  r.data.trades.forEach(row => {
    const tr = document.createElement("tr");
    tr.innerHTML = "<td>" + row.symbol + "</td><td>" + row.side + "</td><td>" + fmt(row.units, 2) +
      "</td><td>" + fmt(row.entry_price, 2) + "</td><td>" +
      (row.exit_price === null ? "—" : fmt(row.exit_price, 2)) + "</td><td>" +
      (row.pnl === null ? "—" : fmt(row.pnl, 2)) + "</td>";
    const td = document.createElement("td");
    const del = document.createElement("button");
    del.className = "danger"; del.textContent = t("delete");
    del.addEventListener("click", async () => {
      await api("/api/journal/" + row.id, { method: "DELETE" });
      loadJournal();
    });
    td.appendChild(del); tr.appendChild(td); body.appendChild(tr);
  });
  table.appendChild(body); box.innerHTML = ""; box.appendChild(table);
}
$("btnAddTrade").addEventListener("click", async () => {
  const body = { symbol: $("jSymbol").value, side: $("jSide").value,
    units: $("jUnits").value, entry_price: $("jEntry").value,
    exit_price: $("jExit").value || null, fees: $("jFees").value || 0,
    venue: $("jVenue").value, reason: $("jReason").value };
  const r = await api("/api/journal", { method: "POST", body: body });
  if (r.status === 201) { msg($("jMsg"), t("save") + " ✓", true); loadJournal(); }
  else msg($("jMsg"), (r.data && r.data.error) || t("error"), false);
});
$("btnExport").addEventListener("click", async () => {
  if (!S.token) return;
  const res = await fetch("/api/journal/export.xlsx",
    { headers: { "Authorization": "Bearer " + S.token } });
  if (!res.ok) { msg($("jMsg"), t("error"), false); return; }
  const blob = await res.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "aurora-journal.xlsx";
  a.click(); URL.revokeObjectURL(a.href);
});

// ---------------------------------------------------------------- boot
window.addEventListener("aurora:lang", () => { if (FORM) updateProgress(); });
try { S.token = localStorage.getItem("aurora_token"); } catch (e) {}
if (S.token) { show("btnLogout", true); show("capitalCard", true); show("journalCard", true); loadJournal(); }
loadForm(); loadCurrencies();
</script></body></html>
"""


def render() -> str:
    return _HTML
