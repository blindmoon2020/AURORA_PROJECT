import unittest

from aurora.analysis.ai_router import AITaskRequest, route_ai_task
from aurora.analysis.fundamentals import FundamentalInput, score_fundamentals


class FundamentalsAndAIRouterTests(unittest.TestCase):
    def test_fundamental_scoring_undervalued_quality_company(self):
        rep = score_fundamentals(
            FundamentalInput(
                symbol="AAPL",
                pe_ratio=14.0,
                pb_ratio=3.0,
                ev_to_ebitda=9.5,
                roe=0.22,
                debt_to_equity=0.5,
                fcf_yield=0.05,
                revenue_growth=0.14,
                dividend_yield=0.025,
            )
        )
        self.assertGreaterEqual(rep.score, 70.0)
        self.assertEqual(rep.verdict, "UNDERVALUED")
        self.assertIn("strong_roe", rep.highlights)

    def test_governed_ai_router_redacts_pii_and_enforces_oversight(self):
        res = route_ai_task(
            AITaskRequest(
                task_type="risk_brief",
                prompt="Review portfolio for client@example.com with card 4111-1111-1111-1111",
            )
        )
        self.assertNotIn("client@example.com", res.sanitized_prompt)
        self.assertTrue(res.requires_human_oversight)
        self.assertEqual(len(res.lineage_hash), 64)
