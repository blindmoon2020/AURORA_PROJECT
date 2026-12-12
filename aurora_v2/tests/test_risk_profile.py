"""The suitability instrument: a level a client can check, and a report that cannot drift.

The risk level is a presentation of the same score the segment comes from, so the tests pin
the cut points on both sides of every boundary. The document test is the same rule the other
generated reports follow: the committed file must equal what the script produces now.
"""
import unittest
from pathlib import Path

from aurora.advice import psy_life_items as life
from aurora.advice import psychometrics as psy
from scripts import risk_profile


class RiskLevelTests(unittest.TestCase):
    def test_the_cut_points_are_fixed_on_both_sides(self):
        expected = [(0, 1), (14.9, 1), (15, 2), (29.9, 2), (30, 3), (44.9, 3), (45, 4),
                    (59.9, 4), (60, 5), (74.9, 5), (75, 6), (89.9, 6), (90, 7), (100, 7)]
        for score, level in expected:
            self.assertEqual(psy.level_for(score), level, f"score {score}")

    def test_the_level_never_falls_as_the_score_rises(self):
        levels = [psy.level_for(score) for score in range(0, 101)]
        self.assertEqual(levels, sorted(levels))
        self.assertEqual(set(levels), {1, 2, 3, 4, 5, 6, 7})

    def test_every_level_has_a_label(self):
        for number, _lower, label in psy.RISK_LEVELS:
            self.assertEqual(psy.level_label(number), label)

    def test_a_scored_client_carries_its_level(self):
        answers = {"q1": 1, "q2": 1, "q3": 2, "q4": 2, "q5": 2, "q6": 2}
        profile = psy.assess(answers)
        self.assertEqual(profile.risk_level, psy.level_for(profile.overall))
        self.assertEqual(profile.risk_level_label, psy.level_label(profile.risk_level))

    def test_the_http_assessment_exposes_the_level(self):
        from aurora.web import onboarding_api as api
        out = api.assess({"answers": {"q1": 1, "q2": 1, "q3": 2}})
        self.assertIn("risk_level", out)
        self.assertIn("risk_level_label", out)
        self.assertTrue(1 <= out["risk_level"] <= 7)


class ReportTests(unittest.TestCase):
    def test_the_report_is_deterministic(self):
        self.assertEqual(risk_profile.build_report(), risk_profile.build_report())

    def test_the_report_counts_the_real_instrument(self):
        text = risk_profile.build_report()
        self.assertIn(f"پرسش‌ها: **{len(psy.ITEMS) + len(life.LIFE_ITEMS)}**", text)
        for seg in psy.SEGMENTS:
            self.assertIn(seg.key, text)
        for number, _lower, _label in psy.RISK_LEVELS:
            self.assertIn(f"| {number} |", text)

    def test_the_committed_document_matches_the_code(self):
        committed = Path("docs/RISK_PROFILE.md")
        self.assertTrue(committed.exists(), "docs/RISK_PROFILE.md is missing; run the script")
        self.assertEqual(committed.read_text(encoding="utf-8"), risk_profile.build_report())


if __name__ == "__main__":
    unittest.main()
