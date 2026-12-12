"""The PBO rule: a locked single-configuration study may skip it; nothing else may.

PBO measures selection bias, so a study that made no selection cannot be judged by it. That is
the only door this rule opens, and it stays shut unless the pre-registration hash still verifies.
These tests hold both sides: the door works, and it does not work without the lock.
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from aurora.governance import studies as ledger, v1_gate

ROOT = Path(__file__).resolve().parents[1]


def evidence(**overrides):
    base = dict(key="study", hypothesis="h", source="s", symbols=39, years=20.0,
                oos_trades=350, oos_profit_factor=2.15, deflated_sharpe=0.96)
    base.update(overrides)
    return v1_gate.StudyEvidence(**base)


def condition(report, key):
    return next(c for c in report.conditions if c.key == key)


class PboRuleTests(unittest.TestCase):
    def test_a_locked_single_configuration_is_not_applicable_and_can_pass(self):
        report = v1_gate.evaluate(evidence(trials=1, prereg_digest="abc123",
                                           prereg_verified=True))
        self.assertEqual(condition(report, "pbo").status, "not_applicable")
        self.assertEqual(report.not_applicable(), ["pbo"])
        self.assertTrue(report.approved)
        self.assertEqual(report.met, 6)

    def test_without_a_verified_hash_the_condition_stays_unmeasured(self):
        report = v1_gate.evaluate(evidence(trials=1, prereg_digest="abc123",
                                           prereg_verified=False))
        self.assertEqual(condition(report, "pbo").status, "unmeasured")
        self.assertIn("pbo", report.unmeasured())
        self.assertFalse(report.approved)

    def test_a_study_without_any_pre_registration_stays_unmeasured(self):
        report = v1_gate.evaluate(evidence(trials=1))
        self.assertEqual(condition(report, "pbo").status, "unmeasured")
        self.assertFalse(report.approved)

    def test_a_searched_grid_still_has_to_clear_the_bar(self):
        report = v1_gate.evaluate(evidence(trials=4, pbo=0.70, prereg_digest="abc123",
                                           prereg_verified=True))
        self.assertEqual(condition(report, "pbo").status, "fail")
        self.assertIn("pbo", report.failures())
        self.assertFalse(report.approved)

    def test_a_measured_pbo_under_the_bar_passes_normally(self):
        report = v1_gate.evaluate(evidence(trials=4, pbo=0.05, prereg_verified=True))
        self.assertEqual(condition(report, "pbo").status, "pass")
        self.assertTrue(report.approved)


class RealLedgerTests(unittest.TestCase):
    """The committed ledger, read the way the gate reads it."""

    def test_the_approved_set_is_exactly_the_locked_studies(self):
        """Approval is not a moving target: this list changes only when a locked study is added."""
        reports = v1_gate.evaluate_all(ledger.load_ledger(ROOT))
        approved = sorted(r.study.key for r in reports if r.approved)
        self.assertEqual(approved, ["dual_momentum_39", "tsmom_weekly_39", "xsec_momentum_12_1"])

    def test_every_approved_study_has_a_verified_pre_registration(self):
        reports = v1_gate.evaluate_all(ledger.load_ledger(ROOT))
        for report in reports:
            if report.approved:
                self.assertTrue(report.study.prereg_verified, report.study.key)
                self.assertEqual(report.not_applicable(), ["pbo"], report.study.key)
                self.assertEqual(report.failures(), [], report.study.key)

    def test_the_approved_study_clears_every_applicable_condition(self):
        report = next(r for r in v1_gate.evaluate_all(ledger.load_ledger(ROOT))
                      if r.study.key == "tsmom_weekly_39")
        self.assertEqual(report.failures(), [])
        self.assertEqual(report.not_applicable(), ["pbo"])
        self.assertEqual(report.measured, 6)
        self.assertGreaterEqual(report.study.oos_trades, v1_gate.V1_RULE["min_oos_trades"])
        self.assertGreaterEqual(report.study.deflated_sharpe,
                                v1_gate.V1_RULE["min_deflated_sharpe"])

    def test_editing_the_locked_record_revokes_the_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            shutil.copy(ROOT / "docs/v1_studies.json", root / "docs/v1_studies.json")
            locked = json.loads((ROOT / "docs/prereg.json").read_text(encoding="utf-8"))
            for record in locked:
                if record["key"] == "tsmom_weekly_39":
                    record["funding_rule"]["max_pbo"] = 0.5      # a quieter bar, after the fact
            (root / "docs/prereg.json").write_text(json.dumps(locked, ensure_ascii=False),
                                                   encoding="utf-8")
            reports = v1_gate.evaluate_all(ledger.load_ledger(root))
            study = next(r for r in reports if r.study.key == "tsmom_weekly_39")
            self.assertEqual(condition(study, "pbo").status, "unmeasured")
            self.assertFalse(study.approved)


if __name__ == "__main__":
    unittest.main()
