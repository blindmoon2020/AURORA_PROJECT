"""Real End-to-End Functional Integration Test across the entire AURORA pipeline."""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("AURORA_PSEUDONYM_KEY", "e2e-test-pseudonym-key-32bytes!!")

from aurora.advice.behavioral_engine import evaluate_behavioral_guardrails
from aurora.analysis.ai_router import AITaskRequest, route_ai_task
from aurora.analysis.fundamentals import FundamentalInput, score_fundamentals
from aurora.backtest.monte_carlo import run_monte_carlo
from aurora.data.db import Database
from aurora.data.outbox import OutboxStore
from aurora.execution.bridges import OrderRequest, get_bridge
from aurora.privacy_kms import EnvKeyProvider, envelope_decrypt, envelope_encrypt
from aurora.risk.risk_gate import RiskGatePolicy, evaluate_risk_gate
from aurora.saas.hardening import SlidingWindowRateLimiter, issue_recovery_token, verify_recovery_token


class FullPlatformE2ETests(unittest.TestCase):
    def test_complete_institutional_pipeline_end_to_end(self):
        # 1. Security: Rate limiter + Recovery token + KMS envelope encryption
        rl = SlidingWindowRateLimiter(max_attempts=5, window_seconds=60)
        self.assertTrue(rl.allow("client-ip-1"))
        sec = b"e2e-test-secret"
        tok = issue_recovery_token("client-1", sec, ttl_seconds=120)
        self.assertEqual(verify_recovery_token(tok, sec), "client-1")

        kp = EnvKeyProvider()
        enc_email = envelope_encrypt("investor@aurora.local", kp)
        self.assertEqual(envelope_decrypt(enc_email, kp), "investor@aurora.local")

        # 2. Behavioral Guardrails
        guard = evaluate_behavioral_guardrails(
            {"loss_aversion": 40.0, "emotional_stability": 75.0, "confidence_calibration": 55.0},
            market_drawdown=0.04,
        )
        self.assertFalse(guard.escalate_to_human)

        # 3. Fundamental Scoring + Monte Carlo Stress Test
        fund = score_fundamentals(
            FundamentalInput(
                symbol="AAPL", pe_ratio=14.5, pb_ratio=3.2, ev_to_ebitda=9.8,
                roe=0.21, debt_to_equity=0.5, fcf_yield=0.05, revenue_growth=0.12,
            )
        )
        self.assertEqual(fund.verdict, "UNDERVALUED")
        mc = run_monte_carlo([0.01, -0.004, 0.008, -0.002, 0.011], simulations=100, horizon_steps=20)
        self.assertGreater(mc.median_return, -0.5)

        # 4. Independent Risk Gate
        gate = evaluate_risk_gate(
            proposal={"weights": {"AAPL": 0.25, "BND": 0.75}, "estimated_max_drawdown": 0.10, "evidence_ids": ["ev-1"]},
            suitability={"review_required": False},
            policy=RiskGatePolicy(max_position_weight=0.80, max_drawdown_limit=0.20),
        )
        self.assertTrue(gate.approved)

        # 5. Paper Execution Bridge + Outbox + Encrypted SQLite DB
        receipt = get_bridge("MT5").submit(OrderRequest(symbol="AAPL", side="BUY", qty=10))
        self.assertEqual(receipt.status, "PAPER_ACCEPTED")

        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "aurora_e2e.db")
            db.migrate()
            cid = db.add_client(email_hash="hash-1", currency="USD")
            db.add_order(cid, "AAPL", "BUY", 10, receipt.status, {"order_id": receipt.order_id})
            hist = db.client_history(cid)
            self.assertEqual(len(hist["orders"]), 1)
            self.assertIn(receipt.order_id, hist["orders"][0]["payload_json"])

            outbox = OutboxStore(Path(tmp) / "outbox.db")
            ev = outbox.publish("tenant-1", "paper.order", receipt.order_id, {"order_id": receipt.order_id})
            self.assertEqual(len(outbox.pending("tenant-1")), 1)
            outbox.mark_processed("tenant-1", ev.event_id)
            self.assertEqual(len(outbox.pending("tenant-1")), 0)
            outbox.close()

        # 6. Governed AI Router
        ai_res = route_ai_task(AITaskRequest(task_type="risk_brief", prompt="Summarize AAPL risk for investor@aurora.local"))
        self.assertNotIn("investor@aurora.local", ai_res.sanitized_prompt)
        self.assertTrue(ai_res.requires_human_oversight)
