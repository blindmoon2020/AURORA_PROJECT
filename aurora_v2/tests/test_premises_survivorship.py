import csv
import json
import random
import tempfile
import unittest
from pathlib import Path

from aurora.data import survivorship as sv
from aurora.research import premises as pm


def walk(n, drift, vol, seed):
    rnd, price, out = random.Random(seed), 100.0, []
    for _ in range(n):
        price *= 1 + drift + rnd.gauss(0, vol)
        out.append(price)
    return out


class PremiseTests(unittest.TestCase):
    def test_the_catalogue_says_which_premises_need_which_data(self):
        by_key = {p.key: p for p in pm.PREMISES}
        self.assertEqual(by_key["tsmom"].needs, ())
        self.assertEqual(by_key["carry"].needs, ("rates_daily",))
        self.assertFalse(pm.available(by_key["value"], []))
        self.assertTrue(pm.available(by_key["value"], ["fundamentals"]))

    def test_tsmom_holds_only_above_its_own_lookback_level(self):
        pos = pm.tsmom_positions([10, 11, 12, 9, 9.5], 2)
        self.assertEqual(pos[:2], [0.0, 0.0])
        self.assertEqual(pos[2], 1.0)     # 12 > 10
        self.assertEqual(pos[3], 0.0)     # 9 < 11

    def test_a_planted_trend_is_found_and_noise_is_not(self):
        trend = pm.evaluate_tsmom(walk(2000, 0.0015, 0.008, 5), 126)
        noise = pm.evaluate_tsmom(walk(2000, 0.0, 0.008, 5), 126)
        self.assertGreater(trend.pf, 1.3)
        self.assertGreater(trend.t, 3.0)
        self.assertLess(noise.t, 2.0)

    def test_deflation_uses_other_configurations_not_the_judged_one(self):
        closes = walk(2000, 0.0015, 0.008, 5)
        trials = [pm.evaluate_tsmom(closes, lb, trial_srs=[0.0]).sharpe
                  for lb in (63, 126, 252)]
        honest = pm.evaluate_tsmom(closes, 126, trial_srs=trials).dsr
        lazy = pm.evaluate_tsmom(closes, 126, trial_srs=[0.0]).dsr
        self.assertGreater(honest, 0.9)
        self.assertLessEqual(lazy, 1.0)

    def test_costs_reduce_the_result(self):
        closes = walk(1500, 0.001, 0.01, 3)
        cheap = pm.evaluate_tsmom(closes, 63, cost_bps=0.0)
        dear = pm.evaluate_tsmom(closes, 63, cost_bps=40.0)
        self.assertLess(dear.expectancy, cheap.expectancy)


class SurvivorshipTests(unittest.TestCase):
    def _panel(self, rows):
        d = Path(tempfile.mkdtemp())
        for name, delisted in rows:
            with (d / f"{name}.csv").open("w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["date", "close", "delisted_on"])
                w.writerow(["2018-01-02", "10", delisted])
                w.writerow(["2019-01-02", "11", delisted])
        return d

    def test_a_panel_without_dead_companies_is_rejected(self):
        report = sv.audit(self._panel([("AAA", ""), ("BBB", "")]))
        self.assertFalse(report.survivorship_free)
        self.assertTrue(any("سوگیری بقا" in p for p in report.problems))

    def test_a_panel_with_a_delisted_company_passes(self):
        report = sv.audit(self._panel([("AAA", ""), ("BBB", "2019-06-30")]))
        self.assertTrue(report.survivorship_free)
        self.assertEqual(report.delisted, 1)

    def test_loading_refuses_a_biased_panel(self):
        with self.assertRaises(ValueError):
            sv.load_panel(self._panel([("AAA", "")]))

    def test_missing_columns_are_reported_not_ignored(self):
        d = Path(tempfile.mkdtemp())
        (d / "AAA.csv").write_text("date,px\n2019-01-02,10\n", encoding="utf-8")
        report = sv.audit(d)
        self.assertTrue(any("ستون‌های غایب" in p for p in report.problems))

    def test_an_empty_folder_is_not_silently_free(self):
        report = sv.audit(tempfile.mkdtemp())
        self.assertFalse(report.survivorship_free)


if __name__ == "__main__":
    unittest.main()
