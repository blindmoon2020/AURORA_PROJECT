import json
import os
import tempfile
import unittest

from aurora.core.outbox import Outbox
from aurora.data.db import Database
from aurora.portfolio import rebalance as rb
from aurora.risk import alerts as alertmod
from aurora.saas.auth_store import AuthStore
from aurora.web import app as web

CURRENT = {"VT": 0.44, "GLD": 0.10, "AGG": 0.26, "CASH": 0.20}
TARGETS = {"VT": 0.40, "GLD": 0.15, "AGG": 0.25, "CASH": 0.20}
PRICES = {"VT": 124.5, "GLD": 326.9, "AGG": 98.4}


class RebalanceTests(unittest.TestCase):
    def test_sells_come_before_buys_so_no_leverage_is_needed(self):
        plan = rb.plan(CURRENT, TARGETS, PRICES, 1_000_000_000)
        sides = [i.side for i in plan.instructions]
        self.assertEqual(sides, sorted(sides, key=lambda s: 0 if s == "sell" else 1))
        self.assertGreaterEqual(plan.cash_after, 0)

    def test_the_numbers_match_the_drift(self):
        plan = rb.plan(CURRENT, TARGETS, PRICES, 1_000_000_000)
        vt = [i for i in plan.instructions if i.symbol == "VT"][0]
        self.assertAlmostEqual(vt.notional, 40_000_000, places=2)
        self.assertAlmostEqual(vt.units, 40_000_000 / 124.5, places=4)

    def test_cash_is_a_residual_not_an_instrument(self):
        plan = rb.plan(CURRENT, TARGETS, PRICES, 1_000_000_000)
        self.assertEqual([r for r in plan.refused if r["symbol"] == "CASH"], [])
        self.assertNotIn("CASH", [i.symbol for i in plan.instructions])

    def test_a_missing_price_is_refused_not_guessed(self):
        plan = rb.plan({"XYZ": 0.10}, {"XYZ": 0.20}, {}, 1_000_000)
        self.assertTrue(any(r["symbol"] == "XYZ" for r in plan.refused))
        self.assertEqual(plan.instructions, [])

    def test_noise_sized_trades_are_skipped(self):
        plan = rb.plan({"VT": 0.401}, {"VT": 0.40}, {"VT": 100.0}, 1_000_000)
        self.assertEqual(plan.instructions, [])

    def test_a_book_that_needs_more_buys_than_sells_is_flagged(self):
        plan = rb.plan({"A": 0.30}, {"A": 0.10, "B": 0.35, "C": 0.35},
                       {"A": 100.0, "B": 100.0, "C": 100.0}, 1_000_000)
        self.assertTrue(any(r["symbol"] == "__book__" for r in plan.refused))

    def test_zero_equity_is_refused(self):
        with self.assertRaises(ValueError):
            rb.plan(CURRENT, TARGETS, PRICES, 0)


class AlertTests(unittest.TestCase):
    def test_drift_beyond_tolerance_becomes_a_warning(self):
        found = alertmod.drift_alerts({"VT": 0.44}, {"VT": 0.40}, tolerance=0.02)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].severity, "warning")

    def test_a_drawdown_past_the_threshold_is_critical_when_it_doubles(self):
        alert = alertmod.drawdown_alert([100, 100, 70], threshold=0.10)
        self.assertIsNotNone(alert)
        self.assertEqual(alert.severity, "critical")

    def test_stale_data_is_an_incident_not_a_market_event(self):
        alert = alertmod.stale_data_alerts({"SPY": 1000}, max_age=900)[0]
        self.assertEqual(alert.kind, "stale_data")
        self.assertEqual(alert.severity, "critical")

    def test_alerts_are_delivered_through_the_outbox(self):
        db = Database(os.path.join(tempfile.mkdtemp(), "al.db"))
        db.migrate()
        box = Outbox(db)
        queued = alertmod.publish(alertmod.drift_alerts({"VT": 0.5}, {"VT": 0.4}), box)
        self.assertEqual(queued, 1)
        self.assertEqual(box.pending(), 1)


class RouteTests(unittest.TestCase):
    def setUp(self):
        db = Database(os.path.join(tempfile.mkdtemp(), "rb.db"))
        db.migrate()
        self.auth = AuthStore(db)
        self.auth.register("planner", "Str0ng-pass-2026")
        self.token = self.auth.login("planner", "Str0ng-pass-2026")

    def _post(self, path, payload):
        return web.handle("POST", path, json.dumps(payload), auth=self.auth,
                          headers={"authorization": f"Bearer {self.token}"})

    def test_rebalance_returns_executable_instructions(self):
        res = self._post("/api/rebalance/plan", {"current": CURRENT, "targets": TARGETS,
                                            "prices": PRICES, "equity": 1_000_000_000})
        self.assertEqual(res.status, 200)
        body = json.loads(res.body)
        self.assertEqual(len(body["instructions"]), 3)
        self.assertTrue(body["drift"]["action_required"])

    def test_rebalance_needs_a_session(self):
        res = web.handle("POST", "/api/rebalance/plan", json.dumps({"targets": TARGETS}),
                         auth=self.auth)
        self.assertEqual(res.status, 401)

    def test_alerts_route_counts_them(self):
        res = self._post("/api/alerts", {"current": CURRENT, "targets": TARGETS})
        self.assertEqual(res.status, 200)
        self.assertGreaterEqual(json.loads(res.body)["count"], 2)


if __name__ == "__main__":
    unittest.main()
