import json
import os
import tempfile
import unittest
from pathlib import Path

from aurora.data.db import Database
from aurora.reports import client_report, venue_fees
from aurora.risk import report as risk_report
from aurora.saas.auth_store import AuthStore
from aurora.web import app as web

ALLOC = [{"symbol": "VT", "venue": "XNYS", "weight": 0.40},
         {"symbol": "GLD", "venue": "XNYS", "weight": 0.15},
         {"symbol": "فولاد", "venue": "TSE-IR", "weight": 0.20},
         {"symbol": "نقد", "venue": "FX", "weight": 0.25}]


class VenueFeeTests(unittest.TestCase):
    def test_every_venue_reports_a_positive_round_trip(self):
        for row in venue_fees.table():
            self.assertGreater(row["round_trip_bps"], 0)

    def test_nothing_is_claimed_as_verified_without_a_broker_confirmation(self):
        rows = venue_fees.table()
        self.assertTrue(any(not r["verified"] for r in rows))
        self.assertTrue(all(r["status"] in ("تأییدشده", "تأییدنشده") for r in rows))

    def test_london_costs_more_than_new_york_because_of_stamp_duty(self):
        self.assertGreater(venue_fees.VENUES["XLON"].round_trip_bps(),
                           venue_fees.VENUES["XNYS"].round_trip_bps())

    def test_an_allocation_cost_is_the_weighted_sum_not_a_flat_default(self):
        out = venue_fees.allocation_cost(ALLOC, 1_000_000_000.0)
        self.assertAlmostEqual(sum(l["cost"] for l in out["lines"]), out["total_cost"], places=2)
        self.assertGreater(out["weighted_bps"], 0)

    def test_an_unknown_venue_is_flagged_rather_than_costed_at_zero(self):
        out = venue_fees.allocation_cost([{"symbol": "X", "venue": "ZZZ", "weight": 0.1}], 1e6)
        self.assertIsNone(out["lines"][0]["cost"])
        self.assertIn("problem", out["lines"][0])


class ReportHtmlTests(unittest.TestCase):
    def test_the_report_names_every_line_and_carries_the_revision(self):
        doc = client_report.render_html("آزمون", "IRR", 1e9, ALLOC, None, "۱۴ آذر ۱۴۰۵")
        for symbol in ("VT", "GLD", "فولاد", "نقد"):
            self.assertIn(symbol, doc)
        self.assertIn(f"ویرایش گزارش: {client_report.REVISION}", doc)

    def test_the_disclaimer_says_the_edge_is_unproven(self):
        doc = client_report.render_html("آزمون", "IRR", 1e9, ALLOC)
        self.assertIn("اثبات‌نشده", doc)
        self.assertIn("نه وعده بازده", doc)

    def test_a_risk_block_appears_only_when_risk_is_supplied(self):
        risk = risk_report.build({"VT": 0.4, "GLD": 0.15, "فولاد": 0.2, "نقد": 0.25})
        with_risk = client_report.render_html("آزمون", "IRR", 1e9, ALLOC, risk)
        without = client_report.render_html("آزمون", "IRR", 1e9, ALLOC, None)
        self.assertIn("VaR ۹۵٪", with_risk)
        self.assertNotIn("VaR ۹۵٪", without)


class ReportPdfTests(unittest.TestCase):
    def test_the_pdf_is_real_and_keeps_the_persian_text(self):
        if client_report.find_chrome() is None:
            self.skipTest("Chrome is required to print Persian to PDF")
        doc = client_report.render_html("آزمون", "IRR", 1e9, ALLOC)
        out = Path(tempfile.mkdtemp()) / "r.pdf"
        result = client_report.to_pdf(doc, str(out))
        self.assertGreater(result["bytes"], 10_000)
        self.assertTrue(out.read_bytes().startswith(b"%PDF"))

    def test_a_missing_chrome_is_a_clear_error_not_a_silent_html(self):
        saved = client_report.CHROME_CANDIDATES
        client_report.CHROME_CANDIDATES = ("definitely-not-installed",)
        try:
            with self.assertRaises(RuntimeError) as ctx:
                client_report.to_pdf("<html></html>", str(Path(tempfile.mkdtemp()) / "x.pdf"))
            self.assertIn("Chrome", str(ctx.exception))
        finally:
            client_report.CHROME_CANDIDATES = saved


class ReportRouteTests(unittest.TestCase):
    def setUp(self):
        db = Database(os.path.join(tempfile.mkdtemp(), "rep.db"))
        db.migrate()
        self.auth = AuthStore(db)
        self.auth.register("reporter", "Str0ng-pass-2026")
        self.token = self.auth.login("reporter", "Str0ng-pass-2026")

    def test_report_requires_a_session(self):
        self.assertEqual(web.handle("POST", "/api/report", "{}", auth=self.auth).status, 401)

    def test_report_returns_branded_html(self):
        body = json.dumps({"client": "آزمون", "currency": "IRR", "capital": 1e9,
                           "allocations": ALLOC, "date_fa": "۱۴ آذر ۱۴۰۵"})
        res = web.handle("POST", "/api/report", body, auth=self.auth,
                         headers={"authorization": f"Bearer {self.token}"})
        self.assertEqual(res.status, 200)
        self.assertIn("AUR", res.body)
        self.assertIn("تخصیص پیشنهادی", res.body)

    def test_an_empty_allocation_is_a_400(self):
        res = web.handle("POST", "/api/report", json.dumps({"allocations": []}), auth=self.auth,
                         headers={"authorization": f"Bearer {self.token}"})
        self.assertEqual(res.status, 400)


if __name__ == "__main__":
    unittest.main()
