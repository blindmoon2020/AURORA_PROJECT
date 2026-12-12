import json
import pathlib
import random
import subprocess
import unittest

from aurora.research import edge_search as es
from aurora.research import prereg as pr


def walk(n: int, drift: float = 0.0, vol: float = 0.008, seed: int = 7):
    rnd = random.Random(seed)
    price = 100.0
    out = []
    for _ in range(n):
        price *= 1 + drift + rnd.gauss(0, vol)
        out.append(price)
    return out


GRID = {"momentum": [{"n": 20}, {"n": 50}], "breakout": [{"n": 55}],
        "mean_reversion": [{"n": 20}]}


class PreregTests(unittest.TestCase):
    def _record(self):
        return pr.Prereg("momentum_50", "روند ادامه دارد", ["SPY"], "1d",
                         {"n": [20, 50]}, "70/30").lock()

    def test_a_locked_record_verifies(self):
        self.assertTrue(pr.verify(self._record()))

    def test_editing_the_pass_mark_after_the_fact_is_detected(self):
        record = self._record()
        record["funding_rule"]["min_pf"] = 0.5
        self.assertFalse(pr.verify(record))

    def test_weak_metrics_fail_every_clause(self):
        out = pr.verdict({"trades": 10, "pf": 1.0, "dsr": 0.1, "pbo": 0.6})
        self.assertFalse(out["passed"])
        self.assertEqual(len(out["failures"]), 4)

    def test_strong_metrics_pass_alone_but_not_after_many_trials(self):
        good = {"trades": 400, "pf": 1.5, "dsr": 0.97, "pbo": 0.1}
        self.assertTrue(pr.verdict(good)["passed"])
        self.assertFalse(pr.verdict(good, tests_run=12)["passed"])

    def test_store_and_load_roundtrip(self):
        path = "docs/_prereg_test.json"
        pr.store([self._record()], path)
        self.assertTrue(pr.verify(pr.load(path)[0]))
        pathlib.Path(path).unlink()


class EdgeSearchTests(unittest.TestCase):
    def test_a_planted_trend_is_found_out_of_sample(self):
        out = es.search(walk(6000, 0.002), GRID)
        oos = out["out_of_sample"]
        self.assertEqual(out["chosen"]["key"], "momentum")
        self.assertGreaterEqual(oos["trades"], 30)
        self.assertGreater(oos["pf"], 1.3)

    def test_a_random_walk_is_not_sold_as_an_edge(self):
        oos = es.search(walk(6000, 0.0, seed=7), GRID)["out_of_sample"]
        self.assertLess(oos["pf"], 1.3)

    def test_the_number_of_trials_is_reported(self):
        self.assertEqual(es.search(walk(6000), GRID)["trials"], 4)

    def test_thin_samples_are_not_scored(self):
        result = es.evaluate(walk(200), "momentum", {"n": 50})
        self.assertEqual(result.pf, 0.0)
        self.assertEqual(result.p_value, 1.0)


class PortalAndMobileTests(unittest.TestCase):
    def test_portal_carries_the_assets_step_and_the_journal_tab(self):
        from aurora.web import portal
        html = portal.render("fa") + portal.SCRIPT
        self.assertIn("stepBalance", html)
        self.assertIn("/api/balance-sheet", html)
        self.assertIn('href="/journal"', html)
        self.assertIn('id="perm"', html)

    def test_capacitor_shell_is_consistent(self):
        base = pathlib.Path("mobile/capacitor")
        cfg = json.loads((base / "capacitor.config.json").read_text())
        pkg = json.loads((base / "package.json").read_text())
        self.assertEqual(cfg["appId"], "com.aurora.client")
        self.assertFalse(cfg["android"]["allowMixedContent"])
        for dep in ("@capacitor/android", "@capacitor/ios", "@capacitor/core"):
            self.assertIn(dep, pkg["dependencies"])
        self.assertTrue((base / cfg["webDir"] / "index.html").exists())

    def test_the_build_script_copies_the_audited_pages(self):
        subprocess.run(["bash", "scripts/build_mobile.sh"], check=True,
                       capture_output=True)
        www = pathlib.Path("mobile/capacitor/www")
        self.assertEqual(len(list(www.glob("*.html"))), 3)


if __name__ == "__main__":
    unittest.main()
