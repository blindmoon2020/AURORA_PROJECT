"""Tests for the absorbed institutional layer.

Every module under aurora/institutional/ came from a sibling repository. The rule for
absorbing it was: keep it only if it can be tested here. These tests are that gate.
"""

from __future__ import annotations

import hashlib
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

from aurora.institutional.suitability import (
    ClientTier, KycLevel, RiskCapacity, assess_product_access,
)
from aurora.institutional.risk import RiskGate, RiskDecision, RiskLimits, RiskState
from aurora.institutional.security.approval import (
    ApprovalDenied, ApprovalEvidence, authorize_sensitive_action,
)
from aurora.institutional.security.vault import EnterpriseVault
from aurora.institutional.security.twofa import CloudAuth2FA
from aurora.institutional.governance import SQLiteDecisionLedger
from aurora.institutional.markets.intermarket import IntermarketCorrelationEngine
from aurora.institutional.markets.stress import InstitutionalStressEngine
from aurora.institutional.markets.portfolio_models import InstitutionalPortfolioEngine
from aurora.institutional.markets.journal import TradeRecord, TradingJournal
from aurora.institutional.markets.plugins import (
    AuroraPluginRegistry, PluginAlreadyRegisteredError,
)


class SuitabilityTests(unittest.TestCase):
    def test_unverified_client_cannot_be_shown_money_market(self):
        v = assess_product_access(KycLevel.UNVERIFIED, RiskCapacity.LOW, "money_market")
        self.assertFalse(v.allowed)
        self.assertIn("KYC", v.reasons[0])

    def test_basic_client_may_hold_money_market(self):
        self.assertTrue(assess_product_access(KycLevel.BASIC, RiskCapacity.LOW, "money_market").allowed)

    def test_derivatives_require_enhanced_kyc_and_high_capacity(self):
        self.assertFalse(assess_product_access(KycLevel.STANDARD, RiskCapacity.HIGH, "derivatives").allowed)
        self.assertFalse(assess_product_access(KycLevel.ENHANCED, RiskCapacity.MEDIUM, "derivatives").allowed)
        self.assertTrue(assess_product_access(KycLevel.ENHANCED, RiskCapacity.HIGH, "derivatives").allowed)

    def test_unknown_product_is_refused_not_defaulted_open(self):
        v = assess_product_access(KycLevel.PROFESSIONAL, RiskCapacity.VERY_HIGH, "magic_alpha")
        self.assertFalse(v.allowed)
        self.assertIn("unknown product", v.reasons[0])

    def test_private_markets_need_professional(self):
        self.assertFalse(assess_product_access(KycLevel.ENHANCED, RiskCapacity.VERY_HIGH, "private_markets").allowed)
        self.assertTrue(assess_product_access(KycLevel.PROFESSIONAL, RiskCapacity.VERY_HIGH, "private_markets").allowed)


class RiskGateTests(unittest.TestCase):
    def setUp(self):
        self.gate = RiskGate(RiskLimits())
        self.state = RiskState(day_start_equity=100_000.0, peak_equity=100_000.0,
                               as_of_ts=1_000)

    def test_valid_long_is_approved(self):
        d = self.gate.evaluate(symbol="EURUSD", side="long", entry=1.10, stop=1.09,
                               equity=100_000.0, state=self.state)
        self.assertTrue(d.approved, d.reason)
        self.assertGreater(d.units, 0)

    def test_kill_switch_vetoes_everything(self):
        killed = RiskState(day_start_equity=100_000.0, peak_equity=100_000.0,
                           kill_switch_reason="manual halt", as_of_ts=1_000)
        d = self.gate.evaluate(symbol="EURUSD", side="long", entry=1.10, stop=1.09,
                               equity=100_000.0, state=killed)
        self.assertFalse(d.approved)
        self.assertIn("kill switch", d.reason)

    def test_stale_state_fails_closed(self):
        d = self.gate.evaluate(symbol="EURUSD", side="long", entry=1.10, stop=1.09,
                               equity=100_000.0, state=self.state, now_ts=5_000,
                               max_state_age_seconds=30)
        self.assertFalse(d.approved)
        self.assertIn("stale", d.reason)

    def test_future_dated_state_is_rejected(self):
        d = self.gate.evaluate(symbol="EURUSD", side="long", entry=1.10, stop=1.09,
                               equity=100_000.0, state=self.state, now_ts=500)
        self.assertFalse(d.approved)
        self.assertIn("future-dated", d.reason)

    def test_stop_on_wrong_side_is_rejected(self):
        d = self.gate.evaluate(symbol="EURUSD", side="long", entry=1.10, stop=1.11,
                               equity=100_000.0, state=self.state)
        self.assertFalse(d.approved)

    def test_volatility_scalar_may_only_reduce_risk(self):
        full = self.gate.evaluate(symbol="EURUSD", side="long", entry=1.10, stop=1.09,
                                  equity=100_000.0, state=self.state)
        half = self.gate.evaluate(symbol="EURUSD", side="long", entry=1.10, stop=1.09,
                                  equity=100_000.0, state=self.state, volatility_scalar=0.5)
        self.assertLessEqual(half.risk_amount, full.risk_amount)
        over = self.gate.evaluate(symbol="EURUSD", side="long", entry=1.10, stop=1.09,
                                  equity=100_000.0, state=self.state, volatility_scalar=1.5)
        self.assertFalse(over.approved)


