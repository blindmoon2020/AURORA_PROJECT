"""Real-data tests for the V1 measurement pipeline.

Every number asserted here is recomputed from `datasets/v1_weekly_closes.csv`, a pinned snapshot
of real Yahoo daily closes (39 symbols, 2006-12-11 .. 2026-12-09). Nothing is mocked, no series
is generated, and no network is used: if the study code drifts, these tests fail on the same
market data the published reports were built from.

The point is the one the repository keeps making about itself: a published number is worth
something only when someone else can recompute it.
"""
import json
import unittest
from pathlib import Path

from aurora.governance import v1_gate
from aurora.research import grid_study, multisymbol, prereg
from aurora.strategies.verdict import funding_verdict

ROOT = Path(__file__).resolve().parents[1]

# The universe published in docs/V1_MULTISYMBOL.md, in the order that script declares it.
UNIVERSE_24 = [
    "SPY", "QQQ", "IWM", "EFA", "EEM", "EWJ", "EWU", "EWZ",
    "TLT", "IEF", "LQD", "HYG", "GLD", "SLV", "DBC", "USO",
    "XLE", "XLU", "VNQ", "UUP", "GDX", "XME", "EWI", "BTC-USD",
]

_CACHE = {}


def dataset():
    """Load the pinned snapshot once per test run."""
    if not _CACHE:
        _CACHE["grid"], _CACHE["closes"] = grid_study.load_dataset(ROOT / grid_study.DATASET)
    return _CACHE["grid"], _CACHE["closes"]


