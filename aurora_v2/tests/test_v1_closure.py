"""V1 closure must be a generated decision, and the committed doc must be exactly that output.

The tests call `build_report` directly instead of running the script, so the real
`docs/V1_CLOSURE.md` is never touched. The last test still compares it byte for byte with a
fresh build, which is the only thing that keeps the committed doc honest.
"""
import unittest
from pathlib import Path

from aurora.governance import studies as ledger
from scripts import v1_closure, v1_programme

ROOT = Path(__file__).resolve().parents[1]
APPROVED_PER_STUDY = ("tsmom_weekly_39", "xsec_momentum_12_1", "dual_momentum_39")


def table_row(text: str, key: str):
    for line in text.splitlines():
        if line.startswith(f"| {key} |"):
            return [cell.strip() for cell in line.strip("|").split("|")]
    raise AssertionError(f"no table row for {key}")


class ClosureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = v1_closure.build_report(ROOT)

    def test_every_registered_study_is_in_the_table(self):
        keys = [s.key for s in ledger.load_ledger(ROOT)]
        self.assertEqual(len(keys), 11)
        for key in keys:
            self.assertIn(key, self.report)

    def test_the_per_study_approved_studies_are_rejected_after_the_charge(self):
        for key in APPROVED_PER_STUDY:
            row = table_row(self.report, key)
            self.assertEqual(row[4], "تأیید", f"{key} should pass the per-study gate")
            self.assertEqual(row[5], "بله", f"{key} should be in the programme charge")
            self.assertEqual(row[6], "رد", f"{key} must read رد after the programme charge")

    def test_no_study_is_silently_left_out_of_the_charge(self):
        for key in v1_programme.NOT_CHARGEABLE:
            self.assertIn(key, self.report)
            self.assertIn(f"**{key}**", self.report)
        self.assertIn("هیچ مطالعه‌ای بی‌صدا حذف نشده است", self.report)

    def test_the_report_is_deterministic(self):
        self.assertEqual(v1_closure.build_report(ROOT), self.report)

    def test_the_verdict_line_states_the_zero_capital_decision(self):
        self.assertIn("V1 به‌عنوان تصمیم بسته شد", self.report)
        self.assertIn("سرمایه واقعی صفر می‌ماند", self.report)

    def test_the_committed_doc_is_exactly_what_the_script_writes(self):
        committed = (ROOT / "docs/V1_CLOSURE.md").read_text(encoding="utf-8")
        expected = v1_closure.build_report(Path("."))
        self.assertEqual(
            committed, expected,
            "docs/V1_CLOSURE.md does not match `python3 scripts/v1_closure.py`. "
            "Regenerate it; hand edits to this doc are worthless.")


if __name__ == "__main__":
    unittest.main()