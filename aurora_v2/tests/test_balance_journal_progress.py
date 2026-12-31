import json
import tempfile
import unittest
from pathlib import Path

from aurora.advice import balance_sheet as bs
from aurora.governance import progress as pr
from aurora.web import journal_page as jp


class BalanceSheetTests(unittest.TestCase):
    def test_without_permission_nothing_is_read_and_the_refusal_is_named(self):
        sheet = bs.investable([bs.Asset("cash", 1e9)], [], 10e6, permission=False)
        self.assertFalse(sheet.permission)
        self.assertEqual(sheet.investable, 0.0)
        self.assertIn("اجازه", sheet.gaps[0])

    def test_property_is_haircut_and_lands_in_the_illiquid_side(self):
        sheet = bs.investable([bs.Asset("property", 1e10, "خانه")], [], 0, True)
        self.assertAlmostEqual(sheet.illiquid, 7e9)
        self.assertAlmostEqual(sheet.rows[0]["haircut"], 0.3)

    def test_needs_and_the_emergency_buffer_reduce_investable_capital(self):
        assets = [bs.Asset("cash", 1e9)]
        needs = [bs.Need("شهریه", 200e6, 200)]
        sheet = bs.investable(assets, needs, monthly_spend=50e6, permission=True)
        self.assertAlmostEqual(sheet.investable, 1e9 - 200e6 - 300e6)
        self.assertFalse(sheet.gaps)

    def test_a_shortfall_is_reported_as_a_gap_not_a_zero(self):
        assets = [bs.Asset("cash", 100e6)]
        needs = [bs.Need("پیش‌پرداخت", 500e6, 90)]
        sheet = bs.investable(assets, needs, 0, True)
        self.assertLess(sheet.investable, 0)
        self.assertTrue(any("کمبود" in g for g in sheet.gaps))

    def test_illiquid_dominance_raises_a_note(self):
        assets = [bs.Asset("cash", 100e6), bs.Asset("property", 5e9)]
        sheet = bs.investable(assets, [], 0, True)
        self.assertTrue(any("غیرنقد" in n for n in sheet.notes))

    def test_no_assets_is_unknown_capital_not_zero_capital(self):
        sheet = bs.investable([], [], 0, True)
        self.assertTrue(sheet.gaps)
        self.assertEqual(sheet.total, 0.0)


class JournalPageTests(unittest.TestCase):
    def _write_book(self, tmp: Path, book: dict) -> None:
        (tmp / "paper_book.json").write_text(json.dumps(book), encoding="utf-8")

    def test_an_unfilled_position_is_never_given_a_profit(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            self._write_book(tmp, {"equity": 1.0, "positions": [
                {"symbol": "BAC", "weight": 0.08, "decided_price": 50.5, "fill_price": None}]})
            html = jp.render("fa", journal_dir=tmp)
            self.assertIn("اجرا نشده", html)
            self.assertNotIn("+", html.split("<tbody>")[1])

    def test_without_history_the_chart_says_so_instead_of_drawing_flat(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            self._write_book(tmp, {"equity": 1.0, "positions": []})
            html = jp.render("en", journal_dir=tmp)
            self.assertIn("No history recorded", html)
            self.assertNotIn("<polyline", html)

    def test_history_draws_a_real_line(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            self._write_book(tmp, {"equity": 1.1, "equity_history": [1.0, 1.05, 1.1],
                                   "positions": []})
            html = jp.render("en", journal_dir=tmp)
            self.assertIn("<polyline", html)

    def test_the_page_loads_nothing_from_the_network(self):
        html = jp.render("fa")
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)


class ProgressTests(unittest.TestCase):
    def test_every_check_names_an_owner_module_that_exists(self):
        for check in pr.checks():
            path = Path(check.owner)
            self.assertTrue(path.exists() or Path(str(path).replace(".py", "")).exists(),
                            f"owner missing: {check.owner}")

    def test_the_unproven_edge_is_reported_as_an_open_blocker(self):
        keys = [b["key"] for b in pr.summary()["blockers"]]
        self.assertIn("edge", keys)

    def test_the_score_matches_the_checks(self):
        data = pr.summary()
        self.assertEqual(data["total"], len(pr.checks()))
        self.assertAlmostEqual(data["score_pct"], round(100 * data["passed"] / data["total"], 1))

    def test_markdown_lists_every_check_by_name(self):
        md = pr.render_markdown()
        for check in pr.checks():
            self.assertIn(check.label, md)

    def test_markdown_states_it_is_not_a_readiness_audit(self):
        md = pr.render_markdown()
        self.assertIn("سنجهٔ آمادگی مهندسی، امنیت یا تولید نیست", md)
        self.assertIn("docs/FULL_AUDIT_2026-12-30.md", md)


if __name__ == "__main__":
    unittest.main()
