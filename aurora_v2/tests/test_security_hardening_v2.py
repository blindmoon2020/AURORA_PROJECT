import unittest

from aurora.saas.hardening import (
    SlidingWindowRateLimiter,
    issue_recovery_token,
    verify_recovery_token,
)
from aurora.privacy_kms import EnvKeyProvider, envelope_decrypt, envelope_encrypt


class SecurityHardeningV2Tests(unittest.TestCase):
    def test_kms_envelope_encryption_and_key_rotation(self):
        kp = EnvKeyProvider()
        t1 = envelope_encrypt("sensitive-pii-123", kp)
        self.assertTrue(t1.startswith("enc:v2:k1:"))
        kp.rotate("k2")
        t2 = envelope_encrypt("sensitive-pii-456", kp)
        self.assertTrue(t2.startswith("enc:v2:k2:"))
        self.assertEqual(envelope_decrypt(t1, kp), "sensitive-pii-123")
        self.assertEqual(envelope_decrypt(t2, kp), "sensitive-pii-456")

    def test_kms_envelope_rejects_tampering(self):
        kp = EnvKeyProvider()
        tok = envelope_encrypt("secret", kp)
        tampered = tok[:-4] + ("AAAA" if not tok.endswith("AAAA") else "BBBB")
        with self.assertRaises(ValueError):
            envelope_decrypt(tampered, kp)

    def test_rate_limiter_blocks_after_max_attempts(self):
        rl = SlidingWindowRateLimiter(max_attempts=3, window_seconds=60)
        self.assertTrue(rl.allow("ip:1.2.3.4", now=100.0))
        self.assertTrue(rl.allow("ip:1.2.3.4", now=110.0))
        self.assertTrue(rl.allow("ip:1.2.3.4", now=120.0))
        self.assertFalse(rl.allow("ip:1.2.3.4", now=130.0))
        self.assertTrue(rl.allow("ip:1.2.3.4", now=161.0))

    def test_recovery_token_issue_and_expiry(self):
        sec = b"super-secret-key"
        tok = issue_recovery_token("user-42", sec, ttl_seconds=60, now=1000)
        self.assertEqual(verify_recovery_token(tok, sec, now=1030), "user-42")
        self.assertIsNone(verify_recovery_token(tok, sec, now=1061))
