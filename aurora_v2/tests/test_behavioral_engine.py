import unittest

from aurora.advice.behavioral_engine import cronbach_alpha, evaluate_behavioral_guardrails


class BehavioralEngineTests(unittest.TestCase):
    def test_cronbach_alpha_consistent_items(self):
        matrix = [
            [4, 4, 5, 4],
            [2, 2, 1, 2],
            [5, 5, 4, 5],
            [1, 1, 2, 1],
        ]
        alpha = cronbach_alpha(matrix)
        self.assertGreater(alpha, 0.85)

    def test_behavioral_guardrails_detect_multiple_biases_and_escalate(self):
        g = evaluate_behavioral_guardrails(
            dimensions={
                "loss_aversion": 75.0,
                "emotional_stability": 40.0,
                "confidence_calibration": 85.0,
                "social_influence": 72.0,
            },
            market_drawdown=0.12,
        )
        self.assertIn("panic_loss_aversion", g.biases_detected)
        self.assertIn("overconfidence", g.biases_detected)
        self.assertIn("herding_fomo", g.biases_detected)
        self.assertEqual(g.max_equity_cap, 0.45)
        self.assertEqual(g.cooling_off_hours, 24)
        self.assertTrue(g.escalate_to_human)
