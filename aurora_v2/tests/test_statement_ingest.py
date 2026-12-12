"""Tests for the broker-statement bridge and the generated closure report.

The statement is the broker's record, not ours, so these tests hold the bridge
to the same honesty rules as the ledger: a fill with no matching decision is
appended unmatched (never dropped), an order id already on the ledger is a
duplicate (never appended twice), and the closure report must say the gate is
rejected while no real statement has been imported. All ledger files live in
TemporaryDirectory.
"""
import os
import tempfile
import unittest
from pathlib import Path

from aurora.execution.paper_ledger import PaperLedger
from aurora.execution.statement import ingest, parse_statement
from aurora.governance import v2_gate
from scripts import v2_closure

ROOT = Path(__file__).resolve().parents[1]

# BOM + mixed-case header + CRLF line endings: what a real export looks like.
VALID_CSV = (
    "\ufeffOrder_ID,Symbol,Side,Fill_Price,Quantity,TS,Comment\r\n"
    "o1,EURUSD,BUY,100.10,1,2026-01-01T09:00:00,ok\r\n"
    "o2,EURUSD,sell,100.05,2,2026-01-02T09:00:00,\r\n"
)


class ParseStatementTests(unittest.TestCase):
    def test_valid_csv_parses_with_bom_mixed_case_header_and_extra_column(self):
        fills = parse_statement(VALID_CSV)
        self.assertEqual(len(fills), 2)
        self.assertEqual((fills[0].order_id, fills[0].symbol), ("o1", "EURUSD"))
        self.assertEqual(fills[0].side, "buy")          # normalised to lower case
        self.assertEqual(fills[1].side, "sell")
        self.assertEqual((fills[0].fill_price, fills[0].quantity), (100.10, 1.0))
        self.assertEqual(fills[0].ts, "2026-01-01T09:00:00")
        self.assertEqual(fills[1].ts, "2026-01-02T09:00:00")

    def test_column_order_in_the_header_does_not_matter(self):
        text = ("ts,quantity,fill_price,side,symbol,order_id\n"
                "2026-01-01T09:00:00,1,100.1,buy,EURUSD,o1\n")
        fills = parse_statement(text)
        self.assertEqual(fills[0].order_id, "o1")
        self.assertEqual(fills[0].fill_price, 100.1)

    def test_a_malformed_row_raises_with_its_one_based_data_row_number(self):
        text = ("order_id,symbol,side,fill_price,quantity,ts\n"
                "o1,EURUSD,buy,100.10,1,2026-01-01T09:00:00\n"
                "o2,EURUSD,short,100.05,2,2026-01-02T09:00:00\n")
        with self.assertRaises(ValueError) as raised:
            parse_statement(text)
        self.assertIn("row 2", str(raised.exception))

    def test_a_non_numeric_price_on_the_first_data_row_is_row_1(self):
        text = ("order_id,symbol,side,fill_price,quantity,ts\n"
                "o1,EURUSD,buy,NaN,1,2026-01-01T09:00:00\n")
        with self.assertRaises(ValueError) as raised:
            parse_statement(text)
        self.assertIn("row 1", str(raised.exception))

    def test_a_missing_or_empty_cell_raises_with_the_row_number(self):
        text = ("order_id,symbol,side,fill_price,quantity,ts\n"
                "o1,EURUSD,buy,100.10,1,2026-01-01T09:00:00\n"
                "o2,EURUSD,buy,100.05\n")
        with self.assertRaises(ValueError) as raised:
            parse_statement(text)
        self.assertIn("row 2", str(raised.exception))

    def test_empty_text_raises(self):
        for text in ("", "   \n", "\ufeff\n"):
            with self.assertRaises(ValueError):
                parse_statement(text)


