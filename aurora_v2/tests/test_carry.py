import random
import unittest

from aurora.research import carry
from aurora.research.premises import Result


def dates(n):
    return [f"20{20 + i // 252:02d}-{1 + (i % 252) // 21:02d}-{1 + i % 28:02d}" for i in range(n)]


class CarryTests(unittest.TestCase):
    def test_as_of_never_returns_a_future_rate(self):
        pts = [("2024-01-01", 1.0), ("2024-03-01", 2.0)]
        self.assertEqual(carry.as_of(pts, "2024-02-15"), 1.0)
        self.assertEqual(carry.as_of(pts, "2024-03-01"), 2.0)
        self.assertIsNone(carry.as_of(pts, "2023-12-31"))

    def test_an_unknown_rate_holds_the_position_and_is_not_zero(self):
        d = dates(400)
        closes = [100.0 + i * 0.01 for i in range(400)]
        res = carry.evaluate_carry(closes, d, [], [])
        self.assertEqual(res.trades, 0)
        self.assertEqual(res.note, "")

    def test_a_deadband_differential_does_not_trade(self):
        d = dates(400)
        closes = [100.0 + i * 0.01 for i in range(400)]
        flat = [(x, 1.0) for x in d]
        res = carry.evaluate_carry(closes, d, flat, flat)
        self.assertEqual(res.trades, 0)

    def test_short_series_is_refused_not_scored(self):
        res = carry.evaluate_carry([1.0, 2.0], ["2024-01-01", "2024-01-02"], [], [])
        self.assertEqual(res.trades, 0)
        self.assertIn("کافی نیست", res.note)

    def test_a_supported_pair_without_a_key_reports_needs_data(self):
        import os
        saved = os.environ.pop("FRED_API_KEY", None)
        try:
            res = carry.live_pair("EURUSD=X", [1.0] * 300, dates(300))
            self.assertTrue(res.note.startswith("needs_data"))
        finally:
            if saved:
                os.environ["FRED_API_KEY"] = saved

    def test_an_unsupported_pair_is_named(self):
        res = carry.live_pair("XYZABC=X", [1.0] * 300, dates(300))
        self.assertIn("پشتیبانی نمی‌شود", res.note)

    def test_result_is_a_result(self):
        d = dates(400)
        closes = [100.0 * (1.0004 ** i) for i in range(400)]
        high = [(x, 5.0) for x in d]
        low = [(x, 0.0) for x in d]
        res = carry.evaluate_carry(closes, d, high, low)
        self.assertIsInstance(res, Result)
        self.assertGreater(res.pf, 1.0)
