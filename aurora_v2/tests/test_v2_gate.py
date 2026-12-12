"""Tests for the V2 gate: paper execution proven, or honestly not yet.

Each test builds a session that passes everything and then spoils exactly one
number, mirroring tests/test_v1_gate.py. The two big sessions are written
through the real hash-chained ledger so the gate is tested against what
`replay` actually produces, not against hand-typed constants. All files live in
TemporaryDirectory.
"""
import inspect
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from aurora.execution.paper_ledger import LedgerSummary, PaperLedger
from aurora.governance import v2_gate


def session(**overrides):
    """A summary that meets every condition, so each test can spoil exactly one."""
    fields = dict(path="journal/paper_ledger.jsonl",
                  session_start_ts="2026-01-01T09:00:00",
                  days_elapsed=100.0, decisions=250, fills=250, filled_ratio=1.0,
                  mean_slippage_bps=10.0, model_bps=10.0, slippage_deviation_pct=0.0,
                  reconciliation_pct=100.0, chain_broken=None)
    fields.update(overrides)
    return LedgerSummary(**fields)


def by_key(report):
    return {c.key: c for c in report.conditions}


def build_ledger(path, decisions, days, fill_offset_bps=10.0, model_bps=10.0,
                 unmatched_index=None):
    """A real hash-chained session: one decision and one same-timestamp fill per index."""
    ledger = PaperLedger(path)
    base = datetime(2026, 1, 1, 9, 0, 0)
    span = timedelta(days=days)
    for i in range(decisions):
        ts = base + (span * i / max(decisions - 1, 1))
        decision_price = 100.0
        ledger.append_decision(ts, "EURUSD", "buy", decision_price, 1.0, model_bps,
                              order_id=f"o{i}")
        fill_price = decision_price * (1.0 + fill_offset_bps / 10_000.0)
        match = (i != unmatched_index) if unmatched_index is not None else True
        ledger.append_fill(ts, f"o{i}", fill_price, 1.0, statement_match=match)
    return ledger


