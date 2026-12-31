"""OWASP-aligned auth hardening: rate limiting & signed account recovery tokens."""
from __future__ import annotations

import hashlib
import hmac
import time
from collections import defaultdict, deque
from typing import Deque, Dict


class SlidingWindowRateLimiter:
    """In-memory sliding-window rate limiter for login/API brute-force protection."""

    def __init__(self, max_attempts: int = 5, window_seconds: int = 60) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def allow(self, key: str, now: float | None = None) -> bool:
        t = now if now is not None else time.time()
        q = self._hits[key]
        cutoff = t - self.window_seconds
        while q and q[0] <= cutoff:
            q.popleft()
        if len(q) >= self.max_attempts:
            return False
        q.append(t)
        return True


def issue_recovery_token(user_id: str, secret: bytes, ttl_seconds: int = 900, now: int | None = None) -> str:
    exp = int((now if now is not None else time.time()) + ttl_seconds)
    msg = f"{user_id}|{exp}".encode("utf-8")
    sig = hmac.new(secret, msg, hashlib.sha256).hexdigest()
    return f"{user_id}.{exp}.{sig}"


def verify_recovery_token(token: str, secret: bytes, now: int | None = None) -> str | None:
    parts = token.split(".")
    if len(parts) != 3:
        return None
    user_id, exp_s, sig = parts
    try:
        exp = int(exp_s)
    except ValueError:
        return None
    t = int(now if now is not None else time.time())
    if t > exp:
        return None
    msg = f"{user_id}|{exp}".encode("utf-8")
    expected = hmac.new(secret, msg, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    return user_id
