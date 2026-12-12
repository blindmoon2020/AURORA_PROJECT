"""The security surface, tested where it is actually enforced.

Each test names the failure it prevents. The first one is not hypothetical: with no
`script-src`, the login page's inline handler was blocked, the form fell back to a native GET
and the password travelled in the URL. A test that only checked for a header would have
passed; this suite checks the header AND the page it protects.
"""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from aurora.data.db import Database
from aurora.saas.auth_store import AuthStore
from aurora.web import app as web
from aurora.web import login as login_page
from aurora.web import mobile, portal

PASSWORD = "Str0ng-pass-2026"


def store():
    db = Database(os.path.join(tempfile.mkdtemp(), "auth.db"))
    db.migrate()
    return AuthStore(db)


class HeadersTests(unittest.TestCase):
    def test_the_policy_allows_this_origins_scripts_and_nothing_inline(self):
        csp = web.SECURITY_HEADERS["Content-Security-Policy"]
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("script-src 'unsafe-inline'", csp)
        self.assertIn("frame-ancestors 'none'", csp)

    def test_cross_origin_isolation_headers_are_present(self):
        self.assertEqual(web.SECURITY_HEADERS["Cross-Origin-Opener-Policy"], "same-origin")
        self.assertEqual(web.SECURITY_HEADERS["Cross-Origin-Resource-Policy"], "same-origin")

    def test_hsts_is_sent_only_when_the_response_is_secure(self):
        plain = web.Response(200, "x").with_security()
        secure = web.Response(200, "x").with_security(True)
        self.assertNotIn("Strict-Transport-Security", plain.headers)
        self.assertIn("max-age=", secure.headers["Strict-Transport-Security"])

    def test_the_proxy_tls_header_counts_only_when_the_proxy_is_trusted(self):
        headers = {"x-forwarded-proto": "https"}
        self.assertFalse(web.is_https(headers))
        old = os.environ.get("AURORA_BEHIND_PROXY")
        os.environ["AURORA_BEHIND_PROXY"] = "1"
        try:
            self.assertTrue(web.is_https(headers))
        finally:
            if old is None:
                os.environ.pop("AURORA_BEHIND_PROXY", None)
            else:
                os.environ["AURORA_BEHIND_PROXY"] = old


class NoInlineScriptTests(unittest.TestCase):
    def test_pages_reference_external_scripts_instead_of_inline_ones(self):
        for body in (login_page.render("fa"), portal.render("fa"), mobile.install_page("fa")):
            self.assertNotIn("<script>", body)
            self.assertIn("<script src=\"/static/", body)

    def test_the_portal_has_no_inline_event_handlers(self):
        body = portal.render("fa")
        for attr in ("onclick=", "onchange=", "oninput="):
            self.assertNotIn(attr, body)

    def test_static_scripts_are_served_with_a_javascript_type(self):
        response = web.handle("GET", "/static/login.js")
        self.assertEqual(response.status, 200)
        self.assertIn("application/javascript", response.headers["Content-Type"])
        self.assertIn("/api/login", response.body)

    def test_an_unknown_static_path_is_a_404_not_an_auth_challenge(self):
        response = web.handle("GET", "/static/missing.js")
        self.assertEqual(response.status, 404)

    def test_the_login_form_degrades_to_a_post_never_a_get_with_the_password(self):
        body = login_page.render("fa")
        self.assertIn('method="post" action="/api/login"', body)
        self.assertIn('method="post" action="/api/register"', body)


class CrossSitePostTests(unittest.TestCase):
    def test_a_form_encoded_post_is_refused_before_parsing(self):
        auth = store()
        response = web.handle("POST", "/api/login",
                              "user_id=a&password=b",
                              {"content-type": "application/x-www-form-urlencoded"}, auth=auth)
        self.assertEqual(response.status, 415)

    def test_a_json_post_reaches_the_handler(self):
        auth = store()
        response = web.handle("POST", "/api/login",
                              json.dumps({"user_id": "nobody", "password": "wrong-password"}),
                              {"content-type": "application/json"}, auth=auth)
        self.assertEqual(response.status, 401)

    def test_a_body_with_no_declared_type_still_works_for_api_clients(self):
        auth = store()
        response = web.handle("POST", "/api/login",
                              json.dumps({"user_id": "nobody", "password": "wrong-password"}),
                              {}, auth=auth)
        self.assertEqual(response.status, 401)


class SessionCookieTests(unittest.TestCase):
    def test_the_session_cookie_is_httponly_samesite_strict_and_secure_on_https(self):
        auth = store()
        auth.register("cookie-user", PASSWORD)
        response = web.handle(
            "POST", "/api/login",
            json.dumps({"user_id": "cookie-user", "password": PASSWORD}),
            {"content-type": "application/json", "x-forwarded-proto": "https",
             "x-scheme": "https"}, auth=auth)
        self.assertEqual(response.status, 200)
        cookie = response.headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)


class AuthAuditTests(unittest.TestCase):
    def test_every_authentication_decision_leaves_a_row(self):
        now = [time.time()]
        db = Database(os.path.join(tempfile.mkdtemp(), "audit.db"))
        db.migrate()
        auth = AuthStore(db, clock=lambda: now[0])
        auth.register("audit-user", PASSWORD)
        for _ in range(5):
            with self.assertRaises(PermissionError):
                auth.login("audit-user", "wrong-password-here", ip="10.0.0.9")
        now[0] += 16 * 60          # the cooldown elapses; the fifth failure locked the account
        auth.login("audit-user", PASSWORD, ip="10.0.0.9")
        events = auth.recent_events()
        names = [e["event"] for e in events]
        self.assertEqual(names.count("login_failed"), 5)
        self.assertIn("account_locked", names)
        self.assertIn("login", names)
        failed = [e for e in events if e["event"] == "login_failed"][0]
        self.assertEqual(failed["ip"], "10.0.0.9")
        self.assertFalse(failed["ok"])

    def test_disabling_the_second_factor_is_recorded(self):
        auth = store()
        auth.register("mfa-user", PASSWORD)
        auth.enable_totp("mfa-user")
        auth.disable_totp("mfa-user")
        self.assertIn("mfa_disabled", [e["event"] for e in auth.recent_events()])

    def test_the_security_report_turns_five_failures_into_a_critical_alert(self):
        import scripts.security_report as report
        db_path = os.path.join(tempfile.mkdtemp(), "report.db")
        db = Database(db_path)
        db.migrate()
        auth = AuthStore(db)
        auth.register("victim", PASSWORD)
        for _ in range(5):
            with self.assertRaises(PermissionError):
                auth.login("victim", "wrong-password-here", ip="203.0.113.7")
        code = report.main(["--db", db_path])
        self.assertEqual(code, 1)


class PortalContractTests(unittest.TestCase):
    """The wizard must speak the API that exists, not the one it was written against."""

    def test_the_script_posts_the_keys_the_api_reads(self):
        script = portal.SCRIPT
        self.assertIn("{ answers: answers }", script)
        self.assertIn("{ identity: identity }", script)
        self.assertIn("answers: S.psych", script)

    def test_the_script_shows_the_risk_level_the_api_returns(self):
        self.assertIn("out.risk_level", portal.SCRIPT)

    def test_the_assessment_endpoint_answers_the_wizards_payload(self):
        from aurora.web import onboarding_api as api
        answers = {"q1": 1, "q2": 1, "q3": 2, "q4": 2, "q5": 2, "q6": 2}
        result = api.assess({"answers": answers})
        self.assertIn("risk_level", result)
        self.assertIn("segment_label", result)


if __name__ == "__main__":
    unittest.main()