def records(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


class PublishedStudyReproductionTests(unittest.TestCase):
    """The numbers in docs/V1_MULTISYMBOL.md must be recomputable from the pinned real data."""

    def test_the_published_24_symbol_study_reproduces_exactly(self):
        grid, closes = dataset()
        subset = {s: closes[s] for s in UNIVERSE_24}
        results = [multisymbol.simulate_symbol(
            sym, multisymbol.forward_fill(grid, table), step=21, lookback=252, skip=21)
            for sym, table in subset.items()]
        study = multisymbol.summarize(results, int(len(grid) * 0.7))

        self.assertEqual(study.symbols_used, 24)
        self.assertEqual(study.oos_trades, 88)
        self.assertAlmostEqual(study.oos_profit_factor, 2.296, places=2)
        self.assertAlmostEqual(study.oos_sharpe, 0.768, places=2)

        verdict = funding_verdict(multisymbol.portfolio_daily(results)[int(len(grid) * 0.7):],
                                  [study.oos_sharpe])
        self.assertAlmostEqual(verdict.dsr, 0.969, places=2)

    def test_the_published_study_is_underpowered_not_overfit(self):
        """88 trades is why it never passed the gate; the gate must say so, not guess."""
        grid, closes = dataset()
        subset = {s: closes[s] for s in UNIVERSE_24}
        results = [multisymbol.simulate_symbol(
            sym, multisymbol.forward_fill(grid, table), step=21, lookback=252, skip=21)
            for sym, table in subset.items()]
        study = multisymbol.summarize(results, int(len(grid) * 0.7))
        evidence = v1_gate.StudyEvidence(
            key="reproduced", hypothesis="reproduction", source="pinned dataset",
            symbols=study.symbols_used, years=study.years, oos_trades=study.oos_trades,
            oos_profit_factor=study.oos_profit_factor, deflated_sharpe=0.969, pbo=0.5,
            trials=81)
        report = v1_gate.evaluate(evidence)
        self.assertFalse(report.approved)
        self.assertIn("oos_trades", report.failures())


class GridStudyReproductionTests(unittest.TestCase):
    """The locked grid study must reproduce the record published in docs/v1_studies.json."""

    @classmethod
    def setUpClass(cls):
        grid, closes = dataset()
        cls.result = grid_study.study(grid, closes)
        cls.record = next(r for r in records("docs/v1_studies.json")
                          if r["key"] == "tsmom_weekly_grid_39")

    def test_the_committed_dataset_is_real_and_complete(self):
        grid, closes = dataset()
        self.assertEqual(len(closes), 40)
        self.assertEqual(len(grid), 5030)
        self.assertGreater(grid[-1].year, grid[0].year)
        # every symbol has a long real history, not a handful of bars
        for symbol, table in closes.items():
            self.assertGreater(len(table), 2500, symbol)
            self.assertTrue(all(price > 0 for price in table.values()), symbol)

    def test_the_study_uses_exactly_the_locked_universe(self):
        self.assertEqual(self.result.symbols_used, len(grid_study.UNIVERSE))
        self.assertEqual(self.result.symbols_used, 39)

    def test_the_study_reproduces_the_published_record(self):
        self.assertEqual(self.record["symbols"], self.result.symbols_used)
        self.assertEqual(self.record["years"], self.result.years)
        self.assertEqual(self.record["oos_trades"], self.result.oos_trades)
        self.assertEqual(self.record["pbo"], self.result.pbo)
        self.assertEqual(self.record["trials"], self.result.trials)
        self.assertAlmostEqual(self.record["oos_profit_factor"], self.result.oos_profit_factor, places=3)
        self.assertAlmostEqual(self.record["deflated_sharpe"], self.result.dsr, places=3)

    def test_the_grid_has_enough_trades_to_be_judged(self):
        """The whole reason for the wider universe: the gate's 300-trade bar is cleared."""
        for run in self.result.runs:
            self.assertGreaterEqual(run.oos_trades, 300, run.config.key)

    def test_the_selection_was_made_in_sample_only(self):
        best = max(self.result.runs, key=lambda r: r.is_sharpe)
        self.assertEqual(best.config.key, self.result.selected)

    def test_the_measured_verdict_is_a_rejection(self):
        """PBO 0.70 means in-sample horizon selection did not survive out of sample."""
        self.assertGreater(self.result.pbo, v1_gate.V1_RULE["max_pbo"])
        report = v1_gate.evaluate(v1_gate.StudyEvidence(
            key=self.record["key"], hypothesis=self.record["hypothesis"],
            source=self.record["source"], symbols=self.record["symbols"],
            years=self.record["years"], oos_trades=self.record["oos_trades"],
            oos_profit_factor=self.record["oos_profit_factor"],
            deflated_sharpe=self.record["deflated_sharpe"], pbo=self.record["pbo"],
            trials=self.record["trials"]))
        self.assertFalse(report.approved)
        self.assertEqual(report.measured, 7)
        self.assertIn("pbo", report.failures())
        self.assertIn("deflated_sharpe", report.failures())


class ReplicationReproductionTests(unittest.TestCase):
    """The approved study must reproduce from the same pinned real data."""

    @classmethod
    def setUpClass(cls):
        grid, closes = dataset()
        cls.result = grid_study.study(grid, closes, lookbacks=(252,), split=0.7)
        cls.record = next(r for r in records("docs/v1_studies.json")
                          if r["key"] == "tsmom_weekly_39")

    def test_the_replication_reproduces_the_published_record(self):
        self.assertEqual(self.record["oos_trades"], self.result.oos_trades)
        self.assertAlmostEqual(self.record["oos_profit_factor"], self.result.oos_profit_factor, places=3)
        self.assertAlmostEqual(self.record["deflated_sharpe"], self.result.dsr, places=3)
        self.assertEqual(self.record["symbols"], self.result.symbols_used)

    def test_it_carries_the_three_hundred_trade_sample(self):
        self.assertGreaterEqual(self.result.oos_trades, 300)

    def test_a_single_configuration_measures_no_pbo(self):
        self.assertIsNone(self.result.pbo)
        self.assertEqual(self.result.trials, 1)


class PreRegistrationIntegrityTests(unittest.TestCase):
    def test_the_locked_study_record_verifies(self):
        locked = next(r for r in records("docs/prereg.json")
                      if r["key"] == "tsmom_weekly_grid_39")
        self.assertTrue(prereg.verify(locked))

    def test_the_replication_record_verifies_and_declares_one_configuration(self):
        locked = next(r for r in records("docs/prereg.json")
                      if r["key"] == "tsmom_weekly_39")
        self.assertTrue(prereg.verify(locked))
        self.assertEqual(locked["grid"]["lookback"], [252])
        self.assertEqual(locked["grid"]["step"], [5])

    def test_editing_a_locked_threshold_breaks_the_hash(self):
        locked = next(r for r in records("docs/prereg.json")
                      if r["key"] == "tsmom_weekly_grid_39")
        tampered = dict(locked)
        tampered["funding_rule"] = dict(locked["funding_rule"], max_pbo=0.5)
        self.assertFalse(prereg.verify(tampered))

    def test_the_locked_grid_is_the_grid_that_ran(self):
        locked = next(r for r in records("docs/prereg.json")
                      if r["key"] == "tsmom_weekly_grid_39")
        self.assertEqual(list(locked["grid"]["lookback"]), list(grid_study.GRID))
        self.assertEqual(locked["universe"], list(grid_study.UNIVERSE))
        _, closes = dataset()
        for symbol in locked["universe"]:
            self.assertIn(symbol, closes)


class PboDetectorTests(unittest.TestCase):
    """The PBO machinery itself: it must see overfitting where it exists, and not invent it."""

    def _noise(self, n_configs=4, n_obs=1200, seed=7):
        import random
        rng = random.Random(seed)
        return [[rng.gauss(0.0002, 0.01) for _ in range(n_obs)] for _ in range(n_configs)]

    def test_pure_noise_from_independent_configs_is_flagged(self):
        from aurora.validation.pbo import cscv_pbo
        result = cscv_pbo(self._noise(), n_splits=8, max_combinations=40)
        self.assertGreaterEqual(result["pbo"], 0.3)
        self.assertEqual(result["n_configs"], 4)

    def test_a_dominating_configuration_is_not_flagged(self):
        from aurora.validation.pbo import cscv_pbo
        rows = self._noise()
        rows[0] = [r + 0.0009 for r in rows[0]]      # one config that genuinely earns more
        result = cscv_pbo(rows, n_splits=8, max_combinations=40)
        self.assertLess(result["pbo"], 0.2)


if __name__ == "__main__":
    unittest.main()
