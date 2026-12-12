"""Security-event alerting: turn the audit trail into something that wakes a human up.

Weakness W14 in the panel review is precise: the platform keeps a hash-chained audit trail, but
nothing watches it. A chain that is never verified and never read is a file, not a control - the
brute-force attempt, the disabled second factor and the tampered row are all in there and all
invisible.

This module is the missing link, and it is deliberately small: a pure function from records to
alerts, plus a delivery step whose transport is injected. Three decisions carry the design.

**The rule engine is a pure function.** `evaluate()` takes records, a clock value and a window and
returns alerts. No files, no sockets, no module-level counters, so the same input always gives the
same output and every threshold is testable from both sides without a server.

**The caller decides what a record is.** Only `event`/`type`, `ts`, `user`, `ip`, `ok` are read,
and unknown keys are ignored, so the same engine consumes audit rows from
`aurora.saas.customer_data`, auth events from `aurora.saas.auth`/`auth_store`, or a JSONL file the
caller read itself. Vault fail-closed (`aurora.saas.vault.CryptoUnavailable`) and a broken audit
chain have no emitter inside those modules, so the caller reports them as events - which is why
`chain_break_record()` and `vault_fail_closed_record()` exist here: a shared constructor beats
every caller inventing its own event name.

**Delivery is a list of callables.** `file_sink` appends JSONL; `webhook_sink` takes the poster as
an argument, so tests exercise the real formatting path while the HTTP call stays outside. The
default poster imports `urllib` inside the function body, so importing this module - which the test
suite does - never reaches for the network.

Deduplication is what makes alerting usable rather than muted: one alert per (rule, subject) inside
the window, carrying a count and the first/last timestamp. Without it a credential-stuffing run
becomes five hundred messages, the operator mutes the channel, and the platform is back to having
no alerting at all.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import (Any, Callable, Dict, Iterable, List, Mapping, Optional, Tuple, Union)

# ---------------------------------------------------------------- thresholds
# 900 s is the same cooldown `aurora.saas.auth.LOCKOUT_SECONDS` uses, so the failures that cause a
# lockout and the lockout itself land in one window instead of being split across two reports.
WINDOW_SECONDS = 900
FAILED_LOGIN_THRESHOLD = 5          # mirrors auth.LOCKOUT_THRESHOLD
RATE_LIMIT_THRESHOLD = 3

SEVERITIES: Tuple[str, ...] = ("info", "warning", "critical")
_SEVERITY_RANK = MappingProxyType({"critical": 0, "warning": 1, "info": 2})

RULE_FAILED_LOGINS = "failed_logins"
RULE_LOCKOUT = "lockout"
RULE_MFA_DISABLED = "mfa_disabled"
RULE_VAULT_FAIL_CLOSED = "vault_fail_closed"
RULE_AUDIT_CHAIN_BREAK = "audit_chain_break"
RULE_RATE_LIMIT = "rate_limit"

# Severity is a property of the rule, not of the alert, so two runs cannot disagree about how
# serious the same event was. A lockout, a disabled second factor, a refused vault write and a
# broken chain all mean "someone may already be inside"; a burst of 429s is noise until it is not.
RULE_SEVERITY = MappingProxyType({
    RULE_FAILED_LOGINS: "warning",
    RULE_LOCKOUT: "critical",
    RULE_MFA_DISABLED: "critical",
    RULE_VAULT_FAIL_CLOSED: "critical",
    RULE_AUDIT_CHAIN_BREAK: "critical",
    RULE_RATE_LIMIT: "info",
})

# ---------------------------------------------------------------- event vocabulary
# Event names are matched after normalisation (lower case, `-` and space to `_`), and both the
# dotted and the underscored spelling are accepted, because the audit trail and the auth modules
# were written at different times by different hands.
_FAILED_LOGIN_EVENTS = frozenset({
    "login_failed", "failed_login", "auth_login_failed", "auth.login_failed",
    "login.failed", "authentication_failed", "bad_password",
})
_LOGIN_EVENTS = frozenset({"login", "auth_login", "auth.login", "session_login"})
_LOCKOUT_EVENTS = frozenset({
    "account_locked", "account.locked", "lockout", "account_lockout", "auth_lockout",
    "auth.lockout", "login_locked",
})
_MFA_DISABLE_EVENTS = frozenset({
    "mfa_disabled", "mfa.disabled", "mfa_disable", "totp_disabled", "totp.disabled",
    "auth.mfa_disabled", "second_factor_disabled",
})
_VAULT_FAIL_CLOSED_EVENTS = frozenset({
    "vault_fail_closed", "vault.fail_closed", "vault_refused", "crypto_unavailable",
    "vault.crypto_unavailable", "sensitive_storage_refused",
})
_CHAIN_BREAK_EVENTS = frozenset({
    "audit_chain_broken", "audit.chain_broken", "audit_chain_break", "chain_break",
    "audit_verify_failed",
})
_RATE_LIMIT_EVENTS = frozenset({
    "rate_limited", "rate_limit", "rate_limit_rejected", "http_429", "http.429",
    "request_rejected",
})

_EVENT_RULES = MappingProxyType({
    **{name: RULE_FAILED_LOGINS for name in _FAILED_LOGIN_EVENTS},
    **{name: RULE_LOCKOUT for name in _LOCKOUT_EVENTS},
    **{name: RULE_MFA_DISABLED for name in _MFA_DISABLE_EVENTS},
    **{name: RULE_VAULT_FAIL_CLOSED for name in _VAULT_FAIL_CLOSED_EVENTS},
    **{name: RULE_AUDIT_CHAIN_BREAK for name in _CHAIN_BREAK_EVENTS},
    **{name: RULE_RATE_LIMIT for name in _RATE_LIMIT_EVENTS},
})


# ---------------------------------------------------------------- the alert
@dataclass(frozen=True)
class Alert:
    """One rule firing for one subject inside one window.

    Frozen on purpose: an alert that a sink can mutate is an alert that two sinks can disagree
    about. `count` is the number of matching records behind it, so a single alert still carries
    the volume of the attack instead of hiding it behind deduplication.
    """
    rule: str
    severity: str
    subject: str
    count: int
    first_ts: int
    last_ts: int
    message: str

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise ValueError(f"severity باید یکی از {SEVERITIES} باشد، نه {self.severity!r}")

    def to_dict(self) -> Dict[str, Any]:
        return {"rule": self.rule, "severity": self.severity, "subject": self.subject,
                "count": self.count, "first_ts": self.first_ts, "last_ts": self.last_ts,
                "message": self.message}

    def line(self) -> str:
        """One readable line for a terminal or a log file."""
        return f"[{self.severity}] {self.rule} · {self.subject}: {self.message} (n={self.count})"


@dataclass
class _Bucket:
    """Accumulator for one (rule, subject) pair: what deduplication actually needs."""
    count: int
    first_ts: int
    last_ts: int
    sample: Mapping[str, Any]


# ---------------------------------------------------------------- record helpers
def _event_name(record: Mapping[str, Any]) -> str:
    raw = record.get("event", record.get("type"))
    if raw is None:
        return ""
    return str(raw).strip().lower().replace("-", "_").replace(" ", "_")


def _record_ts(record: Mapping[str, Any]) -> Optional[int]:
    raw = record.get("ts")
    if raw is None:
        return None
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        return None


def _detail(record: Mapping[str, Any]) -> str:
    """A human hint from the record, including the `payload` shape the audit trail uses."""
    for source in (record, record.get("payload")):
        if not isinstance(source, Mapping):
            continue
        for key in ("reason", "detail", "message"):
            value = source.get(key)
            if value:
                return str(value)
    return ""


def _classify(record: Mapping[str, Any], name: str) -> Optional[str]:
    rule = _EVENT_RULES.get(name)
    if rule is not None:
        return rule
    # A generic login row that carries `ok: false` is a failed login; the audit trail records
    # outcomes rather than inventing one event name per outcome.
    if name in _LOGIN_EVENTS:
        ok = record.get("ok")
        if ok is not None and not ok:
            return RULE_FAILED_LOGINS
    return None


def _subject(record: Mapping[str, Any], rule: str) -> str:
    """Who the alert is about. An empty return means the record cannot be attributed."""
    if rule == RULE_RATE_LIMIT:
        # A rejection with no ip belongs to no client in particular, so it is not counted:
        # three unattributed rejections are not evidence of one abusive caller.
        ip = record.get("ip")
        return str(ip).strip() if ip else ""
    for key in ("user", "user_id", "ip"):
        value = record.get(key)
        if value:
            return str(value).strip()
    if rule == RULE_AUDIT_CHAIN_BREAK:
        return "audit_chain"
    if rule == RULE_VAULT_FAIL_CLOSED:
        return "vault"
    return "unknown"


def _minutes(window_seconds: int) -> int:
    return max(1, int(window_seconds) // 60)


def _message(rule: str, subject: str, count: int, window_seconds: int,
             sample: Mapping[str, Any]) -> str:
    minutes = _minutes(window_seconds)
    detail = _detail(sample)
    if rule == RULE_FAILED_LOGINS:
        return f"{count} ورود ناموفق برای «{subject}» در {minutes} دقیقه"
    if rule == RULE_LOCKOUT:
        return f"حساب «{subject}» پس از تلاش‌های ناموفق قفل شد"
    if rule == RULE_MFA_DISABLED:
        return f"تأیید دومرحله‌ای برای «{subject}» خاموش شد؛ اگر شما نبودید فوراً بررسی کنید"
    if rule == RULE_VAULT_FAIL_CLOSED:
        text = "گاوصندوق بسته عمل کرد: داده حساس ذخیره نشد (fail-closed)"
        return text + (f" — {detail}" if detail else "")
    if rule == RULE_AUDIT_CHAIN_BREAK:
        text = "زنجیره حسابرسی شکسته شد"
        index = sample.get("index")
        if index is not None:
            text += f" (اولین ردیف خراب: {index})"
        return text + (f" — {detail}" if detail else "")
    if rule == RULE_RATE_LIMIT:
        return f"{count} درخواست ردشده از {subject} در {minutes} دقیقه"
    return f"{rule} برای «{subject}»"


def evaluate(records: Iterable[Mapping[str, Any]], now_ts: int,
             window_seconds: int = WINDOW_SECONDS) -> List[Alert]:
    """Turn records into alerts. Pure: no I/O, no clock, no memory between calls.

    Every rule is bounded by the same window `(now_ts - window_seconds, now_ts]`, inclusive at the
    start, so re-running over a long log cannot resurrect an alert from last week and a record with
    a future timestamp (clock skew, a bad backfill) cannot fire early. Records with no usable `ts`
    are skipped rather than guessed at.

    Thresholds: >= 5 failed logins for one subject, >= 3 rate-limit rejections for one ip; any
    lockout, any MFA disable, any vault fail-closed and any broken chain fire on a single record.
    """
    now = int(now_ts)
    start = now - int(window_seconds)
    buckets: Dict[Tuple[str, str], _Bucket] = {}

    for record in records:
        if not isinstance(record, Mapping):
            continue
        name = _event_name(record)
        if not name:
            continue
        rule = _classify(record, name)
        if rule is None:
            continue
        ts = _record_ts(record)
        if ts is None or ts > now or ts < start:
            continue
        subject = _subject(record, rule)
        if not subject:
            continue
        key = (rule, subject)
        bucket = buckets.get(key)
        if bucket is None:
            buckets[key] = _Bucket(1, ts, ts, record)
        else:
            bucket.count += 1
            bucket.first_ts = min(bucket.first_ts, ts)
            bucket.last_ts = max(bucket.last_ts, ts)

    alerts: List[Alert] = []
    for (rule, subject), bucket in buckets.items():
        if rule == RULE_FAILED_LOGINS and bucket.count < FAILED_LOGIN_THRESHOLD:
            continue
        if rule == RULE_RATE_LIMIT and bucket.count < RATE_LIMIT_THRESHOLD:
            continue
        alerts.append(Alert(
            rule=rule,
            severity=RULE_SEVERITY[rule],
            subject=subject,
            count=bucket.count,
            first_ts=bucket.first_ts,
            last_ts=bucket.last_ts,
            message=_message(rule, subject, bucket.count, window_seconds, bucket.sample),
        ))

    # Deterministic order, most serious first: two runs over the same records must produce the
    # same list, otherwise a diff of yesterday's alerts against today's is meaningless.
    alerts.sort(key=lambda a: (_SEVERITY_RANK[a.severity], a.rule, a.subject))
    return alerts


# ---------------------------------------------------------------- caller-reported events
def chain_break_record(index: Optional[int] = None, ts: Optional[int] = None,
                       source: str = "audit") -> Dict[str, Any]:
    """The record a caller appends when `verify_chain()` returns a broken row index.

    `aurora.privacy.AuditLog.verify_chain()` and `aurora.saas.customer_data.AuditTrail.verify()`
    both report a position instead of raising, so the caller has to turn that into an event. Doing
    it here keeps the event name in one place.
    """
    record: Dict[str, Any] = {"event": "audit_chain_broken", "source": source,
                              "ts": int(time.time()) if ts is None else int(ts)}
    if index is not None:
        record["index"] = int(index)
    return record


def vault_fail_closed_record(reason: str = "", ts: Optional[int] = None) -> Dict[str, Any]:
    """The record a caller appends when the vault refuses to store sensitive data."""
    record: Dict[str, Any] = {"event": "vault_fail_closed",
                              "ts": int(time.time()) if ts is None else int(ts)}
    if reason:
        record["reason"] = str(reason)
    return record


# ---------------------------------------------------------------- transport
Sink = Callable[[Alert], Any]
Poster = Callable[[str, Dict[str, Any]], Any]


def _noop(alert: Alert) -> None:
    """A sink that is deliberately silent, for when no endpoint is configured."""
    return None


def file_sink(path: Union[str, Path]) -> Sink:
    """Append one JSON object per alert to `path`, creating the directory if needed.

    JSONL and not a rewritten array: an append is atomic enough for a single writer, a crash costs
    the last line rather than the whole file, and `tail -f` works. The file is created 0600 because
    alert subjects are account identifiers.
    """
    target = Path(path)

    def sink(alert: Alert) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.touch()
            os.chmod(target, 0o600)
        line = json.dumps(alert.to_dict(), ensure_ascii=False, sort_keys=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    return sink


def http_poster(timeout: float = 5.0) -> Poster:
    """The real poster, built on demand: `urllib` is imported inside so importing this module - and
    therefore importing the test suite - never pulls in a network stack."""
    def post(url: str, payload: Dict[str, Any]) -> int:
        import urllib.request

        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            url, data=body, method="POST",
            headers={"Content-Type": "application/json; charset=utf-8"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(getattr(response, "status", 200) or 0)

    return post


def webhook_sink(url: str = "", poster: Optional[Poster] = None) -> Sink:
    """POST each alert as JSON through `poster`, which is injected so tests stay offline.

    An empty url returns a no-op sink instead of raising: "no webhook configured" is a valid
    deployment, and a monitoring path that crashes because alerting is not set up is a monitoring
    path that hides the incident it was meant to report.
    """
    if not url:
        return _noop
    send = poster or http_poster()

    def sink(alert: Alert) -> None:
        send(url, alert.to_dict())

    return sink


def deliver(alerts: Iterable[Alert], sinks: Iterable[Sink]) -> int:
    """Hand every alert to every sink; return how many deliveries succeeded.

    One broken transport is isolated rather than fatal: a webhook that times out must not stop the
    local file from recording the alert. The return value is the honest report of what got out.
    """
    sink_list = list(sinks)
    delivered = 0
    for alert in alerts:
        for sink in sink_list:
            try:
                sink(alert)
            except Exception:      # noqa: BLE001 - a transport failure is data, not a crash
                continue
            delivered += 1
    return delivered
