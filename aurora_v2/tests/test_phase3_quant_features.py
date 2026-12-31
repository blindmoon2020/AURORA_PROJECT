import unittest

from aurora.backtest.monte_carlo import run_monte_carlo
from aurora.execution.bridges import OrderRequest, get_bridge


class Phase3QuantFeaturesTests(unittest.TestCase):
    def test_monte_carlo_simulation_returns_valid_metrics(self):
        returns = [0.01, -0.005, 0.008, -0.003, 0.012, -0.007, 0.004]
        res = run_monte_carlo(returns, simulations=200, horizon_steps=30, seed=123)
        self.assertEqual(res.simulations, 200)
        self.assertEqual(res.horizon_steps, 30)
        self.assertLessEqual(res.p05_return, res.median_return)
        self.assertLessEqual(res.median_return, res.p95_return)
        self.assertGreaterEqual(res.worst_drawdown, 0.0)
        self.assertGreaterEqual(res.prob_loss, 0.0)
        self.assertLessEqual(res.prob_loss, 1.0)

    def test_execution_bridges_paper_and_manual_ticket(self):
        for venue, expected_status in [
            ("MT5", "PAPER_ACCEPTED"),
            ("CRYPTO", "PAPER_ACCEPTED"),
            ("TSETMC", "PAPER_ACCEPTED"),
            ("MANUAL", "MANUAL_TICKET"),
        ]:
            bridge = get_bridge(venue)
            rec = bridge.submit(OrderRequest(symbol="AAPL", side="BUY", qty=10))
            self.assertEqual(rec.status, expected_status)
            self.assertTrue(rec.order_id.startswith(venue.lower() + "-"))

    def test_execution_bridge_rejects_invalid_qty(self):
        bridge = get_bridge("TSETMC")
        rec = bridge.submit(OrderRequest(symbol="FOLD", side="BUY", qty=-5))
        self.assertEqual(rec.status, "REJECTED")
