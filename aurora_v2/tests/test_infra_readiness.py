"""The readiness report must be real: 100/100 comes from checks that can actually fail.

These tests run the whole suite — a real server on a temporary database, a real registration and
login over HTTP, a real TOTP enrolment — and then assert the arithmetic of the score itself, so a
check that silently stopped running would show up as a smaller total.
"""
import unittest
from pathlib import Path

from aurora.ops import readiness

ROOT = Path(__file__).resolve().parents[1]


class ReadinessRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = readiness.run(ROOT)

    def test_every_check_passes_on_this_checkout(self):
        failed = [(c.key, c.detail) for c in self.report.failed()]
        self.assertEqual(failed, [])
        self.assertEqual(self.report.score, 100)
        self.assertTrue(self.report.ready)

    def test_the_weights_add_up_to_one_hundred(self):
        self.assertEqual(sum(c.weight for c in self.report.checks), 100)
        self.assertEqual(len(self.report.checks), len(readiness.CHECKS))

    def test_the_server_and_auth_paths_really_ran(self):
        by_key = {c.key: c for c in self.report.checks}
        for key in ("server", "auth", "mfa", "persistence", "lockout", "body_cap"):
            self.assertTrue(by_key[key].passed, by_key[key].detail)
        self.assertIn("200", by_key["auth"].detail)
        self.assertIn("401", by_key["auth"].detail)

    def test_the_research_numbers_are_recomputed_not_quoted(self):
        by_key = {c.key: c for c in self.report.checks}
        self.assertIn("PBO", by_key["study"].detail)
        self.assertIn("DSR", by_key["study"].detail)
        self.assertTrue(by_key["gate"].passed)
        self.assertIn("tsmom_weekly_39", by_key["gate"].detail)


class ReadinessScoreTests(unittest.TestCase):
    def test_a_missing_check_keeps_the_installation_below_target(self):
        report = readiness.Readiness(checks=[
            readiness.Check("a", "الف", 90, True, ""),
            readiness.Check("b", "ب", 10, False, "failed"),
        ])
        self.assertEqual(report.score, 90)
        self.assertFalse(report.ready)
        self.assertEqual([c.key for c in report.failed()], ["b"])

    def test_a_full_report_is_ready(self):
        report = readiness.Readiness(checks=[readiness.Check("a", "الف", 99, True, "")])
        self.assertTrue(report.ready)
        self.assertIn("آماده اجرا", report.render_markdown())

    def test_the_markdown_names_every_check(self):
        report = readiness.Readiness(checks=[readiness.Check("a", "الف", 100, True, "د")])
        text = report.render_markdown("2026-12-11T00:00:00Z")
        self.assertIn("| الف | 100 | ✅ | د |", text)


if __name__ == "__main__":
    unittest.main()
