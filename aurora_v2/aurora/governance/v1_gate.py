"""The V1 gate: one function that decides whether any study may receive real capital.

Until now the "0 of 7" in the README was typed by hand and the gate lived only in a vision
document. That is the exact failure mode this repository criticises elsewhere: a claim with no
code behind it. This module is the code. It takes the numbers a study recorded, applies the
seven conditions fixed in `docs/vision/AURORA_VISION_v1.3.md`, and returns a verdict per
condition.

Three rules keep it honest:

* A condition whose number was never recorded is `None`, not `False` and never `True`. The
  difference between "not measured" and "measured and failed" is the difference between a
  research programme and a sales pitch.
* `approved` requires every applicable condition to be `True`. There is no override argument, no
  `force`, and no threshold parameter that a caller can loosen.
* PBO is a property of a *selection procedure*, not of a strategy. A study that searched a grid
  must measure it and clear 0.10. A study that declared one configuration before the run — and
  whose pre-registration hash verifies — made no selection, so the condition is reported as
  `not_applicable` instead of "not measured". The distinction is enforced: without a verified
  digest the condition stays unmeasured and the study cannot pass.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from ..stats import min_backtest_length_years

# Fixed in the vision document before any result was seen. Do not edit to make a study pass.
V1_RULE: Dict[str, float] = {
    "min_oos_profit_factor": 1.3,
    "min_oos_trades": 300,
    "min_symbols": 20,
    "min_years": 10,
    "min_deflated_sharpe": 0.95,
    "max_pbo": 0.10,
    "min_btl_target_sharpe": 1.0,
}


@dataclass(frozen=True)
class StudyEvidence:
    """What one study actually measured, as recorded in its report.

    `source` names the document the numbers came from, so a reader can check the gate against
    the study instead of trusting this file. Fields left as None were not recorded by the
    study; the gate reports them as unmeasured.
    """

    key: str
    hypothesis: str
    source: str
    symbols: Optional[int] = None
    years: Optional[float] = None
    oos_trades: Optional[int] = None
    oos_profit_factor: Optional[float] = None
    deflated_sharpe: Optional[float] = None
    pbo: Optional[float] = None
    trials: int = 1
    note: str = ""
    prereg_digest: str = ""       # hash of the record locked in docs/prereg.json
    prereg_verified: bool = False  # set only after the stored record still matches its hash

    def min_btl_years(self) -> float:
        return min_backtest_length_years(self.trials, V1_RULE["min_btl_target_sharpe"])


@dataclass(frozen=True)
class Condition:
    key: str
    label: str
    value: Optional[float]
    bar: float
    direction: str            # "min" means value must be >= bar, "max" means <= bar
    ok: Optional[bool]        # None = not measured
    status: str = "unmeasured"  # pass | fail | unmeasured | not_applicable

    def as_row(self) -> Dict[str, object]:
        return {"key": self.key, "label": self.label, "value": self.value,
                "bar": self.bar, "direction": self.direction, "ok": self.ok,
                "status": self.status}


def _check(key: str, label: str, value: Optional[float], bar: float,
           direction: str) -> Condition:
    if value is None:
        return Condition(key, label, value, bar, direction, None, "unmeasured")
    ok = value >= bar if direction == "min" else value <= bar
    return Condition(key, label, value, bar, direction, ok, "pass" if ok else "fail")


def _not_applicable(key: str, label: str, bar: float, direction: str) -> Condition:
    """A condition the study structurally could not face, stated as such instead of as a pass."""
    return Condition(key, label, None, bar, direction, None, "not_applicable")


@dataclass(frozen=True)
class GateReport:
    study: StudyEvidence
    conditions: Tuple[Condition, ...] = field(default_factory=tuple)

    @property
    def met(self) -> int:
        return sum(1 for c in self.conditions if c.status == "pass")

    @property
    def measured(self) -> int:
        return sum(1 for c in self.conditions if c.status in ("pass", "fail"))

    @property
    def approved(self) -> bool:
        return all(c.status in ("pass", "not_applicable") for c in self.conditions)

    def unmeasured(self) -> List[str]:
        return [c.key for c in self.conditions if c.status == "unmeasured"]

    def not_applicable(self) -> List[str]:
        return [c.key for c in self.conditions if c.status == "not_applicable"]

    def failures(self) -> List[str]:
        return [c.key for c in self.conditions if c.status == "fail"]

    def as_dict(self) -> Dict[str, object]:
        return {"study": asdict(self.study), "met": self.met, "measured": self.measured,
                "approved": self.approved, "unmeasured": self.unmeasured(),
                "not_applicable": self.not_applicable(),
                "failures": self.failures(),
                "conditions": [c.as_row() for c in self.conditions]}


def _pbo_condition(study: StudyEvidence) -> Condition:
    """PBO applies only where a selection was actually made.

    A measured PBO is checked against the bar. A study that ran a single declared configuration
    made no selection, so the risk this condition quantifies does not exist; it is reported as
    not applicable — but only when its pre-registration hash verifies, so "I only ran one" is
    not a claim a caller can make without a locked record behind it.
    """
    if study.pbo is not None:
        return _check("pbo", "PBO", study.pbo, V1_RULE["max_pbo"], "max")
    if study.trials == 1 and study.prereg_verified and study.prereg_digest:
        return _not_applicable("pbo", "PBO", V1_RULE["max_pbo"], "max")
    return _check("pbo", "PBO", None, V1_RULE["max_pbo"], "max")


def evaluate(study: StudyEvidence) -> GateReport:
    """Apply the seven fixed conditions to one study's recorded evidence."""
    conditions = (
        _check("oos_profit_factor", "نسبت سود خارج‌نمونه", study.oos_profit_factor,
               V1_RULE["min_oos_profit_factor"], "min"),
        _check("oos_trades", "معامله خارج‌نمونه", study.oos_trades,
               V1_RULE["min_oos_trades"], "min"),
        _check("symbols", "نماد در آزمون", study.symbols,
               V1_RULE["min_symbols"], "min"),
        _check("years", "سال داده", study.years, V1_RULE["min_years"], "min"),
        _check("deflated_sharpe", "شارپ تعدیل‌شده", study.deflated_sharpe,
               V1_RULE["min_deflated_sharpe"], "min"),
        _pbo_condition(study),
        _check("min_btl", "حداقل طول آزمون (MinBTL)", study.years,
               study.min_btl_years(), "min"),
    )
    return GateReport(study, conditions)


