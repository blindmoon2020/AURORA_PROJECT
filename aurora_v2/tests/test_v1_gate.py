import unittest

from aurora.governance import v1_gate


def planted(**overrides):
    """A study that meets every condition, so each test can spoil exactly one of them."""
    fields = dict(key="planted", hypothesis="h", source="tests", symbols=25, years=12.0,
                  oos_trades=400, oos_profit_factor=1.6, deflated_sharpe=0.97, pbo=0.05,
                  trials=1)
    fields.update(overrides)
    return v1_gate.StudyEvidence(**fields)


class GateTests(unittest.TestCase):
    def test_a_study_that_meets_all_seven_conditions_is_approved(self):
        report = v1_gate.evaluate(planted())
        self.assertEqual(report.met, 7)
        self.assertTrue(report.approved)

    def test_a_missing_number_is_unmeasured_and_never_approved(self):
        report = v1_gate.evaluate(planted(oos_trades=None))
        trades = next(c for c in report.conditions if c.key == "oos_trades")
        self.assertIsNone(trades.ok)
        self.assertIn("oos_trades", report.unmeasured())
        self.assertFalse(report.approved)

    def test_a_low_profit_factor_is_a_failure_not_a_missing_value(self):
        report = v1_gate.evaluate(planted(oos_profit_factor=0.42))
        pf = next(c for c in report.conditions if c.key == "oos_profit_factor")
        self.assertIs(pf.ok, False)
        self.assertIn("oos_profit_factor", report.failures())

    def test_pbo_above_the_ceiling_fails(self):
        report = v1_gate.evaluate(planted(pbo=0.16))
        pbo = next(c for c in report.conditions if c.key == "pbo")
        self.assertIs(pbo.ok, False)

    def test_dsr_below_the_bar_fails(self):
        report = v1_gate.evaluate(planted(deflated_sharpe=0.299))
        dsr = next(c for c in report.conditions if c.key == "deflated_sharpe")
        self.assertIs(dsr.ok, False)

    def test_min_btl_scales_with_the_number_of_trials(self):
        # 81 trials at a target Sharpe of 1.0 need about six years of history.
        self.assertAlmostEqual(planted(trials=81).min_btl_years(), 6.0, delta=0.5)

    def test_a_short_history_fails_the_min_btl_condition(self):
        short = v1_gate.evaluate(planted(years=2.8, trials=81))
        btl = next(c for c in short.conditions if c.key == "min_btl")
        self.assertIs(btl.ok, False)
        long_enough = v1_gate.evaluate(planted(years=10.0, trials=81))
        self.assertIs(next(c for c in long_enough.conditions if c.key == "min_btl").ok, True)

    def test_fewer_than_twenty_symbols_fails(self):
        report = v1_gate.evaluate(planted(symbols=15))
        self.assertIn("symbols", report.failures())

    def test_the_report_marks_unmeasured_separately_from_failed(self):
        text = v1_gate.render_markdown([v1_gate.evaluate(planted(oos_trades=None))])
        self.assertIn("اندازه‌گیری نشده", text)
        self.assertIn("planted", text)
        self.assertIn("رد", text)


if __name__ == "__main__":
    unittest.main()
