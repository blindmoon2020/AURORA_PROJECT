"""The client-facing endpoints: assessment, identity, proposal, languages, suitability precheck.

Kept apart from `api.py` so the onboarding surface can grow without touching the read-only
status surface. Every function returns JSON-ready dicts and raises on bad input; the HTTP layer
turns exceptions into 400s with the message, never a traceback.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from aurora.advice import holdings as hd
from aurora.advice import models as mdl
from aurora.advice import psychometrics as psy
from aurora.saas import kyc, vault
from aurora.web import i18n
from aurora.web import suitability_precheck as _suitability_precheck


def languages() -> Dict[str, Any]:
    return {"default": i18n.DEFAULT_LOCALE, "locales": i18n.supported(),
            "missing": i18n.missing_keys()}


def assessment_form(locale: str = i18n.DEFAULT_LOCALE) -> Dict[str, Any]:
    return {"locale": locale, "items": psy.questionnaire_payload(),
            "dimensions": [{"key": d, "label": psy.DIMENSION_LABELS[d]} for d in psy.DIMENSIONS],
            "segments": [{"key": s.key, "label": s.label, "min": s.min_score,
                          "max": min(s.max_score, 100), "risk_cap": s.risk_asset_cap,
                          "models": list(s.models)} for s in psy.SEGMENTS],
            "instrument_version": psy.INSTRUMENT_VERSION,
            "consent_version": psy.CONSENT_VERSION,
            "consent": {"required": True, "version": psy.CONSENT_VERSION,
                        "text": psy.CONSENT_TEXT},
            "validated": False}


def _answers(payload: Dict[str, Any]) -> Any:
    """Read the canonical ``answers`` key, tolerating the legacy ``psych_answers`` alias."""
    if "answers" in payload and payload.get("answers") is not None:
        answers = payload.get("answers")
        legacy = payload.get("psych_answers")
        if legacy not in (None, {}) and legacy != answers:
            raise psy.AssessmentError(
                "کلیدهای answers و psych_answers هر دو ارسال شده‌اند و یکسان نیستند",
                psy.INVALID_ANSWER)
        return answers
    answers = payload.get("psych_answers")
    return {} if answers is None else answers


def _consent(payload: Dict[str, Any]) -> bool:
    return payload.get("consent") is True


def _assessment_payload(profile: psy.PsychProfile) -> Dict[str, Any]:
    return {
        "validated": False,
        "instrument_version": profile.instrument_version,
        "consent_version": profile.consent_version,
        "assessment_status": "REVIEW_REQUIRED" if profile.review_required else "RELEASED",
        "review_required": profile.review_required,
        "provisional": profile.review_required,
        "overall": profile.overall,
        "segment": profile.segment,
        "segment_label": profile.segment_label,
        "scores": profile.scores,
        "flags": list(profile.flags),
        "response_spread": profile.response_spread,
        "uniform_response": profile.uniform_response,
        "models": list(profile.models),
    }


def assess(payload: Dict[str, Any]) -> Dict[str, Any]:
    profile = psy.assess(_answers(payload), consent=_consent(payload))
    return _assessment_payload(profile)


def suitability_precheck(payload: Dict[str, Any], *, store: Any = None) -> Dict[str, Any]:
    """Score the psychometric answers, then run the fail-closed suitability gate.

    The payload needs the usual ``answers``/``consent`` plus a ``suitability`` package
    (policy revisions, consent grant, evidence, assertions, scope and timestamps). A clean
    result only opens a human-review case; it never authorises a recommendation, allocation
    or execution. The psychometric review flag and the governance gate are reported together.

    With a durable ``store`` the assessment is appended to the tenant's stored chain before
    the result is returned.
    """
    profile = psy.assess(_answers(payload), consent=_consent(payload))
    return _suitability_precheck.run_precheck(profile, payload, store=store)


def identity_check(payload: Dict[str, Any]) -> Dict[str, Any]:
    data = payload.get("identity") or {}
    if not isinstance(data, dict):
        raise ValueError("بدنه احراز هویت باید شیء باشد")
    allowed = set(kyc.Identity.__dataclass_fields__)      # type: ignore[attr-defined]
    ident = kyc.Identity(**{k: v for k, v in data.items() if k in allowed})
    result = kyc.verify(ident)
    out = kyc.summary(result)
    out["vault"] = vault.self_check()
    return out


def proposal(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Segment -> named models -> detailed holdings in the client's own currency."""
    profile = psy.assess(_answers(payload), consent=_consent(payload))
    if profile.review_required:
        raise psy.AssessmentError(
            "الگوی پاسخ‌ها نیازمند بازبینی انسانی است؛ تا آن زمان سبدی پیشنهاد نمی‌شود",
            psy.REVIEW_REQUIRED)

    capital = float(payload.get("capital") or 0.0)
    currency = str(payload.get("currency") or "USD").upper()
    if capital <= 0:
        raise ValueError("سرمایه باید بزرگ‌تر از صفر باشد")
    if currency not in mdl.CURRENCIES:
        raise ValueError(f"ارز پشتیبانی نمی‌شود: {currency}")

    plans: List[Dict[str, Any]] = []
    for prop in mdl.propose(profile):
        detail = hd.expand(prop.weights, capital, prices=payload.get("prices") or {},
                           max_single=payload.get("max_single") or 0.0)
        plans.append({
            "model": prop.model.key,
            "label": prop.model.label,
            "horizon": prop.model.horizon_years,
            "summary": prop.model.summary,
            "drawdown_expectation": prop.model.drawdown_expectation,
            "weights": prop.weights,
            "notes": prop.notes,
            "holdings": [{"symbol": h.symbol, "name": h.name, "class": h.asset_class,
                          "venue": h.venue, "country": h.country,
                          "weight": round(h.weight, 4), "notional": round(h.notional, 2)}
                         for h in detail.holdings],
            "gaps": detail.gaps,
        })

    return {
        "segment": profile.segment,
        "segment_label": profile.segment_label,
        "overall": profile.overall,
        "capital": capital,
        "currency": currency,
        "currency_label": mdl.CURRENCIES[currency]["label"],
        "stablecoin_note": mdl.stablecoin_note(currency),
        "plans": plans,
        "validated": False,
        "instrument_version": profile.instrument_version,
        "consent_version": profile.consent_version,
        "disclaimer": "پیشنهاد با دلیل است، نه وعده سود؛ هیچ بازدهی تضمین نمی‌شود",
    }