def evaluate_all(studies: Sequence[StudyEvidence]) -> List[GateReport]:
    return [evaluate(s) for s in studies]


def _num(value: float) -> str:
    return f"{int(value)}" if value == int(value) else f"{value:.3g}"


def _cell(condition: Condition) -> str:
    if condition.status == "not_applicable":
        return "قابل اعمال نیست — جست‌وجویی انجام نشد"
    if condition.value is None:
        return "اندازه‌گیری نشده"
    value, bar = _num(condition.value), _num(condition.bar)
    if condition.direction == "min":
        return f"{value} ≥ {bar}" if condition.ok else f"{value} < {bar}"
    return f"{value} ≤ {bar}" if condition.ok else f"{value} > {bar}"


def _mark(condition: Condition) -> str:
    if condition.status == "not_applicable":
        return "◻"
    if condition.status == "pass":
        return "✅"
    return "❌" if condition.status == "fail" else "➖"


def render_markdown(reports: Sequence[GateReport], generated_at: str = "") -> str:
    approved = [r for r in reports if r.approved]
    lines = [
        "# دروازه V1 — لبه اثبات‌شده (تولیدشده، دستی ویرایش نکنید)",
        "",
        "این فایل با `python3 scripts/v1_gate.py` از `docs/v1_studies.json` ساخته می‌شود.",
        "شرط‌ها در `docs/vision/AURORA_VISION_v1.3.md` پیش از دیدن نتیجه قفل شده‌اند.",
        "",
        f"- **مطالعه‌های بررسی‌شده:** {len(reports)}",
        f"- **تأییدشده برای سرمایه واقعی:** {len(approved)}",
        "",
        "> شرطی که مطالعه عددش را ثبت نکرده «اندازه‌گیری نشده» است، نه «گذشته». "
        "هیچ مطالعه‌ای با شرط اندازه‌گیری‌نشده تأیید نمی‌شود.",
        "> PBO فقط برای مطالعه‌ای که شبکه‌ای جست‌وجو کرده معنا دارد. مطالعه‌ای که پیش از اجرا یک",
        "> پیکربندی را قفل کرده باشد (هش پیش‌ثبت تأییدشده) «قابل اعمال نیست» می‌گیرد، نه «گذشته»؛",
        "> بدون هش تأییدشده، همان شرط اندازه‌گیری‌نشده می‌ماند و مطالعه تأیید نمی‌شود.",
        "",
    ]
    for report in reports:
        s = report.study
        lines += [
            f"## {s.key} — {s.hypothesis}",
            "",
            f"- منبع اعداد: `{s.source}`",
            f"- آزمایش‌های ثبت‌شده: {s.trials} · MinBTL لازم: {s.min_btl_years():.1f} سال",
        ]
        if s.note:
            lines.append(f"- یادداشت: {s.note}")
        lines += [
            "",
            f"**{report.met} از ۷ شرط** · اندازه‌گیری‌شده {report.measured} از ۷ · "
            f"حکم: {'تأیید' if report.approved else 'رد'}"
            + (f" · قابل اعمال نیست: {'، '.join(report.not_applicable())}"
               if report.not_applicable() else ""),
            "",
            "| شرط | مقدار | آستانه | وضعیت |",
            "| --- | --- | --- | --- |",
        ]
        for c in report.conditions:
            lines.append(f"| {c.label} | {_cell(c)} | "
                         f"{'≥' if c.direction == 'min' else '≤'} {_num(c.bar)} | {_mark(c)} |")
        lines.append("")
    if generated_at:
        lines += [f"*تولید: {generated_at}*", ""]
    return "\n".join(lines)