class _Verifier:
    def __init__(self, ok: bool) -> None:
        self.ok = ok

    def verify(self, evidence: ApprovalEvidence) -> bool:
        return self.ok


class _Replay:
    def __init__(self) -> None:
        self.seen: set[tuple[str, str]] = set()

    def consume_once(self, *, tenant_id, nonce, expires_at, now_ts) -> bool:
        key = (tenant_id, nonce)
        if key in self.seen:
            return False
        self.seen.add(key)
        return True


def _evidence(**over) -> ApprovalEvidence:
    base = dict(
        approval_id="ap-1", tenant_id="t1", approver_subject="risk-officer",
        initiator_subject="pm-1", decision_sha256=hashlib.sha256(b"d").hexdigest(),
        action_scope="rebalance", reason="quarterly rebalance", issued_at=1_000,
        expires_at=2_000, mfa_authenticated_at=1_000, nonce="n-1", signature=b"sig",
    )
    base.update(over)
    return ApprovalEvidence(**base)


class ApprovalTests(unittest.TestCase):
    def _call(self, evidence, *, verifier_ok=True, replay=None, now=1_100):
        return authorize_sensitive_action(
            evidence, verifier=_Verifier(verifier_ok), replay_store=replay or _Replay(),
            tenant_id="t1", initiator_subject="pm-1",
            decision_sha256=evidence.decision_sha256, action_scope="rebalance", now_ts=now,
        )

    def test_initiator_cannot_approve_own_action(self):
        with self.assertRaises(ApprovalDenied) as ctx:
            self._call(_evidence(approver_subject="pm-1"))
        self.assertIn("separation of duties", str(ctx.exception))

    def test_expired_approval_is_denied(self):
        with self.assertRaises(ApprovalDenied):
            self._call(_evidence(), now=2_001)

    def test_stale_mfa_is_denied(self):
        with self.assertRaises(ApprovalDenied) as ctx:
            self._call(_evidence(mfa_authenticated_at=10), now=1_100)
        self.assertIn("MFA", str(ctx.exception))

    def test_replayed_nonce_is_denied(self):
        replay = _Replay()
        self._call(_evidence(), replay=replay)
        with self.assertRaises(ApprovalDenied) as ctx:
            self._call(_evidence(), replay=replay)
        self.assertIn("already been consumed", str(ctx.exception))

    def test_bad_signature_is_denied(self):
        with self.assertRaises(ApprovalDenied):
            self._call(_evidence(), verifier_ok=False)


class VaultTests(unittest.TestCase):
    def test_signature_roundtrip_and_tamper_detection(self):
        sig = EnterpriseVault.generate_secure_hmac_signature("k", "payload")
        self.assertEqual(sig, EnterpriseVault.generate_secure_hmac_signature("k", "payload"))
        self.assertNotEqual(sig, EnterpriseVault.generate_secure_hmac_signature("k", "payload2"))

    def test_no_key_material_is_compiled_in(self):
        src = (ROOT / "aurora/institutional/security/vault.py").read_text(encoding="utf-8")
        self.assertNotIn("AURORA_INSTITUTIONAL_MASTER_KEY", src)
        self.assertNotIn("MASTER_KEY", src)


