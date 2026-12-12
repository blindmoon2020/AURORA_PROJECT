"""Identity and sessions that survive a restart.

The in-memory `AuthService` was the audit's P0: users lived in a Python dict, so every restart
logged everyone out, two workers disagreed about who was signed in, and a revoked token could
come back with the process. This store puts both tables in the same SQLite database as the rest
of the platform, keeps only the *hash* of a session token, and makes revocation durable.

Deliberate limits, stated rather than hidden: the database is local, so this is single-node
durable, not multi-region. Moving to PostgreSQL is a connection change, not a rewrite, because
the SQL here is plain.
"""
from __future__ import annotations

import base64
import secrets
import time
from typing import Any, Dict, List, Optional

from aurora.data.db import Database
from aurora.saas.auth import (TOTP_DIGITS, TOTP_STEP_SECONDS, _session_hash as session_hash,
                              hash_password, verify_password)

SESSION_TTL_SECONDS = 12 * 60 * 60
MIN_PASSWORD_LENGTH = 10
WEAK_PASSWORDS = {"password", "12345678910", "qwertyuiop", "password123", "admin12345"}

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS users (
        user_id TEXT PRIMARY KEY,
        password_hash TEXT NOT NULL,
        created_ts INTEGER NOT NULL,
        locked_until INTEGER NOT NULL DEFAULT 0,
        failed_attempts INTEGER NOT NULL DEFAULT 0,
        totp_secret TEXT,
        last_totp_step INTEGER NOT NULL DEFAULT -1
    )""",
    """CREATE TABLE IF NOT EXISTS sessions (
        token_hash TEXT PRIMARY KEY,
        user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
        created_ts INTEGER NOT NULL,
        expires_ts INTEGER NOT NULL,
        revoked INTEGER NOT NULL DEFAULT 0
    )""",
    "CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id)",
    # Every authentication decision leaves a row. A control that is never read is a file,
    # not a control, so `scripts/security_report.py` runs the alert rules over this table.
    """CREATE TABLE IF NOT EXISTS auth_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ts INTEGER NOT NULL,
        event TEXT NOT NULL,
        user_id TEXT,
        ip TEXT,
        ok INTEGER NOT NULL DEFAULT 1,
        detail TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS idx_auth_events_ts ON auth_events(ts)",
)


