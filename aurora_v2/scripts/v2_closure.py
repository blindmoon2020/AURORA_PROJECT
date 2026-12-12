"""Generate docs/V2_CLOSURE.md: engineering closed, gate honestly not passed.

V2's engineering is done: the hash-chained ledger, the gate with no override,
the statement bridge, the fill-capture once-only rule, reconciliation and the
generated gate report all exist and are tested. What is missing is not code but
evidence — a real broker statement — so this script generates the closure
document from the *actual* ledger replay, never from an assumption. `build_report`
is pure: same root in, same bytes out, no timestamps, no absolute paths.

    python3 scripts/v2_closure.py
"""
from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurora.execution.paper_ledger import PaperLedger
from aurora.governance import v2_gate

DEFAULT_LEDGER = "journal/paper_ledger.jsonl"
STATEMENT_HEADER = "order_id,symbol,side,fill_price,quantity,ts"
INGEST_COMMAND = "python3 scripts/v2_ingest_statement.py statement.csv"

# The Persian rendering of a condition's status; "unmeasured" is never a pass.
_STATUS_WORD = {"pass": "برقرار", "fail": "نقض‌شده", "unmeasured": "اندازه‌گیری نشده"}


def _relative_summary(summary, root: Path):
    """Show the ledger path relative to the repository, like scripts/v2_gate.py."""
    try:
        display = (str(Path(summary.path).relative_to(root))
                   if summary.path else summary.path)
    except ValueError:
        display = summary.path
    if display != summary.path:
        summary = replace(summary, path=display)
    return summary


