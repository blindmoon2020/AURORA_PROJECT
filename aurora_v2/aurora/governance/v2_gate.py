"""The V2 gate: one function that decides whether paper execution is proven.

V1 asked whether an edge exists in backtest. V2 asks a harder question: does the
machinery work on a live paper session? `docs/vision/AURORA_VISION_v1.3.md`
section 4 fixed three conditions before any paper session ran:

* activity — at least 90 days elapsed OR at least 200 paper fills;
* slippage — the deviation of the measured mean slippage from the model's
  assumed slippage must be at most 50% of that assumption;
* reconciliation — every fill on the journal must match the statement, 100%.

The same honesty rules as the V1 gate apply:

* A condition with no data behind it is `unmeasured`, never `pass`. Zero fills
  measure nothing about slippage or reconciliation, and an empty session
  measures nothing about activity.
* `approved` requires all three conditions to pass AND an intact hash chain.
  Evidence that fails its own integrity check cannot approve anything, no
  matter how good the numbers look.
* There is no override, no force, and no threshold argument. The bars are
  constants fixed in the vision document before any result was seen.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from ..execution.paper_ledger import LedgerSummary

# Fixed in docs/vision/AURORA_VISION_v1.3.md §4 before any paper session ran.
# Do not edit to make a session pass.
V2_RULE: Dict[str, float] = {
    "min_days": 90.0,
    "min_fills": 200,
    "max_slippage_deviation_pct": 50.0,
    "min_reconciliation_pct": 100.0,
}

_ACTIVITY_LABEL = "فعالیت (۹۰ روز یا ۲۰۰ معامله paper)"
_SLIPPAGE_LABEL = "انحراف اسلیپیج اندازه‌گیری‌شده از مدل"
_RECONCILIATION_LABEL = "تطبیق ژورنال با صورت‌حساب"


@dataclass(frozen=True)
class Condition:
    """One condition and its verdict. `detail` is None when nothing was measured."""

    key: str
    label: str
    detail: Optional[str] = None   # what the session actually measured
    bar: str = ""                  # the fixed threshold, rendered
    ok: Optional[bool] = None     # None = not measured
    status: str = "unmeasured"     # pass | fail | unmeasured

    def as_row(self) -> Dict[str, object]:
        return {"key": self.key, "label": self.label, "detail": self.detail,
                "bar": self.bar, "ok": self.ok, "status": self.status}


def _activity_condition(summary: LedgerSummary) -> Condition:
    """90 days OR 200 fills. The OR is fixed: a dense session may be short, a thin one long."""
    bar = f">= {V2_RULE['min_days']:g} days OR >= {V2_RULE['min_fills']} fills"
    if summary.days_elapsed is None and summary.fills == 0:
        return Condition("activity", _ACTIVITY_LABEL, None, bar, None, "unmeasured")
    days_ok = summary.days_elapsed is not None and summary.days_elapsed >= V2_RULE["min_days"]
    fills_ok = summary.fills >= V2_RULE["min_fills"]
    ok = days_ok or fills_ok
    detail = (f"{summary.days_elapsed:.1f} days, {summary.fills} fills"
              if summary.days_elapsed is not None
              else f"days unrecorded, {summary.fills} fills")
    return Condition("activity", _ACTIVITY_LABEL, detail, bar, ok, "pass" if ok else "fail")


def _slippage_condition(summary: LedgerSummary) -> Condition:
    """Measured mean slippage must stay within 50% of the model's assumption.

    Deviation is absolute: fills 3x cheaper than the model are also a model the
    backtest got wrong, so they count against this condition too.
    """
    bar = f"<= {V2_RULE['max_slippage_deviation_pct']:g}% of model bps"
    if (summary.mean_slippage_bps is None or summary.model_bps is None
            or summary.model_bps == 0.0):
        return Condition("slippage", _SLIPPAGE_LABEL, None, bar, None, "unmeasured")
    deviation = summary.slippage_deviation_pct
    if deviation is None:  # defend against a hand-built summary that skipped the arithmetic
        deviation = abs(summary.mean_slippage_bps - summary.model_bps) / summary.model_bps * 100.0
    ok = deviation <= V2_RULE["max_slippage_deviation_pct"]
    detail = (f"mean {summary.mean_slippage_bps:.2f} bps vs model "
              f"{summary.model_bps:.2f} bps, deviation {deviation:.1f}%")
    return Condition("slippage", _SLIPPAGE_LABEL, detail, bar, ok, "pass" if ok else "fail")


def _reconciliation_condition(summary: LedgerSummary) -> Condition:
    """Journal-to-statement match must be exactly 100%. One unmatched fill fails it."""
    bar = f"== {V2_RULE['min_reconciliation_pct']:g}%"
    if summary.fills == 0 or summary.reconciliation_pct is None:
        return Condition("reconciliation", _RECONCILIATION_LABEL, None, bar, None, "unmeasured")
    ok = summary.reconciliation_pct >= V2_RULE["min_reconciliation_pct"] - 1e-9
    detail = f"{summary.reconciliation_pct:.1f}% of fills match the statement"
    return Condition("reconciliation", _RECONCILIATION_LABEL, detail, bar, ok,
                     "pass" if ok else "fail")


@dataclass(frozen=True)
class GateReport:
    summary: LedgerSummary
    conditions: Tuple[Condition, ...] = ()

    @property
    def met(self) -> int:
        return sum(1 for c in self.conditions if c.status == "pass")

    @property
    def measured(self) -> int:
        return sum(1 for c in self.conditions if c.status in ("pass", "fail"))

    @property
    def evidence_intact(self) -> bool:
        """A broken hash chain means the numbers cannot be trusted, whoever they favour."""
        return self.summary.chain_broken is None

    @property
    def approved(self) -> bool:
        return self.evidence_intact and all(c.status == "pass" for c in self.conditions)

    def unmeasured(self) -> List[str]:
        return [c.key for c in self.conditions if c.status == "unmeasured"]

    def failures(self) -> List[str]:
        return [c.key for c in self.conditions if c.status == "fail"]

    def as_dict(self) -> Dict[str, object]:
        return {"summary": self.summary.as_dict(), "met": self.met,
                "measured": self.measured, "approved": self.approved,
                "evidence_intact": self.evidence_intact,
                "unmeasured": self.unmeasured(), "failures": self.failures(),
                "conditions": [c.as_row() for c in self.conditions]}


def evaluate(summary: LedgerSummary) -> GateReport:
    """Apply the three fixed conditions to one paper session's replayed summary."""
    return GateReport(summary, (
        _activity_condition(summary),
        _slippage_condition(summary),
        _reconciliation_condition(summary),
    ))


