import unittest

from aurora.data.outbox import OutboxStore
from aurora.risk.risk_gate import RiskGatePolicy, evaluate_risk_gate


class Phase2NexoraFeaturesTests(unittest.TestCase):
    def test_risk_gate_blocks_unreviewed_suitability_and_concentration(self):
        dec = evaluate_risk_gate(
            proposal={"weights": {"AAPL": 0.60, "MSFT": 0.40}, "estimated_max_drawdown": 0.10},
            suitability={"review_required": True},
            policy=RiskGatePolicy(max_position_weight=0.25),
        )
        self.assertFalse(dec.approved)
        self.assertIn("suitability_review_required", dec.reasons)
        self.assertIn("concentration_exceeded:AAPL:0.60>0.25", dec.reasons)
        self.assertIn("missing_evidence_provenance", dec.reasons)

    def test_risk_gate_approves_compliant_proposal(self):
        dec = evaluate_risk_gate(
            proposal={
                "weights": {"AAPL": 0.20, "MSFT": 0.20, "BND": 0.60},
                "estimated_max_drawdown": 0.12,
                "evidence_ids": ["ev-001"],
            },
            suitability={"review_required": False},
            policy=RiskGatePolicy(max_position_weight=0.65, max_drawdown_limit=0.20),
        )
        self.assertTrue(dec.approved)
        self.assertEqual(dec.reasons, [])
        self.assertEqual(len(dec.evidence_hash), 64)

    def test_outbox_tenant_isolation_and_idempotency(self):
        store = OutboxStore(":memory:")
        try:
            e1 = store.publish("tenant-a", "paper.order", "key-1", {"symbol": "AAPL", "qty": 10})
            e2 = store.publish("tenant-a", "paper.order", "key-1", {"symbol": "AAPL", "qty": 10})
            e3 = store.publish("tenant-b", "paper.order", "key-1", {"symbol": "MSFT", "qty": 5})
            self.assertEqual(e1.event_id, e2.event_id)
            self.assertNotEqual(e1.event_id, e3.event_id)
            self.assertEqual(len(store.pending("tenant-a")), 1)
            store.mark_processed("tenant-a", e1.event_id)
            self.assertEqual(len(store.pending("tenant-a")), 0)
            self.assertEqual(len(store.pending("tenant-b")), 1)
        finally:
            store.close()
