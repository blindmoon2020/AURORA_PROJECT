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

    def test_the_free_blueprint_does_not_ask_for_a_disk_it_cannot_have(self):
        """Render rejects a blueprint that pairs plan: free with a disk, so the free file must
        stay disk-free and say out loud that its data is ephemeral."""
        text = (ROOT / "render.yaml").read_text(encoding="utf-8")
        self.assertNotIn("disk:", text)
        self.assertIn("/tmp/aurora.db", text)
        self.assertIn("ephemeral", text)

    def test_the_paid_blueprint_puts_the_database_on_a_disk(self):
        text = (ROOT / "render.paid.yaml").read_text(encoding="utf-8")
        self.assertIn("plan: starter", text)
        self.assertIn("/data/aurora.db", text)
        self.assertIn("disk:", text)

    def test_fly_mounts_a_volume_for_the_database(self):
        text = (ROOT / "fly.toml").read_text(encoding="utf-8")
        self.assertIn("/data/aurora.db", text)
        self.assertIn("[[mounts]]", text)

    def test_the_guide_names_the_domain_and_tls_steps(self):
        text = (ROOT / "deploy" / "README.md").read_text(encoding="utf-8")
        for word in ("CNAME", "TLS", "healthz", "AURORA_BEHIND_PROXY"):
            self.assertIn(word, text)

    def test_the_render_steps_say_which_branch_and_that_free_data_resets(self):
        text = (ROOT / "deploy" / "RENDER_STEPS.md").read_text(encoding="utf-8")
        for word in ("aurora-v2", "aurora_v2/render.yaml", "/healthz",
                     "پاک می‌شود", "Blueprint"):
            self.assertIn(word, text)

import unittest as _u  # noqa: E402


@_u.skipUnless((ROOT.parent / "Dockerfile").exists(),
               "root deploy files exist only in the published repository, not in aurora_v2/")
class RootDeployPathTests(unittest.TestCase):
    """The first Render deploy died on `pip install -r requirements.txt` at the repository root.

    A host reads the root before any subdirectory, so both runtimes must work from there: Docker
    through the root Dockerfile, Python through a root launcher with an empty requirements file.
    """

    ROOT = ROOT.parent

    def test_the_root_has_a_dockerfile_so_the_service_is_not_mistaken_for_python(self):
        text = (self.ROOT / "Dockerfile").read_text()
        self.assertIn("aurora_v2/aurora", text)
        self.assertIn("aurora.web.server", text)
        self.assertIn("USER aurora", text)

    def test_the_root_requirements_file_exists_and_stays_empty(self):
        lines = [ln for ln in (self.ROOT / "requirements.txt").read_text().splitlines()
                 if ln.strip() and not ln.strip().startswith("#")]
        self.assertEqual(lines, [], "the core has no third-party runtime dependencies")

    def test_the_root_blueprint_asks_for_docker_and_no_disk(self):
        text = (self.ROOT / "render.yaml").read_text()
        self.assertIn("runtime: docker", text)
        self.assertNotIn("disk:", text)
        self.assertIn("healthCheckPath: /healthz", text)

    def test_the_root_launcher_points_at_the_real_package(self):
        text = (self.ROOT / "main.py").read_text()
        self.assertIn('"aurora_v2"', text)
        self.assertIn("from aurora.web.server import main", text)
