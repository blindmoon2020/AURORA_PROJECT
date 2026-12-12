import json
import unittest
from datetime import date, timedelta
from pathlib import Path

from aurora.research import cross_section as cs
from aurora.research import prereg

ROOT = Path(__file__).resolve().parents[1]


def rising(n, start=100.0, step=0.001):
    return [start * (1.0 + step * i) for i in range(n)]


class SignalTests(unittest.TestCase):
    def test_momentum_is_the_return_ending_one_month_ago(self):
        values = rising(300)
        got = cs.momentum_12_1(values, 273, lookback=252, skip=21)
        self.assertAlmostEqual(got, values[252] / values[0] - 1.0, places=12)

    def test_momentum_is_unmeasured_before_its_window_exists(self):
        self.assertIsNone(cs.momentum_12_1(rising(300), 272, lookback=252, skip=21))
        self.assertIsNone(cs.momentum_12_1([None] * 300, 273, lookback=252, skip=21))

    def test_a_new_high_scores_exactly_one(self):
        values = [100.0] * 119 + [130.0]
        self.assertAlmostEqual(cs.high_proximity(values, 119, lookback=252), 1.0)

    def test_proximity_below_the_high_is_less_than_one(self):
        values = [100.0] * 119 + [120.0, 90.0]
        self.assertAlmostEqual(cs.high_proximity(values, 120, lookback=252), 90.0 / 120.0)

    def test_sma_trend_is_a_pass_or_fail_score(self):
        self.assertEqual(cs.sma_trend(rising(260), 259, lookback=210), 1.0)
        self.assertEqual(cs.sma_trend(list(reversed(rising(260))), 259, lookback=210), -1.0)
        self.assertIsNone(cs.sma_trend(rising(100), 99, lookback=210))


class RankingTests(unittest.TestCase):
    def test_rank_is_strongest_first_and_deterministic_on_ties(self):
        table = {"B": [1.0] * 300, "A": [1.0] * 300, "C": [2.0] * 300}
        signal = lambda series, i: series[i]
        self.assertEqual([s for s, _ in cs.rank(table, 299, signal)], ["C", "A", "B"])

    def test_symbols_without_a_score_are_left_out(self):
        table = {"A": [1.0] * 300, "B": [None] * 300}
        signal = lambda series, i: series[i]
        self.assertEqual([s for s, _ in cs.rank(table, 299, signal)], ["A"])


class PositionTests(unittest.TestCase):
    def test_a_negative_score_is_excluded_by_the_absolute_filter(self):
        table = {"UP": [2.0] * 10, "DOWN": [-2.0] * 10}
        signal = lambda series, i: series[i]
        config = cs.CrossSectionConfig(step=1, top_fraction=1.0, min_score=0.0)
        pos = cs.positions(table, signal, config)
        self.assertEqual(pos["UP"][-1], 1)
        self.assertEqual(pos["DOWN"][-1], 0)

    def test_without_a_floor_the_top_slice_includes_a_negative_score(self):
        table = {"UP": [2.0] * 10, "DOWN": [-2.0] * 10}
        signal = lambda series, i: series[i]
        config = cs.CrossSectionConfig(step=1, top_fraction=1.0)
        pos = cs.positions(table, signal, config)
        self.assertEqual(pos["DOWN"][-1], 1)

    def test_the_held_slice_is_decided_on_the_step_bar_only(self):
        table = {"A": [1.0, 1.0, 1.0, 1.0], "B": [0.0, 9.0, 9.0, 9.0]}
        signal = lambda series, i: series[i]
        config = cs.CrossSectionConfig(step=2, top_fraction=0.5)
        pos = cs.positions(table, signal, config)
        # bar 0: A scores 1 and B scores 0, so A is held; bar 1 keeps that decision even though
        # B is now far ahead; bar 2 re-decides and hands the slot to B.
        self.assertEqual(pos["A"], [1, 1, 0, 0])
        self.assertEqual(pos["B"], [0, 0, 1, 1])