class EmptyEvidenceTests(unittest.TestCase):
    def test_an_empty_ledger_is_all_unmeasured_and_never_approved(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = PaperLedger(Path(tmp) / "missing.jsonl").replay()
        report = v2_gate.evaluate(summary)
        self.assertEqual(report.met, 0)
        self.assertEqual(report.measured, 0)
        self.assertEqual(report.unmeasured(), ["activity", "slippage", "reconciliation"])
        self.assertFalse(report.approved)

    def test_an_explicitly_empty_summary_is_also_all_unmeasured(self):
        report = v2_gate.evaluate(LedgerSummary.empty())
        self.assertEqual([c.status for c in report.conditions],
                         ["unmeasured", "unmeasured", "unmeasured"])
        self.assertFalse(report.approved)

    def test_zero_fills_leave_slippage_and_reconciliation_unmeasured(self):
        report = v2_gate.evaluate(session(fills=0, filled_ratio=0.0,
                                          mean_slippage_bps=None, model_bps=None,
                                          slippage_deviation_pct=None,
                                          reconciliation_pct=None))
        keys = by_key(report)
        self.assertEqual(keys["activity"].status, "pass")  # 100 days carry it alone
        self.assertEqual(keys["slippage"].status, "unmeasured")
        self.assertEqual(keys["reconciliation"].status, "unmeasured")
        self.assertEqual(report.unmeasured(), ["slippage", "reconciliation"])
        self.assertFalse(report.approved)


class FullSessionTests(unittest.TestCase):
    def test_250_fills_over_100_days_at_model_slippage_is_approved(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = build_ledger(Path(tmp) / "paper_ledger.jsonl",
                                   decisions=250, days=100).replay()
        self.assertEqual(summary.decisions, 250)
        self.assertEqual(summary.fills, 250)
        self.assertEqual(summary.days_elapsed, 100.0)
        self.assertEqual(summary.model_bps, 10.0)
        self.assertAlmostEqual(summary.mean_slippage_bps, 10.0, places=6)
        self.assertAlmostEqual(summary.slippage_deviation_pct, 0.0, places=6)
        self.assertEqual(summary.reconciliation_pct, 100.0)
        self.assertIsNone(summary.chain_broken)
        report = v2_gate.evaluate(summary)
        self.assertEqual([c.status for c in report.conditions], ["pass", "pass", "pass"])
        self.assertTrue(report.approved)

    def test_two_hundred_fills_pass_activity_without_ninety_days(self):
        report = v2_gate.evaluate(session(days_elapsed=10.0, fills=200, decisions=200))
        self.assertEqual(by_key(report)["activity"].status, "pass")
        self.assertTrue(report.approved)


class ActivityBoundaryTests(unittest.TestCase):
    def test_exactly_ninety_days_passes_activity(self):
        report = v2_gate.evaluate(session(days_elapsed=90.0, fills=100, decisions=100))
        self.assertEqual(by_key(report)["activity"].status, "pass")
        self.assertTrue(report.approved)

    def test_just_under_ninety_days_and_just_under_200_fills_fails(self):
        report = v2_gate.evaluate(session(days_elapsed=89.9, fills=199, decisions=199))
        self.assertEqual(by_key(report)["activity"].status, "fail")
        self.assertIn("activity", report.failures())
        self.assertFalse(report.approved)


class SlippageTests(unittest.TestCase):
    def test_slippage_three_times_the_model_fails(self):
        report = v2_gate.evaluate(session(mean_slippage_bps=30.0,
                                          slippage_deviation_pct=200.0))
        self.assertEqual(by_key(report)["slippage"].status, "fail")
        self.assertFalse(report.approved)

    def test_exactly_fifty_percent_deviation_is_the_passing_boundary(self):
        report = v2_gate.evaluate(session(mean_slippage_bps=5.0,
                                          slippage_deviation_pct=50.0))
        self.assertEqual(by_key(report)["slippage"].status, "pass")

    def test_just_over_fifty_percent_deviation_fails(self):
        report = v2_gate.evaluate(session(mean_slippage_bps=5.0,
                                          slippage_deviation_pct=50.1))
        self.assertEqual(by_key(report)["slippage"].status, "fail")

    def test_fifty_percent_deviation_is_recomputed_from_the_raw_numbers_if_missing(self):
        report = v2_gate.evaluate(session(mean_slippage_bps=5.0,
                                          slippage_deviation_pct=None))
        self.assertEqual(by_key(report)["slippage"].status, "pass")

    def test_three_times_the_model_measured_on_a_real_ledger_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = build_ledger(Path(tmp) / "paper_ledger.jsonl", decisions=250,
                                   days=100, fill_offset_bps=30.0).replay()
        self.assertAlmostEqual(summary.mean_slippage_bps, 30.0, places=6)
        self.assertAlmostEqual(summary.slippage_deviation_pct, 200.0, places=6)
        report = v2_gate.evaluate(summary)
        self.assertEqual(by_key(report)["slippage"].status, "fail")
        self.assertFalse(report.approved)


class ReconciliationTests(unittest.TestCase):
    def test_one_unmatched_fill_of_ten_gives_ninety_percent_and_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = build_ledger(Path(tmp) / "paper_ledger.jsonl", decisions=10,
                                   days=100, unmatched_index=7).replay()
        self.assertEqual(summary.fills, 10)
        self.assertEqual(summary.reconciliation_pct, 90.0)
        report = v2_gate.evaluate(summary)
        self.assertEqual(by_key(report)["reconciliation"].status, "fail")
        self.assertFalse(report.approved)

    def test_a_hundred_percent_on_a_real_ledger_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = build_ledger(Path(tmp) / "paper_ledger.jsonl", decisions=10,
                                   days=100).replay()
        self.assertEqual(summary.reconciliation_pct, 100.0)
        self.assertEqual(by_key(v2_gate.evaluate(summary))["reconciliation"].status, "pass")


class ChainIntegrityTests(unittest.TestCase):
    def test_a_tampered_chain_blocks_approval_even_when_the_numbers_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "paper_ledger.jsonl"
            build_ledger(path, decisions=250, days=100)
            records = [json.loads(line) for line in
                       path.read_text(encoding="utf-8").splitlines() if line.strip()]
            records[301]["fill_price"] = 99.0   # a fill quietly improved after the fact
            path.write_text(
                "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
                encoding="utf-8")
            summary = PaperLedger(path).replay()
        self.assertEqual(summary.chain_broken, 301)
        report = v2_gate.evaluate(summary)
        self.assertFalse(report.evidence_intact)
        self.assertFalse(report.approved)

    def test_a_synthetic_summary_with_a_broken_chain_is_not_approved(self):
        report = v2_gate.evaluate(session(chain_broken=12))
        self.assertFalse(report.evidence_intact)
        self.assertFalse(report.approved)


class NoOverrideTests(unittest.TestCase):
    def test_no_override_or_force_argument_exists(self):
        parameters = inspect.signature(v2_gate.evaluate).parameters
        self.assertEqual(list(parameters), ["summary"])
        for name, parameter in parameters.items():
            self.assertNotIn(name, ("override", "force", "bypass", "force_approve"))
            self.assertNotEqual(parameter.kind, inspect.Parameter.VAR_KEYWORD)

    def test_the_bars_are_module_constants_no_caller_can_loosen(self):
        self.assertEqual(v2_gate.V2_RULE["min_days"], 90.0)
        self.assertEqual(v2_gate.V2_RULE["min_fills"], 200)
        self.assertEqual(v2_gate.V2_RULE["max_slippage_deviation_pct"], 50.0)
        self.assertEqual(v2_gate.V2_RULE["min_reconciliation_pct"], 100.0)


class MarkdownTests(unittest.TestCase):
    def test_markdown_says_it_is_generated_and_must_not_be_hand_edited(self):
        text = v2_gate.render_markdown(v2_gate.evaluate(session()))
        self.assertIn("دروازه V2", text)
        self.assertIn("تولیدشده، دستی ویرایش نکنید", text)
        self.assertIn("تأیید", text)

    def test_markdown_of_an_empty_session_shows_unmeasured_not_pass(self):
        text = v2_gate.render_markdown(v2_gate.evaluate(LedgerSummary.empty()))
        self.assertIn("اندازه‌گیری نشده", text)
        self.assertIn("رد", text)
        self.assertNotIn("✅", text)


if __name__ == "__main__":
    unittest.main()