def _num(value: Optional[float], suffix: str = "") -> str:
    if value is None:
        return "اندازه‌گیری نشده"
    return f"{value:.1f}{suffix}"


def _mark(condition: Condition) -> str:
    if condition.status == "pass":
        return "✅"
    if condition.status == "fail":
        return "❌"
    return "➖"


def render_markdown(report: GateReport, generated_at: str = "") -> str:
    """The generated Persian report. Hand edits are worthless: the next run overwrites them."""
    s = report.summary
    if s.chain_broken is None:
        chain_line = "- زنجیره هش: سالم — هیچ رکوردی دستکاری نشده است"
    else:
        chain_line = (f"- زنجیره هش: شکسته در رکورد {s.chain_broken} — شواهد دستکاری "
                      "شده‌اند و این نشست نمی‌تواند تأیید شود")
    lines = [
        "# دروازه V2 — اجرای اثبات‌شده (تولیدشده، دستی ویرایش نکنید)",
        "",
        "این فایل با `python3 scripts/v2_gate.py [مسیر دفتر]` از دفتر paper ساخته می‌شود؛ "
        "هر تغییر دستی در آن بی‌اعتبار است و در اجرای بعدی از بین می‌رود.",
        "شرط‌ها در `docs/vision/AURORA_VISION_v1.3.md` §۴ پیش از دیدن هر نتیجه قفل شده‌اند: "
        "۹۰ روز یا ۲۰۰ معامله paper · انحراف اسلیپیج ≤ ۵۰٪ مدل · تطبیق ژورنال با صورت‌حساب ۱۰۰٪.",
        "",
        f"- دفتر paper: `{s.path or 'نامشخص'}`",
        f"- شروع نشست: {s.session_start_ts if s.session_start_ts else 'بدون رکورد'}",
        f"- روزهای سپری‌شده: {_num(s.days_elapsed)}",
        f"- تصمیم‌ها: {s.decisions} · پُرشده‌ها: {s.fills} · نسبت پُر شدن: {s.filled_ratio:.3f}",
        f"- اسلیپیج میانگین: {_num(s.mean_slippage_bps, ' bps')} · "
        f"مدل: {_num(s.model_bps, ' bps')} · انحراف از مدل: {_num(s.slippage_deviation_pct, '٪')}",
        f"- تطبیق ژورنال با صورت‌حساب: {_num(s.reconciliation_pct, '٪')}",
        chain_line,
        "",
        "> شرطی که داده‌ای پشتش نیست «اندازه‌گیری نشده» است، نه «گذشته». نشستی با شرط "
        "اندازه‌گیری‌نشده یا زنجیره شکسته هرگز تأیید نمی‌شود. هیچ آرگومان override یا "
        "force برای عبور از این دروازه وجود ندارد.",
        "",
        f"**حکم: {'تأیید' if report.approved else 'رد'}** — {report.met} از ۳ شرط برقرار · "
        f"{report.measured} از ۳ اندازه‌گیری‌شده"
        + (f" · ناسازگار: {', '.join(report.failures())}" if report.failures() else ""),
        "",
        "| شرط | اندازه‌گیری | آستانه | وضعیت |",
        "| --- | --- | --- | --- |",
    ]
    for c in report.conditions:
        lines.append(f"| {c.label} | {c.detail if c.detail else 'اندازه‌گیری نشده'} | "
                     f"{c.bar} | {_mark(c)} |")
    lines.append("")
    if generated_at:
        lines += [f"*تولید: {generated_at}*", ""]
    return "\n".join(lines)