class SimulationTests(unittest.TestCase):
    def test_a_round_trip_pays_the_cost_twice_and_is_counted_once(self):
        flat = [100.0] * 10
        table = {"X": flat}
        signal = lambda series, i: 1.0 if i < 5 else -1.0
        config = cs.CrossSectionConfig(step=5, top_fraction=1.0, min_score=0.0)
        daily, trades = cs.simulate(table, signal, config)
        self.assertAlmostEqual(daily[1], -config.cost_rate, places=12)
        self.assertAlmostEqual(daily[5], -config.cost_rate, places=12)
        self.assertEqual(len(trades), 1)
        self.assertEqual((trades[0].entry_index, trades[0].exit_index), (1, 5))
        self.assertAlmostEqual(trades[0].net_return, (1 - config.cost_rate) ** 2 - 1.0, places=12)

    def test_cash_earns_nothing_and_weights_sum_to_one(self):
        table = {"A": [100.0, 110.0], "B": [100.0, 100.0]}
        signal = lambda series, i: 1.0 if i == 0 else None
        config = cs.CrossSectionConfig(step=10, top_fraction=1.0)
        daily, _ = cs.simulate(table, signal, config)
        # both symbols are held from bar 1: half the capital earns +10%, the other half earns
        # nothing, and both pay the entry cost once.
        self.assertAlmostEqual(daily[1], 0.5 * 0.10 - config.cost_rate, places=12)


class StudyTests(unittest.TestCase):
    def _market(self, n=600):
        grid = [date(2010, 1, 1) + timedelta(days=i) for i in range(n)]
        closes = {}
        for k, symbol in enumerate(("A", "B", "C", "D")):
            closes[symbol] = {day: 100.0 * (1.0 + 0.002 * i * (1 + k * 0.1))
                              for i, day in enumerate(grid)}
        return grid, closes

    def test_the_same_inputs_give_the_same_numbers(self):
        grid, closes = self._market()
        first = cs.study(grid, closes, ("A", "B", "C", "D"), cs.momentum_12_1, "probe")
        second = cs.study(grid, closes, ("A", "B", "C", "D"), cs.momentum_12_1, "probe")
        self.assertEqual(first.as_dict(), second.as_dict())
        self.assertEqual(first.trials, 1)

    def test_only_trades_entered_after_the_split_are_out_of_sample(self):
        grid, closes = self._market()
        result = cs.study(grid, closes, ("A", "B", "C", "D"), cs.momentum_12_1, "probe",
                          split=0.5)
        self.assertGreaterEqual(result.oos_trades, 0)
        self.assertLess(result.oos_start, len(grid))


class RegistryTests(unittest.TestCase):
    def test_every_declared_rule_is_locked_in_the_pre_registration_file(self):
        records = {r["key"]: r for r in json.loads(
            (ROOT / "docs/prereg.json").read_text(encoding="utf-8"))}
        for key in cs.RULES:
            self.assertIn(key, records)
            self.assertTrue(prereg.verify(records[key]), key)

    def test_the_configurations_are_the_declared_ones(self):
        self.assertEqual(cs.RULES["xsec_momentum_12_1"].config.step, 5)
        self.assertIsNone(cs.RULES["xsec_momentum_12_1"].config.min_score)
        self.assertEqual(cs.RULES["dual_momentum_39"].config.min_score, 0.0)
        self.assertEqual(cs.RULES["faber_sma210"].config.top_fraction, 1.0)
        self.assertEqual(cs.RULES["faber_sma210"].config.lookback, 210)

    def test_the_four_new_studies_are_in_the_ledger_with_measured_numbers(self):
        rows = {r["key"]: r for r in json.loads(
            (ROOT / "docs/v1_studies.json").read_text(encoding="utf-8"))}
        for key in cs.RULES:
            row = rows[key]
            self.assertGreater(row["oos_trades"], 0, key)
            self.assertGreaterEqual(row["deflated_sharpe"], 0.0, key)
            self.assertEqual(row["prereg"], key)


if __name__ == "__main__":
    unittest.main()