def password_problem(password: str) -> Optional[str]:
    """Returns why a password is refused, or None when it is acceptable."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"رمز باید دست‌کم {MIN_PASSWORD_LENGTH} نویسه باشد"
    if password.lower() in WEAK_PASSWORDS:
        return "این رمز در فهرست رمزهای رایج و ناامن است"
    if password.isdigit():
        return "رمز تمام‌عددی پذیرفته نمی‌شود"
    return None


class AuthStore:
    """Durable users and sessions on top of `Database`."""

    def __init__(self, db: Database, clock=time.time,
                 ttl_seconds: int = SESSION_TTL_SECONDS) -> None:
        self.db = db
        self._clock = clock
        self.ttl = ttl_seconds
        for statement in SCHEMA:
            db.execute(statement)
        self._add_missing_columns()

    def _add_missing_columns(self) -> None:
        """SQLite has no ADD COLUMN IF NOT EXISTS; read the table and add only what is absent, so
        an existing database keeps its rows and gains the second-factor columns."""
        cols = {r["name"] for r in self.db.query("PRAGMA table_info(users)")}
        for name, ddl in (("totp_secret", "ALTER TABLE users ADD COLUMN totp_secret TEXT"),
                          ("last_totp_step",
                           "ALTER TABLE users ADD COLUMN last_totp_step INTEGER NOT NULL DEFAULT -1")):
            if name not in cols:
                self.db.execute(ddl)

    # --------------------------------------------------------------------- TOTP
    @staticmethod
    def _totp_at(secret_b32: str, at: float) -> str:
        import base64 as _b64
        import hashlib as _hashlib
        import hmac as _hmac
        import struct as _struct
        key = _b64.b32decode(secret_b32)
        counter = int(at // TOTP_STEP_SECONDS)
        digest = _hmac.new(key, _struct.pack(">Q", counter), _hashlib.sha1).digest()
        offset = digest[-1] & 0x0F
        code = _struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
        return str(code % (10 ** TOTP_DIGITS)).zfill(TOTP_DIGITS)

    def _verify_step(self, secret_b32: str, code: str, last_step: int) -> Optional[int]:
        """±1 window, and a window already spent cannot be spent again."""
        import hmac as _hmac
        now = self._clock()
        for drift in (-1, 0, 1):
            at = now + drift * TOTP_STEP_SECONDS
            step = int(at // TOTP_STEP_SECONDS)
            if step <= last_step:
                continue
            if _hmac.compare_digest(self._totp_at(secret_b32, at), str(code).strip()):
                return step
        return None

    def totp_at(self, secret_b32: str, at: float) -> str:
        return self._totp_at(secret_b32, at)

    def enable_totp(self, user_id: str) -> Dict[str, str]:
        """Returns the secret and an otpauth URI. Nothing is enforced until the first valid code,
        so a client who scans wrongly is not locked out of their own account."""
        user_id = str(user_id or "").strip().lower()
        if not self.db.query("SELECT user_id FROM users WHERE user_id = ?", (user_id,)):
            raise KeyError("کاربر یافت نشد")
        secret = base64.b32encode(secrets.token_bytes(20)).decode("ascii")
        self.db.execute("UPDATE users SET totp_secret = ?, last_totp_step = -1 WHERE user_id = ?",
                        (secret, user_id))
        uri = (f"otpauth://totp/AURORA:{user_id}?secret={secret}&issuer=AURORA"
               f"&algorithm=SHA1&digits={TOTP_DIGITS}&period={TOTP_STEP_SECONDS}")
        self.record_event("mfa_enabled", user_id, "", True, "secret issued, not yet confirmed")
        return {"secret": secret, "otpauth_uri": uri}

    def confirm_totp(self, user_id: str, code: str) -> bool:
        user_id = (user_id or "").strip().lower()
        rows = self.db.query("SELECT totp_secret FROM users WHERE user_id = ?", (user_id,))
        if not rows or not rows[0]["totp_secret"]:
            raise KeyError("دومرحله‌ای برای این کاربر فعال نشده است")
        step = self._verify_step(str(rows[0]["totp_secret"]), code, -1)
        if step is None:
            self.record_event("mfa_confirm_failed", user_id, "", False, "bad code")
            return False
        self.db.execute("UPDATE users SET last_totp_step = ? WHERE user_id = ?", (step, user_id))
        self.record_event("mfa_confirmed", user_id, "", True, "first valid code")
        return True

    def disable_totp(self, user_id: str) -> None:
        user_id = (user_id or "").strip().lower()
        self.db.execute(
            "UPDATE users SET totp_secret = NULL, last_totp_step = -1 WHERE user_id = ?",
            (user_id,))
        self.record_event("mfa_disabled", user_id, "", True, "second factor removed")

    def totp_enabled(self, user_id: str) -> bool:
        rows = self.db.query("SELECT totp_secret FROM users WHERE user_id = ?",
                             ((user_id or "").strip().lower(),))
        return bool(rows and rows[0]["totp_secret"])

    # ------------------------------------------------------------------ accounts
    def register(self, user_id: str, password: str) -> None:
        user_id = (user_id or "").strip().lower()
        if not user_id:
            raise ValueError("شناسه کاربر خالی است")
        problem = password_problem(password)
        if problem:
            raise ValueError(problem)
        existing = self.db.query("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
        if existing:
            raise ValueError("این شناسه قبلاً ثبت شده است")
        self.db.execute(
            "INSERT INTO users (user_id, password_hash, created_ts) VALUES (?, ?, ?)",
            (user_id, hash_password(password), int(self._clock())),
        )
        self.record_event("registered", user_id, "", True, "account created")

    def exists(self, user_id: str) -> bool:
        rows = self.db.query("SELECT 1 FROM users WHERE user_id = ?", ((user_id or "").lower(),))
        return bool(rows)

    # ------------------------------------------------------------------ audit trail
    def record_event(self, event: str, user_id: str = "", ip: str = "", ok: bool = True,
                     detail: str = "") -> None:
        """One row per authentication decision: who, from where, and whether it worked."""
        self.db.execute(
            "INSERT INTO auth_events (ts, event, user_id, ip, ok, detail) VALUES (?, ?, ?, ?, ?, ?)",
            (int(self._clock()), str(event), (user_id or "").strip().lower(), str(ip or ""),
             1 if ok else 0, str(detail or "")[:200]),
        )

    def recent_events(self, limit: int = 200) -> List[Dict[str, Any]]:
        """Newest first, in the shape the alert rules read (event, ts, user, ip, ok)."""
        rows = self.db.query(
            "SELECT ts, event, user_id, ip, ok, detail FROM auth_events ORDER BY id DESC LIMIT ?",
            (int(limit),),
        )
        return [{"ts": r["ts"], "event": r["event"], "user": r["user_id"], "ip": r["ip"],
                 "ok": bool(r["ok"]), "detail": r["detail"]} for r in rows]

    # ------------------------------------------------------------------- login
    def login(self, user_id: str, password: str, totp: Optional[str] = None,
              ip: str = "") -> str:
        """Password first, then TOTP when the account has a secret; every outcome is recorded.

        The second factor is enforced: once `totp_secret` is set, a login without a valid,
        unused code fails. A wrong code counts toward the same lockout as a wrong password,
        because otherwise the second factor is the cheaper one to guess.
        """
        user_id = (user_id or "").strip().lower()
        now = int(self._clock())
        rows = self.db.query(
            "SELECT password_hash, locked_until, failed_attempts, totp_secret, last_totp_step "
            "FROM users WHERE user_id = ?",
            (user_id,),
        )
        if not rows:
            # constant-ish work for unknown users so timing does not reveal existence
            verify_password(password, hash_password("dummy-password-for-timing", rounds=1000))
            self.record_event("login_failed", user_id, ip, False, "unknown user")
            raise PermissionError("شناسه یا رمز نادرست است")
        row = rows[0]
        if int(row["locked_until"]) > now:
            self.record_event("account_locked", user_id, ip, False, "locked")
            raise PermissionError("حساب موقتاً قفل است؛ بعداً تلاش کنید")
        if not verify_password(password, row["password_hash"]):
            attempts = int(row["failed_attempts"]) + 1
            lock_until = now + 15 * 60 if attempts >= 5 else 0
            self.db.execute(
                "UPDATE users SET failed_attempts = ?, locked_until = ? WHERE user_id = ?",
                (0 if lock_until else attempts, lock_until, user_id),
            )
            self.record_event("login_failed", user_id, ip, False, "bad password")
            if lock_until:
                self.record_event("account_locked", user_id, ip, False, "too many failures")
            raise PermissionError("شناسه یا رمز نادرست است")
        secret = row["totp_secret"]
        if secret:
            if not totp:
                self.record_event("login_failed", user_id, ip, False, "totp missing")
                raise PermissionError("کد تأیید دومرحله‌ای لازم است")
            step = self._verify_step(str(secret), totp, int(row["last_totp_step"]))
            if step is None:
                self.db.execute(
                    "UPDATE users SET failed_attempts = failed_attempts + 1 WHERE user_id = ?",
                    (user_id,))
                self.record_event("login_failed", user_id, ip, False, "totp invalid")
                raise PermissionError("کد دومرحله‌ای نادرست یا تکراری است")
            self.db.execute("UPDATE users SET last_totp_step = ? WHERE user_id = ?",
                            (step, user_id))
        self.db.execute(
            "UPDATE users SET failed_attempts = 0, locked_until = 0 WHERE user_id = ?", (user_id,)
        )
        self.record_event("login", user_id, ip, True, "mfa" if secret else "password")
        token = secrets.token_urlsafe(32)
        self.db.execute(
            "INSERT INTO sessions (token_hash, user_id, created_ts, expires_ts) VALUES (?, ?, ?, ?)",
            (session_hash(token), user_id, now, now + self.ttl),
        )
        return token

    # ------------------------------------------------------------------ sessions
    def authenticate(self, token: str) -> Dict[str, Any]:
        if not token:
            raise PermissionError("نشست نامعتبر است")
        rows = self.db.query(
            "SELECT user_id, expires_ts, revoked FROM sessions WHERE token_hash = ?",
            (session_hash(token),),
        )
        if not rows:
            raise PermissionError("نشست نامعتبر است")
        row = rows[0]
        if int(row["revoked"]) or int(row["expires_ts"]) <= int(self._clock()):
            raise PermissionError("نشست منقضی یا باطل شده است")
        return {"user_id": row["user_id"]}

    def logout(self, token: str) -> bool:
        rows = self.db.query("SELECT user_id FROM sessions WHERE token_hash = ?",
                             (session_hash(token),))
        changed = bool(self.db.execute(
            "UPDATE sessions SET revoked = 1 WHERE token_hash = ?", (session_hash(token),)
        ))
        if changed and rows:
            self.record_event("logout", rows[0]["user_id"], "", True, "session revoked")
        return changed

    def revoke_all(self, user_id: str) -> int:
        user_id = user_id.strip().lower()
        count = self.db.execute(
            "UPDATE sessions SET revoked = 1 WHERE user_id = ?", (user_id,))
        if count:
            self.record_event("session_revoked", user_id, "", True, f"{count} sessions")
        return count

    def rotate(self, token: str) -> str:
        """Issues a fresh token and revokes the old one: a stolen token dies on rotation."""
        who = self.authenticate(token)
        self.logout(token)
        return self.login_for(who["user_id"])

    def login_for(self, user_id: str) -> str:
        now = int(self._clock())
        token = secrets.token_urlsafe(32)
        self.db.execute(
            "INSERT INTO sessions (token_hash, user_id, created_ts, expires_ts) VALUES (?, ?, ?, ?)",
            (session_hash(token), user_id, now, now + self.ttl),
        )
        return token

    def active_sessions(self, user_id: str) -> List[Dict[str, Any]]:
        return self.db.query(
            "SELECT created_ts, expires_ts FROM sessions WHERE user_id = ? AND revoked = 0"
            " AND expires_ts > ? ORDER BY created_ts DESC",
            (user_id.strip().lower(), int(self._clock())),
        )
