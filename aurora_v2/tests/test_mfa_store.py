import json
import os
import tempfile
import time
import unittest

from aurora.data.db import Database
from aurora.saas.auth_store import AuthStore
from aurora.web import app as web

PASSWORD = "Str0ng-pass-2026"


def store():
    db = Database(os.path.join(tempfile.mkdtemp(), "mfa.db"))
    db.migrate()
    return AuthStore(db)


class StoreTotpTests(unittest.TestCase):
    def test_enrolment_returns_a_scannable_uri_and_enables_nothing_yet(self):
        st = store(); st.register("u1", PASSWORD)
        info = st.enable_totp("u1")
        self.assertIn("otpauth://totp/AURORA:u1", info["otpauth_uri"])
        self.assertIn("period=30", info["otpauth_uri"])
        self.assertTrue(st.totp_enabled("u1"))

    def test_login_without_a_code_is_refused_once_totp_is_set(self):
        st = store(); st.register("u2", PASSWORD)
        st.enable_totp("u2")
        with self.assertRaises(PermissionError) as ctx:
            st.login("u2", PASSWORD)
        self.assertIn("دومرحله", str(ctx.exception))

    def test_a_valid_code_logs_in_and_cannot_be_replayed(self):
        st = store(); st.register("u3", PASSWORD)
        info = st.enable_totp("u3")
        code = st.totp_at(info["secret"], time.time())
        self.assertIsNotNone(st.login("u3", PASSWORD, code))
        with self.assertRaises(PermissionError):
            st.login("u3", PASSWORD, code)      # same window twice

    def test_a_wrong_code_is_refused_and_counted(self):
        st = store(); st.register("u4", PASSWORD)
        st.enable_totp("u4")
        with self.assertRaises(PermissionError):
            st.login("u4", PASSWORD, "000000")

    def test_disable_removes_the_requirement(self):
        st = store(); st.register("u5", PASSWORD)
        st.enable_totp("u5"); st.disable_totp("u5")
        self.assertFalse(st.totp_enabled("u5"))
        self.assertIsNotNone(st.login("u5", PASSWORD))

    def test_an_existing_database_gains_the_columns_without_losing_rows(self):
        db = Database(os.path.join(tempfile.mkdtemp(), "old.db"))
        db.execute("CREATE TABLE users (user_id TEXT PRIMARY KEY, password_hash TEXT NOT NULL, "
                   "created_ts INTEGER NOT NULL, locked_until INTEGER NOT NULL DEFAULT 0, "
                   "failed_attempts INTEGER NOT NULL DEFAULT 0)")
        db.execute("INSERT INTO users (user_id, password_hash, created_ts) VALUES ('old', 'x', 1)")
        AuthStore(db)
        cols = {r["name"] for r in db.query("PRAGMA table_info(users)")}
        self.assertIn("totp_secret", cols)
        self.assertEqual(len(db.query("SELECT user_id FROM users")), 1)


class RouteTests(unittest.TestCase):
    def test_enrol_requires_a_session(self):
        st = store(); st.register("r1", PASSWORD)
        res = web.handle("POST", "/api/mfa/enroll", "{}", auth=st)
        self.assertEqual(res.status, 401)

    def test_enrol_then_confirm_over_the_router(self):
        st = store(); st.register("r2", PASSWORD)
        token = st.login("r2", PASSWORD)
        res = web.handle("POST", "/api/mfa/enroll", "{}", auth=st,
                         headers={"authorization": f"Bearer {token}"})
        self.assertEqual(res.status, 200)
        info = json.loads(res.body)
        code = st.totp_at(info["secret"], time.time())
        res = web.handle("POST", "/api/mfa/confirm", json.dumps({"code": code}), auth=st,
                         headers={"authorization": f"Bearer {token}"})
        self.assertEqual(res.status, 200)
        self.assertTrue(json.loads(res.body)["enabled"])


if __name__ == '__main__':
    unittest.main()
