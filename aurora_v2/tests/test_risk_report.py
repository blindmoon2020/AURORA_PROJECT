import json
import os
import random
import tempfile
import unittest

from aurora.data.db import Database
from aurora.risk import report as risk_report
from aurora.risk import var as varmod
from aurora.saas.auth_store import AuthStore
from aurora.web import app as web

BOOK = {"SPY": 0.35, "GLD": 0.15, "TLT": 0.30, "EEM": 0.10, "BTC-USD": 0.10}


def returns(n=600, seed=4):
    rnd = random.Random(seed)
    return {"SPY": [rnd.gauss(0.0004, 0.010) for _ in range(n)],
            "GLD": [rnd.gauss(0.0002, 0.008) for _ in range(n)],
            "TLT": [rnd.gauss(0.0001, 0.006) for _ in range(n)],
            "EEM": [rnd.gauss(0.0003, 0.013) for _ in range(n)],
            "BTC-USD": [rnd.gauss(0.0008, 0.035) for _ in range(n)]}


class VarTests(unittest.TestCase):
    def test_expected_shortfall_is_at_least_the_var_it_sits_beyond(self):
        table = varmod.var_table(returns(), BOOK)
        for level in ("95", "99"):
            self.assertGreaterEqual(table[f"es_{level}"], table[f"var_{level}"])

    def test_a_thin_sample_is_flagged_not_smoothed(self):
        table = varmod.var_table({k: v[:60] for k, v in returns().items()}, BOOK)
        self.assertTrue(table["thin_sample"])
        self.assertIn("احتیاط", table["note"])

    def test_an_empty_book_raises_instead_of_returning_zero(self):
        with self.assertRaises(ValueError):
            varmod.expected_shortfall({}, {"SPY": 1.0})


class ReportTests(unittest.TestCase):
    def test_the_report_carries_var_scenarios_tail_and_a_verdict(self):
        out = risk_report.build(BOOK, returns())
        self.assertIsNotNone(out["var"])
        self.assertEqual(len(out["scenarios"]), 4)
        self.assertGreater(out["tail_loss"], 0)
        self.assertIn("survives_crisis", out["verdict"])

    def test_losses_are_reported_as_positive_fractions(self):
        out = risk_report.build(BOOK, returns())
        for scenario in out["scenarios"]:
            self.assertLess(scenario["loss"], 0)          # a loss is negative
            self.assertLessEqual(abs(scenario["loss"]), 1.0)

    def test_a_crypto_heavy_book_is_judged_against_the_same_ceiling(self):
        heavy = {"BTC-USD": 0.60, "SPY": 0.40}
        out = risk_report.build(heavy)
        self.assertGreater(out["worst_scenario"], risk_report.build(BOOK)["worst_scenario"])

    def test_a_levered_book_is_named_as_levered(self):
        out = risk_report.build({"SPY": 0.8, "TLT": 0.7})
        self.assertTrue(any("اهرم" in n for n in out["notes"]))

    def test_without_returns_the_report_says_var_was_not_computed(self):
        out = risk_report.build(BOOK)
        self.assertIsNone(out["var"])
        self.assertTrue(any("VaR" in n for n in out["notes"]))


class RouteTests(unittest.TestCase):
    def setUp(self):
        db = Database(os.path.join(tempfile.mkdtemp(), "risk.db"))
        db.migrate()
        self.auth = AuthStore(db)
        self.auth.register("risker", "Str0ng-pass-2026")
        self.token = self.auth.login("risker", "Str0ng-pass-2026")

    def test_risk_requires_a_session(self):
        self.assertEqual(web.handle("POST", "/api/risk", "{}", auth=self.auth).status, 401)

    def test_risk_returns_the_report_over_the_router(self):
        res = web.handle("POST", "/api/risk", json.dumps({"weights": BOOK}), auth=self.auth,
                         headers={"authorization": f"Bearer {self.token}"})
        self.assertEqual(res.status, 200)
        self.assertIn("verdict", json.loads(res.body))

    def test_an_empty_book_is_a_400_not_a_crash(self):
        res = web.handle("POST", "/api/risk", json.dumps({"weights": {}}), auth=self.auth,
                         headers={"authorization": f"Bearer {self.token}"})
        self.assertEqual(res.status, 400)


if __name__ == "__main__":
    unittest.main()
