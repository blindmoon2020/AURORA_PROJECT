"""Tests for the append-only, hash-chained paper ledger.

The ledger is the evidence the V2 gate reads, so the tests attack it the way a
biased operator would: edit a fill price after the fact, delete an inconvenient
record, and ask for a summary of a session that never started. Every file is
written inside a TemporaryDirectory.
"""
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from aurora.execution import paper_ledger
from aurora.execution.paper_ledger import PaperLedger

BASE = datetime(2026, 1, 5, 10, 0, 0)


class LedgerTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "paper_ledger.jsonl"
        self.ledger = PaperLedger(self.path)

    def build_small_session(self):
        """3 decisions and 3 fills over 10 days: buys at +10 bps, a sell at +10 bps."""
        rows = [
            ("buy", 100.0, 100.1, True),    # +10.0 bps (filled higher)
            ("buy", 100.0, 100.1, True),     # +10.0 bps
            ("sell", 200.0, 199.8, False),  # +10.0 bps (filled lower), statement mismatch
        ]
        for i, (side, decision_price, fill_price, match) in enumerate(rows):
            ts = BASE + timedelta(days=5.0 * i)
            self.ledger.append_decision(ts, "EURUSD", side, decision_price, 1.0, 10.0,
                                        order_id=f"o{i}")
            self.ledger.append_fill(ts, f"o{i}", fill_price, 1.0, statement_match=match)

    def records(self):
        return [json.loads(line) for line in
                self.path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def rewrite(self, records):
        self.path.write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
            encoding="utf-8")


class EmptyLedgerTests(LedgerTestCase):
    def test_a_missing_file_replays_to_an_empty_summary_not_an_exception(self):
        summary = PaperLedger(self.path / "subdir" / "missing.jsonl").replay()
        self.assertEqual(summary.decisions, 0)
        self.assertEqual(summary.fills, 0)
        self.assertEqual(summary.filled_ratio, 0.0)
        self.assertIsNone(summary.session_start_ts)
        self.assertIsNone(summary.days_elapsed)
        self.assertIsNone(summary.mean_slippage_bps)
        self.assertIsNone(summary.model_bps)
        self.assertIsNone(summary.slippage_deviation_pct)
        self.assertIsNone(summary.reconciliation_pct)
        self.assertIsNone(summary.chain_broken)
        self.assertIsNone(PaperLedger(self.path).verify_chain())

    def test_an_empty_file_is_also_an_empty_session(self):
        self.path.write_text("", encoding="utf-8")
        summary = self.ledger.replay()
        self.assertEqual(summary.decisions, 0)
        self.assertEqual(summary.fills, 0)


class HashChainTests(LedgerTestCase):
    def test_records_are_hash_chained_to_their_predecessor(self):
        self.build_small_session()
        lines = self.records()
        self.assertEqual(len(lines), 6)
        self.assertEqual(lines[0]["prev_hash"], paper_ledger.GENESIS)
        for previous, current in zip(lines, lines[1:]):
            self.assertEqual(current["prev_hash"], previous["hash"])
        for line in lines:
            self.assertEqual(line["hash"],
                             paper_ledger.record_hash(line, line["prev_hash"]))
        self.assertIsNone(self.ledger.verify_chain())

    def test_a_tampered_price_breaks_the_chain_at_its_index(self):
        self.build_small_session()
        records = self.records()
        records[5]["fill_price"] = 199.9   # someone improved the fill after the fact
        self.rewrite(records)
        self.assertEqual(self.ledger.verify_chain(), 5)
        self.assertEqual(self.ledger.replay().chain_broken, 5)

    def test_a_tampered_decision_breaks_the_chain_at_its_index(self):
        self.build_small_session()
        records = self.records()
        records[0]["model_cost_bps"] = 1.0  # and quietly lowered the model's assumption
        self.rewrite(records)
        self.assertEqual(self.ledger.verify_chain(), 0)

    def test_a_deleted_record_breaks_the_chain_at_the_gap(self):
        self.build_small_session()
        records = self.records()
        del records[3]
        self.rewrite(records)
        self.assertEqual(self.ledger.verify_chain(), 3)

    def test_an_unparsable_line_is_reported_not_swallowed(self):
        self.build_small_session()
        lines = self.path.read_text(encoding="utf-8").splitlines()
        lines[2] = "{not json"
        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.assertEqual(self.ledger.verify_chain(), 2)


class ReplayTests(LedgerTestCase):
    def test_replay_reports_the_exact_session_numbers(self):
        self.build_small_session()
        s = self.ledger.replay()
        self.assertEqual(s.session_start_ts, "2026-01-05T10:00:00")
        self.assertEqual(s.days_elapsed, 10.0)
        self.assertEqual(s.decisions, 3)
        self.assertEqual(s.fills, 3)
        self.assertEqual(s.filled_ratio, 1.0)
        self.assertEqual(s.model_bps, 10.0)
        self.assertAlmostEqual(s.mean_slippage_bps, 10.0, places=6)
        self.assertAlmostEqual(s.slippage_deviation_pct, 0.0, places=6)
        self.assertAlmostEqual(s.reconciliation_pct, 200.0 / 3.0, places=9)
        self.assertIsNone(s.chain_broken)

    def test_slippage_is_positive_when_either_side_fills_worse(self):
        self.ledger.append_decision(BASE, "X", "buy", 100.0, 1.0, 10.0, order_id="b")
        self.ledger.append_fill(BASE, "b", 100.2, 1.0)       # buy filled higher: +20 bps
        self.ledger.append_decision(BASE, "X", "sell", 100.0, 1.0, 10.0, order_id="s")
        self.ledger.append_fill(BASE, "s", 99.8, 1.0)       # sell filled lower: +20 bps
        s = self.ledger.replay()
        self.assertAlmostEqual(s.mean_slippage_bps, 20.0, places=6)

    def test_a_fill_without_a_matching_decision_is_counted_but_not_measured(self):
        self.ledger.append_decision(BASE, "EURUSD", "buy", 100.0, 1.0, 10.0, order_id="o0")
        self.ledger.append_fill(BASE, "ghost", 100.1, 1.0, statement_match=True)
        s = self.ledger.replay()
        self.assertEqual(s.fills, 1)
        self.assertEqual(s.filled_ratio, 1.0)
        self.assertIsNone(s.mean_slippage_bps)
        self.assertIsNone(s.slippage_deviation_pct)
        self.assertEqual(s.reconciliation_pct, 100.0)

    def test_a_session_with_decisions_but_no_fills_has_no_slippage(self):
        self.ledger.append_decision(BASE, "EURUSD", "buy", 100.0, 1.0, 10.0, order_id="o0")
        s = self.ledger.replay()
        self.assertEqual(s.decisions, 1)
        self.assertEqual(s.fills, 0)
        self.assertEqual(s.filled_ratio, 0.0)
        self.assertIsNone(s.mean_slippage_bps)
        self.assertIsNone(s.reconciliation_pct)
        self.assertEqual(s.model_bps, 10.0)


if __name__ == "__main__":
    unittest.main()