def build_report(root) -> str:
    """Render the closure document from the real ledger at `root`. Pure and deterministic."""
    root = Path(root)
    summary = _relative_summary(PaperLedger(root / DEFAULT_LEDGER).replay(), root)
    report = v2_gate.evaluate(summary)

    lines = [
        "# V2 · بسته‌شدن مهندسی (تولیدشده، دستی ویرایش نکنید)",
        "",
        "این فایل با `python3 scripts/v2_closure.py` از دفتر واقعی paper ساخته می‌شود؛ "
        "هر تغییر دستی در آن بی‌اعتبار است و در اجرای بعدی از بین می‌رود.",
        "",
        "**حکم:** همه اقلام مهندسی V2 بسته شده‌اند؛ دروازه تأیید نشده است چون هیچ صورت‌حساب "
        "واقعی کارگزار وارد نشده و سه شرط اندازه‌گیری‌نشده‌اند. این سند یک گذر نیست و "
        "نباید باشد: بسته‌شدنِ ابزار، خودِ شاهد نیست. حکم فعلی دروازه با دفتر موجود: "
        f"{'تأیید' if report.approved else 'رد'} — {report.met} از ۳ شرط برقرار · "
        f"{report.measured} از ۳ اندازه‌گیری‌شده.",
        "",
        "دفتر paper که این گزارش از آن ساخته شده: "
        f"`{summary.path or 'نامشخص'}` · پُرشده‌ها: {summary.fills} · تصمیم‌ها: "
        f"{summary.decisions} · زنجیره هش: "
        + ("سالم" if summary.chain_broken is None
           else f"شکسته در رکورد {summary.chain_broken}"),
        "",
        "| شرط | آستانه | وضعیت فعلی | ابزار موجود |",
        "| --- | --- | --- | --- |",
    ]

    tools = {
        "activity": "`aurora/governance/v2_gate.py` · `scripts/v2_gate.py` — بازپخش دفتر",
        "slippage": "`aurora/execution/paper_ledger.py` (بازپخش اسلیپیج) · دروازه V2",
        "reconciliation": "`aurora/execution/statement.py` · `scripts/v2_ingest_statement.py`",
    }
    labels = {c.key: c.label for c in report.conditions}
    for key in ("activity", "slippage", "reconciliation"):
        condition = next(c for c in report.conditions if c.key == key)
        current = _STATUS_WORD[condition.status]
        if condition.detail:
            current += f" — {condition.detail}"
        lines.append(f"| {labels[key]} (`{key}`) | {condition.bar} | {current} | "
                     f"{tools[key]} |")

    lines += [
        "",
        "## اقلام بسته‌شده",
        "",
        "- دفتر paper زنجیره‌هش و فقط-الحاقی (هر رکورد به قبلی گره خورده): "
        "`aurora/execution/paper_ledger.py` — تست: `tests/test_paper_ledger.py`",
        "- دروازه V2 با سه شرط قفل‌شده و بدون هرگونه override/force/bypass: "
        "`aurora/governance/v2_gate.py` · `scripts/v2_gate.py` — تست: `tests/test_v2_gate.py`",
        "- پل ورود صورت‌حساب کارگزار به دفتر (تحلیل CSV، تطبیق تصمیم، یک‌بار-شمردنی): "
        "`aurora/execution/statement.py` · `scripts/v2_ingest_statement.py` — "
        "تست: `tests/test_statement_ingest.py`",
        "- دروازه یک‌بار شمردن فیل‌ها در نمونه‌گیری (تکرار پاک‌نشدنی، فیل بی‌تیکت گزارش می‌شود): "
        "`aurora/execution/fill_capture.py` — تست: `tests/test_fill_capture.py`",
        "- ماژول تطبیق دفتر با کارگزار (break یعنی توقف معامله): "
        "`aurora/execution/reconcile.py` — تست: `tests/test_second_pass_audit.py`",
        "- گزارش تولیدشده دروازه که هر اجرا آن را بازنویسی می‌کند: `docs/V2_GATE.md`",
        "- همین سند بسته‌شدن، تولیدشده: `docs/V2_CLOSURE.md`",
        "",
        "## تنها ورودی باقی‌مانده از مالک",
        "",
        "یک CSV صورت‌حساب از بروکر دمو با شش ستون مستندشده. سطر سرصفحه دقیقاً این است:",
        "",
        "```csv",
        STATEMENT_HEADER,
        "```",
        "",
        "هر سطر یک فیل واقعی است: شناسه سفارش، نماد، سو (buy/sell)، قیمت فیل، مقدار، "
        "و زمان ISO. نام ستون‌ها به بزرگی/کوچکی حرف حساس نیست و ستون اضافه نادیده گرفته می‌شود.",
        "",
        "فرمان دقیق (دفتر پیش‌فرض `journal/paper_ledger.jsonl` است):",
        "",
        "```bash",
        INGEST_COMMAND,
        "```",
        "",
        "دروازه فعالیت را با ۹۰ روز یا ۲۰۰ معامله paper رد می‌کند، پس صورت‌حسابِ هر نشست "
        "جداگانه با همین فرمان وارد می‌شود تا یکی از این دو حدِ کمینه زده شود؛ واردکردن "
        "تکراری همین CSV چیزی اضافه نمی‌کند (شناسه تکراری گزارش و رد می‌شود) و فیلِ بی‌تصمیم "
        "با کد خروج ۲ بلند اعلام می‌شود.",
        "",
        "## قاعده صداقت",
        "",
        "- شرطی که اندازه‌گیری نشده «گذر» نیست؛ دروازه وضعیت اندازه‌گیری‌نشده را هرگز تأیید نمی‌کند.",
        "- زنجیره هش شکسته یعنی شواهد دستکاری شده‌اند؛ در آن حالت تأیید مسدود می‌شود، "
        "هر عددی که در دفتر باشد.",
        "- هیچ override، force یا مسیر عبور جایگزینی وجود ندارد و ساخته هم نمی‌شود؛ "
        "آستانه‌ها پیش از دیدن هر نتیجه در `docs/vision/AURORA_VISION_v1.3.md` §۴ قفل شده‌اند.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    text = build_report(root)
    target = root / "docs/V2_CLOSURE.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")

    summary = _relative_summary(
        PaperLedger(root / DEFAULT_LEDGER).replay(), root)
    report = v2_gate.evaluate(summary)
    for condition in report.conditions:
        print(f"{condition.key}: {condition.status} (bar: {condition.bar})")
    print(f"verdict: {'approved' if report.approved else 'rejected'} — "
          f"wrote {target.relative_to(root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())