class IngestTests(unittest.TestCase):
    def _ledger_with_decisions(self, path, order_ids=("o1", "o2")):
        ledger = PaperLedger(path)
        for index, order_id in enumerate(order_ids):
            ledger.append_decision(f"2026-01-0{index + 1}T09:00:00", "EURUSD", "buy",
                                   100.0, 1.0, 10.0, order_id=order_id)
        return ledger

    def _statement_fills(self, order_ids=("o1", "o2")):
        return parse_statement(
            "order_id,symbol,side,fill_price,quantity,ts\n"
            + "".join(f"{o},EURUSD,buy,100.10,1,2026-01-0{i + 1}T09:00:00\n"
                      for i, o in enumerate(order_ids)))

    def _fill_records(self, ledger):
        return [r for r in ledger.read_records() if r.get("type") == "fill"]

    def test_matching_decisions_ingest_matched_with_full_reconciliation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "paper_ledger.jsonl"
            ledger = self._ledger_with_decisions(path)
            report = ingest(ledger, self._statement_fills())
            self.assertEqual(report.appended, 2)
            self.assertEqual(report.matched, 2)
            self.assertEqual(report.breaks, [])
            self.assertEqual(report.duplicates, [])
            self.assertTrue(all(r["statement_match"] is True
                                for r in self._fill_records(ledger)))
            summary = ledger.replay()
            self.assertEqual(summary.fills, 2)
            self.assertEqual(summary.reconciliation_pct, 100.0)
            by_key = {c.key: c for c in v2_gate.evaluate(summary).conditions}
            self.assertEqual(by_key["reconciliation"].status, "pass")

    def test_slippage_is_not_part_of_matching(self):
        """A fill at a terrible price is still the same fill, and stays matched."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger = self._ledger_with_decisions(Path(tmp) / "paper_ledger.jsonl")
            fills = parse_statement(
                "order_id,symbol,side,fill_price,quantity,ts\n"
                "o1,EURUSD,buy,101.50,1,2026-01-01T09:00:00\n")   # 150 bps of slippage
            report = ingest(ledger, fills)
            self.assertEqual(report.matched, 1)
            self.assertEqual(report.breaks, [])

    def test_side_or_quantity_mismatch_is_a_break_not_a_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = self._ledger_with_decisions(Path(tmp) / "paper_ledger.jsonl")
            fills = parse_statement(
                "order_id,symbol,side,fill_price,quantity,ts\n"
                "o1,EURUSD,sell,100.10,1,2026-01-01T09:00:00\n"      # wrong side
                "o2,EURUSD,buy,100.10,3,2026-01-02T09:00:00\n")      # wrong quantity
            report = ingest(ledger, fills)
            self.assertEqual(report.appended, 2)
            self.assertEqual(report.matched, 0)
            self.assertEqual(len(report.breaks), 2)
            self.assertIn("order o1", report.breaks[0])

    def test_a_fill_with_no_decision_is_appended_unmatched_and_fails_the_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "paper_ledger.jsonl"
            ledger = self._ledger_with_decisions(path, order_ids=("o1",))
            report = ingest(ledger, self._statement_fills(("o1", "o9")))
            self.assertEqual(report.appended, 2)
            self.assertEqual(report.matched, 1)
            self.assertEqual(len(report.breaks), 1)
            self.assertIn("order o9", report.breaks[0])
            records = {r["order_id"]: r for r in self._fill_records(ledger)}
            self.assertIs(records["o9"]["statement_match"], False)
            summary = ledger.replay()
            self.assertEqual(summary.reconciliation_pct, 50.0)
            by_key = {c.key: c for c in v2_gate.evaluate(summary).conditions}
            self.assertEqual(by_key["reconciliation"].status, "fail")

    def test_ingesting_the_same_statement_twice_appends_nothing_the_second_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "paper_ledger.jsonl"
            ledger = self._ledger_with_decisions(path)
            first = ingest(ledger, self._statement_fills())
            self.assertEqual(first.appended, 2)
            records_before = ledger.read_records()
            second = ingest(ledger, self._statement_fills())
            self.assertEqual(second.appended, 0)
            self.assertEqual(second.matched, 0)
            self.assertEqual(sorted(second.duplicates), ["o1", "o2"])
            self.assertEqual(ledger.read_records(), records_before)  # byte-identical
            self.assertEqual(ledger.replay().fills, 2)
            self.assertEqual(ledger.replay().reconciliation_pct, 100.0)

    def test_a_repeated_order_id_inside_one_statement_counts_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = self._ledger_with_decisions(Path(tmp) / "paper_ledger.jsonl")
            fills = parse_statement(
                "order_id,symbol,side,fill_price,quantity,ts\n"
                "o1,EURUSD,buy,100.10,1,2026-01-01T09:00:00\n"
                "o1,EURUSD,buy,100.10,1,2026-01-01T09:00:00\n")
            report = ingest(ledger, fills)
            self.assertEqual(report.appended, 1)
            self.assertEqual(report.duplicates, ["o1"])
            self.assertEqual(ledger.replay().fills, 1)


class ClosureReportTests(unittest.TestCase):
    def test_build_report_contains_the_three_conditions_and_the_command(self):
        text = v2_closure.build_report(ROOT)
        for key in ("activity", "slippage", "reconciliation"):
            self.assertIn(key, text)
        self.assertIn(v2_closure.STATEMENT_HEADER, text)
        self.assertIn(v2_closure.INGEST_COMMAND, text)
        self.assertIn("python3 scripts/v2_ingest_statement.py statement.csv", text)
        self.assertIn("order_id,symbol,side,fill_price,quantity,ts", text)

    def test_build_report_says_the_gate_is_not_approved(self):
        text = v2_closure.build_report(ROOT)
        self.assertIn("بسته‌شدن مهندسی", text)
        self.assertIn("دروازه تأیید نشده است", text)
        self.assertIn("رد", text)

    def test_build_report_is_deterministic_across_two_calls(self):
        self.assertEqual(v2_closure.build_report(ROOT), v2_closure.build_report(ROOT))

    def test_the_committed_closure_doc_equals_build_report_of_the_repo_root(self):
        committed = (ROOT / "docs" / "V2_CLOSURE.md").read_text(encoding="utf-8")
        cwd = os.getcwd()
        try:
            os.chdir(ROOT)
            self.assertEqual(v2_closure.build_report(Path(".")), committed)
        finally:
            os.chdir(cwd)


if __name__ == "__main__":
    unittest.main()