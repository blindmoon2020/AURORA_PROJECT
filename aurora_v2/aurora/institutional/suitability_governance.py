"""Fail-closed suitability governance for the advisor pilot (pure stdlib, in-memory).

Pattern re-implementation, not a code copy: the design follows the governance
pattern documented in NEXORA's `docs/P3_SUITABILITY_GOVERNANCE_AND_EVIDENCE_DESIGN.md`
and its suitability domain modules (donor commit recorded in
`docs/DONOR_PROVENANCE.md`). No donor code was copied; names, structure and
wording here are original to AURORA_PROJECT.

What this module is
-------------------
An evidence workflow that decides only whether a suitability file may move
forward, and to whom:

  1. an exact, approved, in-scope policy revision must exist;
  2. consent must be active and bound to tenant, subject, purpose and policy;
  3. every required evidence kind must be present, verified, fresh and in scope;
  4. contradictions between verified facts are never averaged or resolved here;
  5. a passing automated check opens a *human review case*, nothing more;
  6. every state transition is appended to a tenant-scoped hash-linked ledger.

What it is not
--------------
* It never recommends an investment, authorises an allocation, or authorises
  execution. The three authority flags on `SuitabilityAssessment` are hard-coded
  false and validated as such.
* It does not authenticate reviewers or establish their real-world authority;
  reviewer ids, roles and sign-offs are descriptive metadata supplied by the
  caller.
* The ledger is an in-memory tamper-evident chain (SHA-256 hash links). It is
  not a digital signature, trusted timestamp, external anchor, or protection
  against a party able to rewrite the whole chain. Durable append-only storage
  and external anchoring remain a separate backlog item (P0-04 / P1-01).
* It stores opaque references and digests only; raw personal or financial data
  must not be placed in ledger events.
* Passing tests here do not establish legal compliance, psychometric validity
  or production suitability. Synthetic fixtures only until the pilot's legal
  and data gates are signed off.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import Enum
import hashlib
import json
import re


_SHA256_RE = re.compile(r"[0-9a-f]{64}")
GENESIS = "0" * 64


def _text(value: object, field: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")


def _aware(value: object, field: str) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be a timezone-aware datetime")


def _digest(value: object, field: str) -> None:
    if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
        raise ValueError(f"{field} must be a lowercase SHA-256 hex digest")


def _text_tuple(value: object, field: str, *, allow_empty: bool = False) -> None:
    if not isinstance(value, tuple) or any(not isinstance(x, str) or not x.strip() for x in value):
        raise ValueError(f"{field} must be a tuple of non-empty strings")
    if not allow_empty and not value:
        raise ValueError(f"{field} must not be empty")
    if len(set(value)) != len(value):
        raise ValueError(f"{field} must not contain duplicates")


def _canonical(payload: object) -> bytes:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Tamper-evident ledger
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LedgerEvent:
    """One append-only, hash-linked audit event (opaque references only)."""

    seq: int
    event_id: str
    tenant: str
    aggregate: str
    kind: str
    actor: str
    at: datetime
    payload_hash: str
    prev_hash: str
    digest: str

    def __post_init__(self) -> None:
        if type(self.seq) is not int or self.seq < 1:
            raise ValueError("seq must be a positive integer")
        for field in ("event_id", "tenant", "aggregate", "kind", "actor"):
            _text(getattr(self, field), field)
        _aware(self.at, "at")
        _digest(self.payload_hash, "payload_hash")
        _digest(self.prev_hash, "prev_hash")
        _digest(self.digest, "digest")


def _ledger_material(
    *, seq: int, event_id: str, tenant: str, aggregate: str, kind: str,
    actor: str, at: datetime, payload_hash: str, prev_hash: str,
) -> bytes:
    return _canonical({
        "seq": seq, "event_id": event_id, "tenant": tenant, "aggregate": aggregate,
        "kind": kind, "actor": actor, "at": at.isoformat(),
        "payload_hash": payload_hash, "prev_hash": prev_hash,
    })


def _ledger_digest(**fields: object) -> str:
    return hashlib.sha256(_ledger_material(**fields)).hexdigest()


def append_ledger_event(
    ledger: tuple[LedgerEvent, ...],
    *,
    event_id: str,
    tenant: str,
    aggregate: str,
    kind: str,
    actor: str,
    at: datetime,
    payload_hash: str,
) -> tuple[LedgerEvent, ...]:
    """Return a new ledger tuple; existing events are never mutated."""
    if not isinstance(ledger, tuple) or any(not isinstance(e, LedgerEvent) for e in ledger):
        raise TypeError("ledger must be an immutable tuple of LedgerEvent")
    for field, value in (
        ("event_id", event_id), ("tenant", tenant), ("aggregate", aggregate),
        ("kind", kind), ("actor", actor),
    ):
        _text(value, field)
    _aware(at, "at")
    _digest(payload_hash, "payload_hash")
    if ledger:
        ok, reason = verify_ledger(ledger)
        if not ok:
            raise ValueError(f"cannot extend invalid ledger: {reason}")
        if any(event.tenant != tenant for event in ledger):
            raise ValueError("ledger_tenant_mismatch")
        if at < ledger[-1].at:
            raise ValueError("ledger_time_must_not_go_backwards")
        prev_hash = ledger[-1].digest
    else:
        prev_hash = GENESIS
    if any(event.event_id == event_id for event in ledger):
        raise ValueError("duplicate_ledger_event_id")
    fields = dict(
        seq=len(ledger) + 1, event_id=event_id, tenant=tenant, aggregate=aggregate,
        kind=kind, actor=actor, at=at, payload_hash=payload_hash, prev_hash=prev_hash,
    )
    return ledger + (LedgerEvent(**fields, digest=_ledger_digest(**fields)),)


def ledger_event_digest(event: LedgerEvent) -> str:
    """Recompute the SHA-256 digest of one event from its own fields.

    Shared with durable storage so persisted rows are verified with exactly the
    same canonical material that sealed the in-memory chain.
    """
    if not isinstance(event, LedgerEvent):
        raise TypeError("event must be a LedgerEvent")
    return _ledger_digest(
        seq=event.seq, event_id=event.event_id, tenant=event.tenant,
        aggregate=event.aggregate, kind=event.kind, actor=event.actor,
        at=event.at, payload_hash=event.payload_hash, prev_hash=event.prev_hash,
    )


def verify_ledger(ledger: tuple[LedgerEvent, ...]) -> tuple[bool, str | None]:
    """Check sequence, tenant scope, hash links, timing and every digest."""
    if not isinstance(ledger, tuple) or any(not isinstance(e, LedgerEvent) for e in ledger):
        return False, "ledger_must_be_a_tuple_of_LedgerEvent"
    seen: set[str] = set()
    tenant: str | None = None
    prev_hash = GENESIS
    previous_at: datetime | None = None
    for expected_seq, event in enumerate(ledger, start=1):
        if event.seq != expected_seq:
            return False, "ledger_sequence_mismatch"
        if event.event_id in seen:
            return False, "duplicate_ledger_event_id"
        seen.add(event.event_id)
        if tenant is None:
            tenant = event.tenant
        elif event.tenant != tenant:
            return False, "ledger_tenant_mismatch"
        if event.prev_hash != prev_hash:
            return False, "ledger_previous_hash_mismatch"
        if previous_at is not None and event.at < previous_at:
            return False, "ledger_time_not_monotonic"
        recomputed = _ledger_digest(
            seq=event.seq, event_id=event.event_id, tenant=event.tenant,
            aggregate=event.aggregate, kind=event.kind, actor=event.actor,
            at=event.at, payload_hash=event.payload_hash, prev_hash=event.prev_hash,
        )
        if recomputed != event.digest:
            return False, "ledger_event_hash_mismatch"
        prev_hash = event.digest
        previous_at = event.at
    return True, None


# ---------------------------------------------------------------------------
# Policy revisions
# ---------------------------------------------------------------------------


class PolicyStage(str, Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    RETIRED = "retired"


class PolicyLookupError(ValueError):
    """The exact policy revision is missing, ambiguous, unapproved or out of scope."""


@dataclass(frozen=True, slots=True)
class PolicySignoff:
    """Descriptive approval metadata; not a cryptographic or legal proof."""

    approver_id: str
    role: str
    signed_at: datetime
    approved: bool = True

    def __post_init__(self) -> None:
        _text(self.approver_id, "approver_id")
        _text(self.role, "role")
        _aware(self.signed_at, "signed_at")
        if type(self.approved) is not bool:
            raise ValueError("approved must be a boolean")


@dataclass(frozen=True, slots=True)
class PolicyRevision:
    policy_id: str
    version: str
    jurisdiction: str
    valid_from: datetime
    valid_until: datetime | None
    owner_id: str
    purposes: tuple[str, ...]
    required_document_kinds: tuple[str, ...]
    document_text: str
    document_sha256: str
    stage: PolicyStage = PolicyStage.DRAFT
    signoffs: tuple[PolicySignoff, ...] = ()

    def __post_init__(self) -> None:
        for field in ("policy_id", "version", "jurisdiction", "owner_id"):
            _text(getattr(self, field), field)
        _aware(self.valid_from, "valid_from")
        if self.valid_until is not None:
            _aware(self.valid_until, "valid_until")
            if self.valid_until <= self.valid_from:
                raise ValueError("valid_until must be later than valid_from")
        _text_tuple(self.purposes, "purposes")
        _text_tuple(self.required_document_kinds, "required_document_kinds", allow_empty=True)
        _text(self.document_text, "document_text")
        _digest(self.document_sha256, "document_sha256")
        if _sha256_text(self.document_text) != self.document_sha256:
            raise ValueError("policy_document_digest_mismatch")
        if not isinstance(self.stage, PolicyStage):
            raise ValueError("stage must be a PolicyStage")
        if not isinstance(self.signoffs, tuple) or any(
            not isinstance(item, PolicySignoff) for item in self.signoffs
        ):
            raise ValueError("signoffs must be a tuple of PolicySignoff")
        approvers = [item.approver_id for item in self.signoffs]
        if len(set(approvers)) != len(approvers):
            raise ValueError("signoff approvers must be unique")

    @property
    def has_independent_signoff(self) -> bool:
        return any(
            item.approved and item.approver_id != self.owner_id for item in self.signoffs
        )

    def is_usable(self, *, purpose: str, at: datetime) -> bool:
        _text(purpose, "purpose")
        _aware(at, "at")
        return (
            self.stage is PolicyStage.ACTIVE
            and self.has_independent_signoff
            and all(item.signed_at <= at for item in self.signoffs if item.approved)
            and purpose in self.purposes
            and self.valid_from <= at
            and (self.valid_until is None or at < self.valid_until)
        )


def pick_policy(
    revisions: tuple[PolicyRevision, ...],
    *,
    policy_id: str,
    version: str,
    jurisdiction: str,
    purpose: str,
    at: datetime,
) -> PolicyRevision:
    """Return the one exact usable revision; never fall back to another version."""
    for field, value in (
        ("policy_id", policy_id), ("version", version),
        ("jurisdiction", jurisdiction), ("purpose", purpose),
    ):
        _text(value, field)
    _aware(at, "at")
    if not isinstance(revisions, tuple) or any(
        not isinstance(item, PolicyRevision) for item in revisions
    ):
        raise TypeError("revisions must be a tuple of PolicyRevision")
    matches = [
        item for item in revisions
        if item.policy_id == policy_id and item.version == version
    ]
    if len(matches) != 1:
        raise PolicyLookupError("policy_revision_missing_or_ambiguous")
    selected = matches[0]
    if selected.jurisdiction != jurisdiction:
        raise PolicyLookupError("policy_jurisdiction_mismatch")
    if not selected.is_usable(purpose=purpose, at=at):
        raise PolicyLookupError("policy_not_active_approved_or_in_scope")
    return selected


# ---------------------------------------------------------------------------
# Consent
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ConsentGrant:
    consent_id: str
    tenant: str
    subject: str
    purpose: str
    categories: tuple[str, ...]
    notice_version: str
    locale: str
    policy_id: str
    policy_version: str
    granted_at: datetime
    granted_by: str
    revoked_at: datetime | None = None
    revoked_by: str | None = None

    def __post_init__(self) -> None:
        for field in (
            "consent_id", "tenant", "subject", "purpose", "notice_version",
            "locale", "policy_id", "policy_version", "granted_by",
        ):
            _text(getattr(self, field), field)
        _text_tuple(self.categories, "categories")
        _aware(self.granted_at, "granted_at")
        if self.revoked_at is None and self.revoked_by is not None:
            raise ValueError("revoked_by requires revoked_at")
        if self.revoked_at is not None:
            _aware(self.revoked_at, "revoked_at")
            _text(self.revoked_by or "", "revoked_by")
            if self.revoked_at < self.granted_at:
                raise ValueError("revoked_at cannot precede granted_at")


def consent_active(
    consent: ConsentGrant,
    *,
    tenant: str,
    subject: str,
    purpose: str,
    policy_id: str,
    policy_version: str,
    at: datetime,
) -> bool:
    """True only for an unrevoked grant bound to the exact scope and policy."""
    if not isinstance(consent, ConsentGrant):
        raise TypeError("consent must be a ConsentGrant")
    _aware(at, "at")
    return (
        consent.tenant == tenant
        and consent.subject == subject
        and consent.purpose == purpose
        and consent.policy_id == policy_id
        and consent.policy_version == policy_version
        and consent.granted_at <= at
        and (consent.revoked_at is None or at < consent.revoked_at)
    )


def withdraw_consent(consent: ConsentGrant, *, at: datetime, by: str) -> ConsentGrant:
    """Return a revoked snapshot; the original grant object is unchanged."""
    if not isinstance(consent, ConsentGrant):
        raise TypeError("consent must be a ConsentGrant")
    _aware(at, "at")
    _text(by, "by")
    if consent.revoked_at is not None:
        raise ValueError("consent_already_revoked")
    if at < consent.granted_at:
        raise ValueError("revoked_at cannot precede granted_at")
    return replace(consent, revoked_at=at, revoked_by=by)


# ---------------------------------------------------------------------------
# Evidence and contradictions
# ---------------------------------------------------------------------------


class Verification(str, Enum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    REJECTED = "rejected"


class Check(str, Enum):
    PASS = "pass"
    BLOCK = "block"


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    evidence_id: str
    tenant: str
    subject: str
    kind: str
    purpose: str
    source: str
    acquisition: str
    collected_at: datetime
    observed_at: datetime
    sha256: str
    state: Verification
    verifier_id: str | None = None
    valid_from: datetime | None = None
    expires_at: datetime | None = None
    jurisdiction: str | None = None
    locale: str | None = None

    def __post_init__(self) -> None:
        for field in (
            "evidence_id", "tenant", "subject", "kind", "purpose",
            "source", "acquisition",
        ):
            _text(getattr(self, field), field)
        _aware(self.collected_at, "collected_at")
        _aware(self.observed_at, "observed_at")
        for field in ("valid_from", "expires_at"):
            value = getattr(self, field)
            if value is not None:
                _aware(value, field)
        if (
            self.valid_from is not None and self.expires_at is not None
            and self.expires_at <= self.valid_from
        ):
            raise ValueError("expires_at must be later than valid_from")
        _digest(self.sha256, "sha256")
        if not isinstance(self.state, Verification):
            raise ValueError("state must be a Verification")
        if self.state is Verification.VERIFIED:
            _text(self.verifier_id or "", "verifier_id")
        elif self.verifier_id is not None:
            _text(self.verifier_id, "verifier_id")
        for field in ("jurisdiction", "locale"):
            value = getattr(self, field)
            if value is not None:
                _text(value, field)


def inspect_evidence(
    item: EvidenceItem,
    *,
    tenant: str,
    subject: str,
    purpose: str,
    at: datetime,
    max_age: timedelta | None = None,
    jurisdiction: str | None = None,
) -> tuple[Check, tuple[str, ...]]:
    """Provenance, verification and freshness check; returns all reasons on block."""
    if not isinstance(item, EvidenceItem):
        raise TypeError("item must be an EvidenceItem")
    _aware(at, "at")
    for field, value in (("tenant", tenant), ("subject", subject), ("purpose", purpose)):
        _text(value, field)
    if max_age is not None and (not isinstance(max_age, timedelta) or max_age < timedelta(0)):
        raise ValueError("max_age must be a non-negative timedelta or None")
    reasons: list[str] = []
    if item.tenant != tenant:
        reasons.append("evidence_tenant_mismatch")
    if item.subject != subject:
        reasons.append("evidence_subject_mismatch")
    if item.purpose != purpose:
        reasons.append("evidence_purpose_mismatch")
    if item.state is not Verification.VERIFIED:
        reasons.append("evidence_not_verified")
    if item.collected_at > at or item.observed_at > at:
        reasons.append("evidence_future_dated")
    if item.valid_from is not None and item.valid_from > at:
        reasons.append("evidence_not_yet_valid")
    if item.expires_at is not None and at >= item.expires_at:
        reasons.append("evidence_expired")
    if max_age is not None and at - item.observed_at > max_age:
        reasons.append("evidence_stale")
    if jurisdiction is not None:
        _text(jurisdiction, "jurisdiction")
        if item.jurisdiction != jurisdiction:
            reasons.append("evidence_jurisdiction_mismatch")
    if reasons:
        return Check.BLOCK, tuple(reasons)
    return Check.PASS, ()


@dataclass(frozen=True, slots=True)
class Assertion:
    """A caller-normalised fact linked to the evidence it came from."""

    evidence: EvidenceItem
    claim: str
    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.evidence, EvidenceItem):
            raise TypeError("evidence must be an EvidenceItem")
        _text(self.claim, "claim")
        _text(self.value, "value")


class ConflictKind(str, Enum):
    UNASSESSED = "unassessed"
    CLEAR = "clear"
    CONFLICT = "conflict"
    INVALID_EVIDENCE = "invalid_evidence"


@dataclass(frozen=True, slots=True)
class ConflictGroup:
    claim: str
    evidence_ids: tuple[str, ...]
    distinct_values: int


@dataclass(frozen=True, slots=True)
class ConflictReport:
    kind: ConflictKind
    groups: tuple[ConflictGroup, ...]
    rejected: tuple[tuple[str, tuple[str, ...]], ...]


def find_conflicts(
    assertions: tuple[Assertion, ...],
    *,
    tenant: str,
    subject: str,
    purpose: str,
    at: datetime,
    max_age: timedelta | None = None,
    jurisdiction: str | None = None,
) -> ConflictReport:
    """Exact-equality conflict detection over valid assertions; never picks a winner."""
    if not isinstance(assertions, tuple) or any(
        not isinstance(item, Assertion) for item in assertions
    ):
        raise TypeError("assertions must be a tuple of Assertion")
    if not assertions:
        return ConflictReport(ConflictKind.UNASSESSED, (), ())
    grouped: dict[str, dict[str, set[str]]] = {}
    rejected: list[tuple[str, tuple[str, ...]]] = []
    for assertion in assertions:
        check, reasons = inspect_evidence(
            assertion.evidence, tenant=tenant, subject=subject, purpose=purpose,
            at=at, max_age=max_age, jurisdiction=jurisdiction,
        )
        if check is Check.BLOCK:
            rejected.append((assertion.evidence.evidence_id, reasons))
            continue
        grouped.setdefault(assertion.claim, {}).setdefault(assertion.value, set()).add(
            assertion.evidence.evidence_id
        )
    conflicts: list[ConflictGroup] = []
    for claim in sorted(grouped):
        values = grouped[claim]
        if len(values) > 1:
            ids = tuple(sorted({eid for bucket in values.values() for eid in bucket}))
            conflicts.append(ConflictGroup(claim, ids, len(values)))
    rejected_result = tuple(sorted(rejected, key=lambda pair: pair[0]))
    conflict_result = tuple(conflicts)
    if rejected_result:
        kind = ConflictKind.INVALID_EVIDENCE
    elif conflict_result:
        kind = ConflictKind.CONFLICT
    else:
        kind = ConflictKind.CLEAR
    return ConflictReport(kind, conflict_result, rejected_result)


# ---------------------------------------------------------------------------
# Human review and appeals
# ---------------------------------------------------------------------------


class VerdictKind(str, Enum):
    APPROVE = "approve"
    REJECT = "reject"


class CaseStage(str, Enum):
    OPEN = "open"
    APPROVED = "approved"
    REJECTED = "rejected"
    APPEALED = "appealed"


@dataclass(frozen=True, slots=True)
class ReviewVerdict:
    reviewer_id: str
    reviewer_role: str
    verdict: VerdictKind
    rationale: str
    at: datetime

    def __post_init__(self) -> None:
        _text(self.reviewer_id, "reviewer_id")
        _text(self.reviewer_role, "reviewer_role")
        _text(self.rationale, "rationale")
        if not isinstance(self.verdict, VerdictKind):
            raise ValueError("verdict must be a VerdictKind")
        _aware(self.at, "at")


@dataclass(frozen=True, slots=True)
class AppealRecord:
    appeal_id: str
    case_id: str
    appellant_id: str
    rationale: str
    at: datetime

    def __post_init__(self) -> None:
        for field in ("appeal_id", "case_id", "appellant_id", "rationale"):
            _text(getattr(self, field), field)
        _aware(self.at, "at")


@dataclass(frozen=True, slots=True)
class ReviewCase:
    case_id: str
    tenant: str
    subject: str
    purpose: str
    policy_id: str
    policy_version: str
    evidence_ids: tuple[str, ...]
    opened_by: str
    opened_at: datetime
    prior_case_id: str | None = None
    barred_reviewers: tuple[str, ...] = ()
    evidence_editors: tuple[str, ...] = ()
    stage: CaseStage = CaseStage.OPEN
    verdict: ReviewVerdict | None = None
    appeal: AppealRecord | None = None

    def __post_init__(self) -> None:
        for field in (
            "case_id", "tenant", "subject", "purpose", "policy_id",
            "policy_version", "opened_by",
        ):
            _text(getattr(self, field), field)
        _aware(self.opened_at, "opened_at")
        if self.prior_case_id is not None:
            _text(self.prior_case_id, "prior_case_id")
            if self.prior_case_id == self.case_id:
                raise ValueError("prior_case_id must differ from case_id")
        _text_tuple(self.evidence_ids, "evidence_ids", allow_empty=True)
        _text_tuple(self.barred_reviewers, "barred_reviewers", allow_empty=True)
        _text_tuple(self.evidence_editors, "evidence_editors", allow_empty=True)
        if not isinstance(self.stage, CaseStage):
            raise ValueError("stage must be a CaseStage")
        if self.verdict is not None and not isinstance(self.verdict, ReviewVerdict):
            raise ValueError("verdict must be a ReviewVerdict or None")
        if self.appeal is not None and not isinstance(self.appeal, AppealRecord):
            raise ValueError("appeal must be an AppealRecord or None")
        if self.stage is CaseStage.OPEN:
            if self.verdict is not None or self.appeal is not None:
                raise ValueError("open case cannot carry a verdict or appeal")
        elif self.stage is CaseStage.APPROVED:
            if (
                self.verdict is None or self.verdict.verdict is not VerdictKind.APPROVE
                or self.appeal is not None
            ):
                raise ValueError("approved case requires one approval verdict and no appeal")
            if self.verdict.at < self.opened_at:
                raise ValueError("verdict cannot precede case opening")
        elif self.stage is CaseStage.REJECTED:
            if (
                self.verdict is None or self.verdict.verdict is not VerdictKind.REJECT
                or self.appeal is not None
            ):
                raise ValueError("rejected case requires one rejection verdict and no appeal")
            if self.verdict.at < self.opened_at:
                raise ValueError("verdict cannot precede case opening")
        elif self.stage is CaseStage.APPEALED:
            if self.verdict is None or self.appeal is None:
                raise ValueError("appealed case must preserve its verdict and appeal record")
            if self.appeal.case_id != self.case_id:
                raise ValueError("appeal record must reference this case")
            if self.verdict.at < self.opened_at:
                raise ValueError("verdict cannot precede case opening")
            if self.appeal.at < self.verdict.at:
                raise ValueError("appeal cannot precede the verdict")


def record_verdict(
    case: ReviewCase,
    *,
    reviewer_id: str,
    reviewer_role: str,
    verdict: VerdictKind,
    rationale: str,
    at: datetime,
) -> ReviewCase:
    """Return a new case snapshot with an immutable verdict; separation of duties enforced."""
    if not isinstance(case, ReviewCase):
        raise TypeError("case must be a ReviewCase")
    if case.stage is not CaseStage.OPEN:
        raise ValueError("review_case_is_not_open")
    _text(reviewer_id, "reviewer_id")
    if reviewer_id == case.opened_by:
        raise ValueError("reviewer_cannot_decide_own_case")
    if reviewer_id in case.evidence_editors:
        raise ValueError("reviewer_cannot_decide_case_with_own_evidence_edit")
    if reviewer_id in case.barred_reviewers:
        raise ValueError("reviewer_is_barred_from_this_case")
    event = ReviewVerdict(
        reviewer_id=reviewer_id, reviewer_role=reviewer_role, verdict=verdict,
        rationale=rationale, at=at,
    )
    stage = CaseStage.APPROVED if verdict is VerdictKind.APPROVE else CaseStage.REJECTED
    return replace(case, stage=stage, verdict=event)


def file_appeal(
    case: ReviewCase,
    *,
    appeal_id: str,
    appellant_id: str,
    rationale: str,
    at: datetime,
) -> ReviewCase:
    """Append an appeal snapshot; the original verdict is preserved."""
    if not isinstance(case, ReviewCase):
        raise TypeError("case must be a ReviewCase")
    if case.stage not in (CaseStage.APPROVED, CaseStage.REJECTED):
        raise ValueError("only_a_decided_case_can_be_appealed")
    if case.verdict is not None and at < case.verdict.at:
        raise ValueError("appeal cannot precede the verdict")
    event = AppealRecord(
        appeal_id=appeal_id, case_id=case.case_id, appellant_id=appellant_id,
        rationale=rationale, at=at,
    )
    return replace(case, stage=CaseStage.APPEALED, appeal=event)


def open_rereview(
    previous: ReviewCase,
    *,
    case_id: str,
    opened_by: str,
    at: datetime,
) -> ReviewCase:
    """Open a linked fresh case; every earlier reviewer stays barred."""
    if not isinstance(previous, ReviewCase):
        raise TypeError("previous must be a ReviewCase")
    if previous.stage is not CaseStage.APPEALED or previous.appeal is None:
        raise ValueError("appeal_record_required_for_rereview")
    _text(case_id, "case_id")
    _text(opened_by, "opened_by")
    _aware(at, "at")
    if case_id == previous.case_id:
        raise ValueError("rereview_requires_a_new_case_id")
    if at < previous.appeal.at:
        raise ValueError("rereview_case_cannot_precede_appeal")
    if previous.verdict is None:
        raise ValueError("appealed_case_must_carry_a_verdict")
    barred = tuple(sorted(set(previous.barred_reviewers) | {previous.verdict.reviewer_id}))
    return ReviewCase(
        case_id=case_id, tenant=previous.tenant, subject=previous.subject,
        purpose=previous.purpose, policy_id=previous.policy_id,
        policy_version=previous.policy_version, evidence_ids=previous.evidence_ids,
        opened_by=opened_by, opened_at=at, prior_case_id=previous.case_id,
        barred_reviewers=barred, evidence_editors=previous.evidence_editors,
    )


# ---------------------------------------------------------------------------
# Assessment orchestration
# ---------------------------------------------------------------------------


class Outcome(str, Enum):
    POLICY_BLOCKED = "blocked_policy_not_approved"
    CONSENT_BLOCKED = "blocked_no_valid_consent"
    EVIDENCE_BLOCKED = "blocked_evidence_invalid"
    CONFLICT_REVIEW = "conflict_requires_review"
    HUMAN_REVIEW = "pending_human_review"


def _assessment_payload_hash(
    outcome: Outcome, policy_id: str, policy_version: str,
    evidence_ids: tuple[str, ...], reasons: tuple[str, ...],
) -> str:
    return hashlib.sha256(_canonical({
        "outcome": outcome.value, "policy_id": policy_id,
        "policy_version": policy_version, "evidence_ids": list(evidence_ids),
        "reasons": list(reasons),
    })).hexdigest()


@dataclass(frozen=True, slots=True)
class SuitabilityAssessment:
    """Result of the automated gate. Authority flags are always false."""

    assessment_id: str
    tenant: str
    subject: str
    purpose: str
    outcome: Outcome
    policy_id: str
    policy_version: str
    evidence_ids: tuple[str, ...]
    reasons: tuple[str, ...]
    review_case: ReviewCase | None
    ledger: tuple[LedgerEvent, ...]
    investment_recommendation: bool = False
    allocation_authorized: bool = False
    execution_authorized: bool = False

    def __post_init__(self) -> None:
        for field in (
            "assessment_id", "tenant", "subject", "purpose", "policy_id", "policy_version",
        ):
            _text(getattr(self, field), field)
        if not isinstance(self.outcome, Outcome):
            raise ValueError("outcome must be an Outcome")
        _text_tuple(self.evidence_ids, "evidence_ids", allow_empty=True)
        _text_tuple(self.reasons, "reasons")
        for field in ("investment_recommendation", "allocation_authorized", "execution_authorized"):
            if type(getattr(self, field)) is not bool or getattr(self, field):
                raise ValueError("assessment_cannot_grant_advice_allocation_or_execution_authority")
        if not isinstance(self.ledger, tuple) or any(
            not isinstance(event, LedgerEvent) for event in self.ledger
        ) or not self.ledger:
            raise ValueError("ledger must be a non-empty tuple of LedgerEvent")
        ok, reason = verify_ledger(self.ledger)
        if not ok:
            raise ValueError(f"assessment_ledger_invalid:{reason}")
        if any(event.tenant != self.tenant for event in self.ledger):
            raise ValueError("assessment_ledger_tenant_mismatch")
        if any(event.aggregate != self.assessment_id for event in self.ledger):
            raise ValueError("assessment_ledger_aggregate_mismatch")
        if self.ledger[0].kind != f"suitability.assessment.{self.outcome.value}":
            raise ValueError("assessment_ledger_outcome_mismatch")
        if self.ledger[0].payload_hash != _assessment_payload_hash(
            self.outcome, self.policy_id, self.policy_version, self.evidence_ids, self.reasons
        ):
            raise ValueError("assessment_ledger_payload_digest_mismatch")
        if any(
            not event.kind.startswith("suitability.review.") for event in self.ledger[1:]
        ):
            raise ValueError("assessment_ledger_followup_kind_invalid")
        needs_case = self.outcome in (Outcome.HUMAN_REVIEW, Outcome.CONFLICT_REVIEW)
        if needs_case != (self.review_case is not None):
            raise ValueError("review_case_presence_must_match_outcome")
        if self.review_case is not None:
            expected = (
                ("tenant", self.tenant), ("subject", self.subject),
                ("purpose", self.purpose), ("policy_id", self.policy_id),
                ("policy_version", self.policy_version),
                ("evidence_ids", self.evidence_ids),
            )
            if any(getattr(self.review_case, field) != value for field, value in expected):
                raise ValueError("assessment_review_case_scope_mismatch")


def _close(
    *, assessment_id: str, tenant: str, subject: str, purpose: str,
    outcome: Outcome, policy_id: str, policy_version: str,
    evidence_ids: tuple[str, ...], reasons: tuple[str, ...],
    review_case: ReviewCase | None, ledger: tuple[LedgerEvent, ...],
    at: datetime, actor: str,
) -> SuitabilityAssessment:
    chain = append_ledger_event(
        ledger,
        event_id=f"{assessment_id}:{len(ledger) + 1}",
        tenant=tenant, aggregate=assessment_id,
        kind=f"suitability.assessment.{outcome.value}",
        actor=actor, at=at,
        payload_hash=_assessment_payload_hash(
            outcome, policy_id, policy_version, evidence_ids, reasons
        ),
    )
    return SuitabilityAssessment(
        assessment_id=assessment_id, tenant=tenant, subject=subject, purpose=purpose,
        outcome=outcome, policy_id=policy_id, policy_version=policy_version,
        evidence_ids=evidence_ids, reasons=reasons, review_case=review_case, ledger=chain,
    )


def evaluate_suitability(
    *,
    assessment_id: str,
    tenant: str,
    subject: str,
    purpose: str,
    policy_id: str,
    policy_version: str,
    jurisdiction: str,
    revisions: tuple[PolicyRevision, ...],
    consent: ConsentGrant | None,
    evidence: tuple[EvidenceItem, ...],
    assertions: tuple[Assertion, ...],
    at: datetime,
    case_id: str,
    opened_by: str,
    actor: str,
    ledger: tuple[LedgerEvent, ...] = (),
    max_age: timedelta | None = None,
) -> SuitabilityAssessment:
    """Run the fail-closed gate. A passing result only opens human review."""
    for field, value in (
        ("assessment_id", assessment_id), ("tenant", tenant), ("subject", subject),
        ("purpose", purpose), ("policy_id", policy_id), ("policy_version", policy_version),
        ("jurisdiction", jurisdiction), ("case_id", case_id),
        ("opened_by", opened_by), ("actor", actor),
    ):
        _text(value, field)
    _aware(at, "at")
    if not isinstance(evidence, tuple) or any(
        not isinstance(item, EvidenceItem) for item in evidence
    ):
        raise TypeError("evidence must be a tuple of EvidenceItem")
    if len({item.evidence_id for item in evidence}) != len(evidence):
        raise ValueError("duplicate_evidence_id")
    if not isinstance(assertions, tuple) or any(
        not isinstance(item, Assertion) for item in assertions
    ):
        raise TypeError("assertions must be a tuple of Assertion")
    if consent is not None and not isinstance(consent, ConsentGrant):
        raise TypeError("consent must be a ConsentGrant or None")
    by_id = {item.evidence_id: item for item in evidence}
    if any(by_id.get(item.evidence.evidence_id) != item.evidence for item in assertions):
        raise ValueError("assertion_evidence_must_match_the_assessment_snapshot")
    evidence_ids = tuple(sorted(by_id))

    def blocked(outcome: Outcome, reasons: tuple[str, ...], pid: str, pver: str) -> SuitabilityAssessment:
        return _close(
            assessment_id=assessment_id, tenant=tenant, subject=subject, purpose=purpose,
            outcome=outcome, policy_id=pid, policy_version=pver,
            evidence_ids=evidence_ids, reasons=reasons, review_case=None,
            ledger=ledger, at=at, actor=actor,
        )

    try:
        selected = pick_policy(
            revisions, policy_id=policy_id, version=policy_version,
            jurisdiction=jurisdiction, purpose=purpose, at=at,
        )
    except PolicyLookupError:
        return blocked(
            Outcome.POLICY_BLOCKED,
            ("policy_exact_version_missing_unapproved_or_out_of_scope",),
            policy_id, policy_version,
        )

    if consent is None or not consent_active(
        consent, tenant=tenant, subject=subject, purpose=purpose,
        policy_id=selected.policy_id, policy_version=selected.version, at=at,
    ):
        return blocked(
            Outcome.CONSENT_BLOCKED,
            ("missing_withdrawn_or_scope_mismatched_consent",),
            selected.policy_id, selected.version,
        )

    missing_kinds = set(selected.required_document_kinds) - {item.kind for item in evidence}
    evidence_reasons: list[str] = ["required_evidence_type_missing"] if missing_kinds else []
    for item in evidence:
        check, reasons = inspect_evidence(
            item, tenant=tenant, subject=subject, purpose=purpose, at=at,
            max_age=max_age, jurisdiction=jurisdiction,
        )
        if check is Check.BLOCK:
            evidence_reasons.extend(f"{item.evidence_id}:{reason}" for reason in reasons)
    if evidence_reasons:
        return blocked(
            Outcome.EVIDENCE_BLOCKED, tuple(sorted(set(evidence_reasons))),
            selected.policy_id, selected.version,
        )

    report = find_conflicts(
        assertions, tenant=tenant, subject=subject, purpose=purpose, at=at,
        max_age=max_age, jurisdiction=jurisdiction,
    )
    if report.kind is ConflictKind.INVALID_EVIDENCE:
        return blocked(
            Outcome.EVIDENCE_BLOCKED, ("assertion_contains_invalid_evidence",),
            selected.policy_id, selected.version,
        )

    case = ReviewCase(
        case_id=case_id, tenant=tenant, subject=subject, purpose=purpose,
        policy_id=selected.policy_id, policy_version=selected.version,
        evidence_ids=evidence_ids, opened_by=opened_by, opened_at=at,
    )
    if report.kind is ConflictKind.CONFLICT:
        outcome = Outcome.CONFLICT_REVIEW
        reasons = ("verified_evidence_conflict_requires_human_review",)
    else:
        outcome = Outcome.HUMAN_REVIEW
        reasons = ("automated_gates_passed_human_review_required",)
    return _close(
        assessment_id=assessment_id, tenant=tenant, subject=subject, purpose=purpose,
        outcome=outcome, policy_id=selected.policy_id, policy_version=selected.version,
        evidence_ids=evidence_ids, reasons=reasons, review_case=case,
        ledger=ledger, at=at, actor=actor,
    )


__all__ = [
    "AppealRecord", "Assertion", "CaseStage", "Check", "ConflictGroup", "ConflictKind",
    "ConflictReport", "ConsentGrant", "EvidenceItem", "GENESIS", "LedgerEvent",
    "Outcome", "PolicyLookupError", "PolicyRevision", "PolicySignoff", "PolicyStage",
    "ReviewCase", "ReviewVerdict", "SuitabilityAssessment", "VerdictKind", "Verification",
    "append_ledger_event", "consent_active", "evaluate_suitability", "file_appeal",
    "find_conflicts", "inspect_evidence", "ledger_event_digest", "open_rereview", "pick_policy",
    "record_verdict", "verify_ledger", "withdraw_consent",
]
