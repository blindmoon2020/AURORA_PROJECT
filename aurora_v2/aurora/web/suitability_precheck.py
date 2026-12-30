"""JSON boundary for the onboarding suitability precheck.

Turns the JSON package a caller sends to ``/api/suitability/precheck`` into the
typed, immutable inputs of :mod:`aurora.institutional.suitability_governance`,
runs the fail-closed gate, and projects the sealed assessment into a JSON-ready
result.

Design rules
------------
* Parsing is strict: wrong types, missing required fields, naive timestamps,
  duplicate evidence ids and dangling evidence references are rejected with a
  ``ValueError`` (the HTTP layer maps that to a 400), never guessed or coerced.
* The policy document digest may be omitted by the caller and is then computed
  from ``document_text``; if supplied it must match exactly.
* A passing gate only opens a human-review case. The projection always carries
  ``validated: false`` and the three authority flags as ``false``, copied from
  the sealed assessment rather than supplied by the caller.
* The psychometric review flag (uniform answer pattern, P0-09) never cancels
  the governance gate; it is reported alongside it so a reviewer sees both.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
from typing import Any, Dict, Mapping, Optional, Tuple

from aurora.advice import psychometrics as psy
from aurora.institutional import suitability_governance as sg


DISCLAIMER = (
    "این پیش‌بررسی فقط وضعیت دروازه صلاحیت‌سنجی را گزارش می‌کند؛ توصیه سرمایه‌گذاری، "
    "مجوز تخصیص یا مجوز اجرا صادر نمی‌کند."
)
PSYCHOMETRIC_REVIEW_NOTE = "psychometric_pattern_requires_human_review"


# ---------------------------------------------------------------------------
# Strict parsers
# ---------------------------------------------------------------------------


def _obj(value: Any, field: str) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{field} باید شیء JSON باشد")
    return value


def _req(raw: Mapping[str, Any], key: str, where: str) -> Any:
    if key not in raw:
        raise ValueError(f"{where}.{key} لازم است")
    return raw[key]


def _moment(value: Any, field: str) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError(f"{field} باید تاریخ ISO-8601 باشد")
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(f"{field} باید تاریخ ISO-8601 باشد") from exc
    else:
        raise ValueError(f"{field} باید تاریخ ISO-8601 باشد")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} باید منطقه زمانی داشته باشد (مثلاً +00:00 یا Z)")
    return parsed


def _optional_moment(raw: Mapping[str, Any], key: str, where: str) -> Optional[datetime]:
    value = raw.get(key)
    return None if value is None else _moment(value, f"{where}.{key}")


def _str_list(value: Any, field: str) -> Tuple[str, ...]:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError(f"{field} باید آرایه‌ای از رشته‌ها باشد")
    return tuple(value)


def _policy(raw: Any, index: int) -> sg.PolicyRevision:
    where = f"suitability.revisions[{index}]"
    raw = _obj(raw, where)
    document_text = _req(raw, "document_text", where)
    if not isinstance(document_text, str):
        raise ValueError(f"{where}.document_text باید رشته باشد")
    digest = raw.get("document_sha256")
    if digest is None:
        digest = hashlib.sha256(document_text.encode("utf-8")).hexdigest()
    elif not isinstance(digest, str):
        raise ValueError(f"{where}.document_sha256 باید رشته hex باشد")

    signoffs_raw = raw.get("signoffs")
    if signoffs_raw is None:
        signoffs_raw = []
    if not isinstance(signoffs_raw, list):
        raise ValueError(f"{where}.signoffs باید آرایه باشد")
    signoffs = []
    for j, item in enumerate(signoffs_raw):
        sw = f"{where}.signoffs[{j}]"
        item = _obj(item, sw)
        signoffs.append(sg.PolicySignoff(
            approver_id=_req(item, "approver_id", sw),
            role=_req(item, "role", sw),
            signed_at=_moment(_req(item, "signed_at", sw), f"{sw}.signed_at"),
            approved=item.get("approved", True),
        ))

    required_kinds = raw.get("required_document_kinds")
    if required_kinds is None:
        required_kinds = []
    stage = raw.get("stage", "draft")
    try:
        stage_value = sg.PolicyStage(stage)
    except ValueError as exc:
        raise ValueError(f"{where}.stage نامعتبر است") from exc
    return sg.PolicyRevision(
        policy_id=_req(raw, "policy_id", where),
        version=_req(raw, "version", where),
        jurisdiction=_req(raw, "jurisdiction", where),
        valid_from=_moment(_req(raw, "valid_from", where), f"{where}.valid_from"),
        valid_until=_optional_moment(raw, "valid_until", where),
        owner_id=_req(raw, "owner_id", where),
        purposes=_str_list(_req(raw, "purposes", where), f"{where}.purposes"),
        required_document_kinds=_str_list(required_kinds, f"{where}.required_document_kinds"),
        document_text=document_text,
        document_sha256=digest,
        stage=stage_value,
        signoffs=tuple(signoffs),
    )


def _consent_grant(raw: Any) -> Optional[sg.ConsentGrant]:
    if raw is None:
        return None
    where = "suitability.consent_grant"
    raw = _obj(raw, where)
    return sg.ConsentGrant(
        consent_id=_req(raw, "consent_id", where),
        tenant=_req(raw, "tenant", where),
        subject=_req(raw, "subject", where),
        purpose=_req(raw, "purpose", where),
        categories=_str_list(_req(raw, "categories", where), f"{where}.categories"),
        notice_version=_req(raw, "notice_version", where),
        locale=_req(raw, "locale", where),
        policy_id=_req(raw, "policy_id", where),
        policy_version=_req(raw, "policy_version", where),
        granted_at=_moment(_req(raw, "granted_at", where), f"{where}.granted_at"),
        granted_by=_req(raw, "granted_by", where),
        revoked_at=_optional_moment(raw, "revoked_at", where),
        revoked_by=raw.get("revoked_by"),
    )


def _evidence(raw: Any, index: int) -> sg.EvidenceItem:
    where = f"suitability.evidence[{index}]"
    raw = _obj(raw, where)
    state_raw = raw.get("state", "unverified")
    try:
        state = sg.Verification(state_raw)
    except ValueError as exc:
        raise ValueError(f"{where}.state نامعتبر است") from exc
    return sg.EvidenceItem(
        evidence_id=_req(raw, "evidence_id", where),
        tenant=_req(raw, "tenant", where),
        subject=_req(raw, "subject", where),
        kind=_req(raw, "kind", where),
        purpose=_req(raw, "purpose", where),
        source=_req(raw, "source", where),
        acquisition=_req(raw, "acquisition", where),
        collected_at=_moment(_req(raw, "collected_at", where), f"{where}.collected_at"),
        observed_at=_moment(_req(raw, "observed_at", where), f"{where}.observed_at"),
        sha256=_req(raw, "sha256", where),
        state=state,
        verifier_id=raw.get("verifier_id"),
        valid_from=_optional_moment(raw, "valid_from", where),
        expires_at=_optional_moment(raw, "expires_at", where),
        jurisdiction=raw.get("jurisdiction"),
        locale=raw.get("locale"),
    )


def _max_age(raw: Mapping[str, Any], where: str) -> Optional[timedelta]:
    value = raw.get("max_age_seconds")
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ValueError(f"{where}.max_age_seconds باید عدد نامنفی باشد")
    return timedelta(seconds=float(value))


# ---------------------------------------------------------------------------
# Projection
# ---------------------------------------------------------------------------


def project(profile: psy.PsychProfile, result: sg.SuitabilityAssessment) -> Dict[str, Any]:
    """Map a sealed assessment + psychometric profile to the public JSON shape."""
    case = result.review_case
    gate_reasons = list(result.reasons)
    reasons = list(gate_reasons)
    if profile.review_required and PSYCHOMETRIC_REVIEW_NOTE not in reasons:
        reasons.append(PSYCHOMETRIC_REVIEW_NOTE)
    human_review = case is not None
    return {
        "validated": False,
        "outcome": result.outcome.value,
        "blocked": not human_review,
        "human_review_required": human_review,
        "next_step": "route_to_human_review" if human_review else "resolve_blockers",
        "reasons": reasons,
        "gate_reasons": gate_reasons,
        "policy": {"id": result.policy_id, "version": result.policy_version},
        "evidence_ids": list(result.evidence_ids),
        "review_case": None if case is None else {
            "case_id": case.case_id,
            "stage": case.stage.value,
            "opened_by": case.opened_by,
            "opened_at": case.opened_at.isoformat(),
        },
        "ledger": {
            "verified": True,
            "events": len(result.ledger),
            "head_digest": result.ledger[-1].digest,
        },
        "psychometric": {
            "validated": False,
            "instrument_version": profile.instrument_version,
            "consent_version": profile.consent_version,
            "assessment_status": "REVIEW_REQUIRED" if profile.review_required else "RELEASED",
            "review_required": profile.review_required,
            "uniform_response": profile.uniform_response,
            "segment": profile.segment,
            "flags": list(profile.flags),
            "models": list(profile.models),
        },
        "authority": {
            "investment_recommendation": result.investment_recommendation,
            "allocation_authorized": result.allocation_authorized,
            "execution_authorized": result.execution_authorized,
        },
        "disclaimer": DISCLAIMER,
    }


def run_precheck(
    profile: psy.PsychProfile,
    payload: Mapping[str, Any],
    *,
    store: Any = None,
) -> Dict[str, Any]:
    """Validate the governance package, run the gate and return the JSON result.

    ``profile`` is the already-scored psychometric profile (P0-09). ``payload`` is
    the full onboarding request and must carry a ``suitability`` object.

    When a durable ``store`` (``DurableSuitabilityLedger``) is supplied, any
    chain already stored for ``(tenant, assessment_id)`` is verified *before*
    the gate runs (a corrupt store fails closed), the fresh sealed assessment
    for this request is then appended atomically, and the returned ledger block
    reports the durable checkpoint. Replaying the exact same request is
    idempotent; reusing an assessment id with different content is a conflict.
    Without a store the behaviour is the original in-memory precheck.
    """
    if not isinstance(payload, dict):
        raise ValueError("بدنه درخواست باید شیء JSON باشد")
    if not isinstance(profile, psy.PsychProfile):
        raise TypeError("profile must be a PsychProfile")
    raw = payload.get("suitability")
    if raw is None:
        raise ValueError(
            "بسته suitability لازم است؛ بدون سیاست، رضایت و شواهد، دروازه ارزیابی انجام نمی‌دهد"
        )
    where = "suitability"
    raw = _obj(raw, where)

    revisions_raw = raw.get("revisions")
    if revisions_raw is None:
        revisions_raw = []
    if not isinstance(revisions_raw, list):
        raise ValueError(f"{where}.revisions باید آرایه باشد")
    revisions = tuple(_policy(item, index) for index, item in enumerate(revisions_raw))

    evidence_raw = raw.get("evidence")
    if evidence_raw is None:
        evidence_raw = []
    if not isinstance(evidence_raw, list):
        raise ValueError(f"{where}.evidence باید آرایه باشد")
    evidence = tuple(_evidence(item, index) for index, item in enumerate(evidence_raw))
    by_id: Dict[str, sg.EvidenceItem] = {}
    for item in evidence:
        if item.evidence_id in by_id:
            raise ValueError(f"شناسه شواهد تکراری است: {item.evidence_id}")
        by_id[item.evidence_id] = item

    assertions_raw = raw.get("assertions")
    if assertions_raw is None:
        assertions_raw = []
    if not isinstance(assertions_raw, list):
        raise ValueError(f"{where}.assertions باید آرایه باشد")
    assertions = []
    for index, item in enumerate(assertions_raw):
        aw = f"{where}.assertions[{index}]"
        item = _obj(item, aw)
        evidence_id = _req(item, "evidence_id", aw)
        if not isinstance(evidence_id, str) or evidence_id not in by_id:
            raise ValueError(f"{aw}.evidence_id به هیچ قلم شواهدی در همین درخواست اشاره نمی‌کند")
        assertions.append(sg.Assertion(
            evidence=by_id[evidence_id],
            claim=_req(item, "claim", aw),
            value=_req(item, "value", aw),
        ))

    tenant = _req(raw, "tenant", where)
    assessment_id = _req(raw, "assessment_id", where)
    if store is not None:
        if not isinstance(tenant, str) or not tenant.strip():
            raise ValueError(f"{where}.tenant باید رشته غیرخالی باشد")
        if not isinstance(assessment_id, str) or not assessment_id.strip():
            raise ValueError(f"{where}.assessment_id باید رشته غیرخالی باشد")
        # Fail closed before running the gate: a stored chain that no longer
        # verifies must never produce a response. The fresh assessment is then
        # evaluated with its own sealed ledger; ``persist`` below accepts it only
        # when it equals the stored chain (idempotent retry) or extends it.
        store.load_verified_chain(tenant, assessment_id)

    result = sg.evaluate_suitability(
        assessment_id=assessment_id,
        tenant=tenant,
        subject=_req(raw, "subject", where),
        purpose=_req(raw, "purpose", where),
        policy_id=_req(raw, "policy_id", where),
        policy_version=_req(raw, "policy_version", where),
        jurisdiction=_req(raw, "jurisdiction", where),
        revisions=revisions,
        consent=_consent_grant(raw.get("consent_grant")),
        evidence=evidence,
        assertions=tuple(assertions),
        at=_moment(_req(raw, "at", where), f"{where}.at"),
        case_id=_req(raw, "case_id", where),
        opened_by=_req(raw, "opened_by", where),
        actor=_req(raw, "actor", where),
        max_age=_max_age(raw, where),
    )
    out = project(profile, result)
    if store is not None:
        checkpoint = store.persist(result)
        out["ledger"] = {
            "verified": True,
            "durable": True,
            "tenant": checkpoint.tenant,
            "aggregate": checkpoint.aggregate,
            "events": checkpoint.event_count,
            "head_digest": checkpoint.head_digest,
        }
    return out


__all__ = ["DISCLAIMER", "PSYCHOMETRIC_REVIEW_NOTE", "project", "run_precheck"]