class TwoFactorTests(unittest.TestCase):
    def test_rfc6238_sha1_vector_truncated_to_six_digits(self):
        # RFC 6238 appendix B, T=59, secret "12345678901234567890"
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        self.assertEqual(CloudAuth2FA._compute_totp(secret, 59), "287082")

    def test_generated_secret_is_base32_and_verifies(self):
        secret = CloudAuth2FA.generate_secret_key()
        now = 1_700_000_000.0
        code = CloudAuth2FA._compute_totp(secret, now)
        self.assertTrue(CloudAuth2FA.verify_totp(secret, code, now_ts=now))
        self.assertFalse(CloudAuth2FA.verify_totp(secret, "000000", now_ts=now))

    def test_short_or_flat_series_is_not_reported_as_zero_correlation(self):
        self.assertIsNone(IntermarketCorrelationEngine.calculate_pearson_correlation(
            [1.0, 2.0, 3.0], [1.0, 2.0, 3.0]))
        self.assertIsNone(IntermarketCorrelationEngine.calculate_pearson_correlation(
            [2.0] * 8, [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]))

    def test_short_dxy_series_does_not_crash(self):
        engine = IntermarketCorrelationEngine()
        state = engine.analyze_intermarket_impact("XAUUSD", [1.0, 2.0, 3.0], [3.0, 2.0])
        self.assertEqual(state.market_regime, "INSUFFICIENT_DATA")
        self.assertIsNone(state.correlation_with_dxy)


class LedgerTests(unittest.TestCase):
    def test_append_and_verify_chain(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            ledger = SQLiteDecisionLedger(pathlib.Path(td) / "ledger.db")
            ledger.append("d1", {"action": "buy", "symbol": "AAPL"})
            ledger.append("d2", {"action": "sell", "symbol": "AAPL"})
            self.assertEqual(ledger.count(), 2)
            self.assertTrue(ledger.verify())


class MarketsTests(unittest.TestCase):
    def test_correlation_of_identical_series_is_one(self):
        a = [1.0, 2.0, 3.0, 4.0, 5.0, 7.0]
        self.assertAlmostEqual(
            IntermarketCorrelationEngine.calculate_pearson_correlation(a, a), 1.0, places=6)

    def test_inverse_series_is_minus_one(self):
        a = [1.0, 2.0, 3.0, 4.0, 5.0, 7.0]
        b = [-1.0, -2.0, -3.0, -4.0, -5.0, -7.0]
        self.assertAlmostEqual(
            IntermarketCorrelationEngine.calculate_pearson_correlation(a, b), -1.0, places=6)

    def test_stress_engine_returns_scenarios(self):
        out = InstitutionalStressEngine.run_portfolio_stress_test({"equity": 0.6, "gold": 0.4})
        self.assertTrue(out)
        self.assertTrue(any("scenario" in str(k).lower() for k in out[0]))

    def test_sharpe_ratio_sign(self):
        self.assertGreater(InstitutionalPortfolioEngine.calculate_sharpe_ratio(0.12, 0.02, 0.10), 0)
        self.assertLess(InstitutionalPortfolioEngine.calculate_sharpe_ratio(0.01, 0.02, 0.10), 0)

    def test_journal_report(self):
        j = TradingJournal()
        j.log_trade(TradeRecord("t1", "AAPL", "BUY", 100.0, 110.0, 10.0, 100.0, 2.0, "trend", 1))
        j.log_trade(TradeRecord("t2", "AAPL", "BUY", 100.0, 95.0, 10.0, -50.0, 2.0, "trend", 2))
        report = j.generate_report()
        self.assertEqual(report.total_trades, 2)
        self.assertAlmostEqual(report.net_pnl, 50.0)

    def test_plugin_registry_rejects_duplicates(self):
        reg = AuroraPluginRegistry()
        reg.register_analyzer("x", object)
        with self.assertRaises(PluginAlreadyRegisteredError):
            reg.register_analyzer("x", object)


class QuarantineTests(unittest.TestCase):
    def test_unfalsifiable_heuristics_are_not_on_any_decision_path(self):
        root = ROOT / "aurora"
        offenders = []
        for path in root.rglob("*.py"):
            if "experimental" in path.parts:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            if "smart_money" in text or "institutional.experimental" in text:
                offenders.append(str(path))
        self.assertEqual(offenders, [], f"quarantined module leaked into: {offenders}")


if __name__ == "__main__":
    unittest.main()
