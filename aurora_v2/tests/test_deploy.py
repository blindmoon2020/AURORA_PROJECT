import os
import unittest
from pathlib import Path

from aurora.web import app as router

ROOT = Path(__file__).resolve().parent.parent


class CookieSchemeTests(unittest.TestCase):
    def test_plain_http_gets_a_usable_cookie(self):
        flags = router._cookie_flags(router._is_https({}))
        self.assertNotIn("Secure", flags)          # a Secure cookie on HTTP is silently dropped
        self.assertIn("HttpOnly", flags)
        self.assertIn("SameSite=Strict", flags)

    def test_https_behind_a_trusted_proxy_is_secure(self):
        os.environ["AURORA_BEHIND_PROXY"] = "1"
        try:
            self.assertTrue(router._is_https({"x-forwarded-proto": "https"}))
        finally:
            os.environ.pop("AURORA_BEHIND_PROXY", None)

    def test_a_spoofed_header_is_ignored_without_the_flag(self):
        os.environ.pop("AURORA_BEHIND_PROXY", None)
        self.assertFalse(router._is_https({"x-forwarded-proto": "https"}))


class DeploymentArtifactTests(unittest.TestCase):
    def test_the_image_runs_as_a_non_root_user(self):
        text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("USER aurora", text)
        self.assertNotIn("USER root", text)

    def test_every_blueprint_points_at_the_health_check(self):
        self.assertIn("/healthz", (ROOT / "render.yaml").read_text(encoding="utf-8"))
        self.assertIn("/healthz", (ROOT / "fly.toml").read_text(encoding="utf-8"))

    def test_the_data_path_lives_on_a_mounted_disk(self):
        for name in ("render.yaml", "fly.toml"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("/data/aurora.db", text)
            self.assertIn("/data", text)

    def test_the_guide_names_the_domain_and_tls_steps(self):
        text = (ROOT / "deploy" / "README.md").read_text(encoding="utf-8")
        for word in ("CNAME", "TLS", "healthz", "AURORA_BEHIND_PROXY"):
            self.assertIn(word, text)
