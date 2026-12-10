import unittest

from aurora.research import multisymbol as ms


def trend(reverse_at: int, up: float = 0.001, down: float = -0.002, length: int = 900):
    values, price = [], 100.0
    for i in range(length):
        price *= 1.0 + (up if i < reverse_at else down)
        values.append(price)
    return values


class MultiSymbolTests(unittest.TestCase):
    def test_forward_fill_carries_the_last_known_price(self):
        filled = ms.forward_fill([1, 2, 3], {1: 10.0, 3: 12.0})
        self.assertEqual(filled, [10.0, 10.0, 12.0])

    def test_a_flat_series_never_goes_long(self):
        result = ms.simulate_symbol("X", [100.0] * 400)
        self.assertEqual(result.trades, [])
        self.assertEqual(ms.profit_factor([]), 0.0)

    def test_a_reversal_produces_a_completed_round_trip(self):
        result = ms.simulate_symbol("X", trend(reverse_at=600))
        self.assertGreaterEqual(len(result.trades), 1)
        self.assertTrue(all(t.exit_index > t.entry_index for t in result.trades))

    def test_profit_factor_sums_gains_over_losses(self):
        trades = [ms.Trade("X", 0, 1, 2.0), ms.Trade("X", 2, 3, -1.0)]
        self.assertAlmostEqual(ms.profit_factor(trades), 2.0)
        self.assertEqual(ms.profit_factor([ms.Trade("X", 0, 1, 1.0)]), float("inf"))

    def test_cost_is_charged_on_every_position_change(self):
        values = trend(reverse_at=600)
        free = ms.simulate_symbol("X", values, cost_rate=0.0)
        paid = ms.simulate_symbol("X", values, cost_rate=0.01)
        self.assertLess(sum(paid.daily_net), sum(free.daily_net))

    def test_trades_after_drops_round_trips_entered_before_the_boundary(self):
        result = ms.simulate_symbol("X", trend(reverse_at=600))
        self.assertEqual(ms.trades_after([result], start_index=10_000), [])
        self.assertEqual(ms.trades_after([result], start_index=0), result.trades)

    def test_summarize_reports_symbols_and_years(self):
        results = [ms.simulate_symbol(s, trend(reverse_at=600)) for s in ("A", "B")]
        study = ms.summarize(results, oos_start=200)
        self.assertEqual(study.symbols_used, 2)
        self.assertAlmostEqual(study.years, round(899 / 252, 1))
        self.assertEqual(study.trials, 1)


if __name__ == "__main__":
    unittest.main()
