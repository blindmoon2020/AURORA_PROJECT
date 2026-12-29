"""Tests for the onboarding suitability precheck bridge (/api/suitability/precheck).

Synthetic fixtures only. Verifies that the psychometric score (P0-09) and the
governance gate (suitability_governance) are composed fail-closed, that the
JSON boundary is strict, and that no result ever grants advice/allocation/execution
authority.
"""
from __future__ import annotations

import copy
import json
import unittest

from aurora.advice import psychometrics as psy
from aurora.web import app as webapp
from aurora.web import onboarding_api as oa
from aurora.web import openapi


def mixed_answers():
    pattern = (3, 2, 3, 1, 3, 2, 3, 3, 2, 3, 1, 3, 2, 3, 3, 2, 3, 1, 2, 3, 2, 3, 1, 3)
    return {it.id: pattern[i % len(pattern)] for i, it in enumerate(psy.ITEMS)}


def uniform_answers(value=2):
    return {it.id: value for it in psy.ITEMS}


def package():
    """A complete, synthetic governance package that passes the automated gate."""
    return {
        "assessment_id": "as-1",
        "tenant": "t1",
        "subject": "s1",
        "purpose": "pilot_onboarding",
        "policy_id": "pol-1",
        "policy_version": "1.0",
        "jurisdiction": "IR",
        "at": "2026-12-29T09:00:00+00:00",
        "case_id": "case-1",
        "opened_by": "advisor-1",
        "actor": "onboarding-api",
        "revisions": [{
            "policy_id": "pol-1",
            "version": "1.0",
            "jurisdiction": "IR",
            "valid_from": "2026-11-29T09:00:00+00:00",
            "valid_until": None,
            "owner_id": "owner-1",
            "purposes": ["pilot_onboarding"],
            "required_document_kinds": ["risk_profile"],
            "document_text": "Synthetic AURORA pilot suitability policy v1.0",
            "stage": "active",
            "signoffs": [{
                "approver_id": "approver-1",
                "role": "compliance",
                "signed_at": "2026-12-24T09:00:00+00:00",
                "approved": True,
            }],
        }],
        "consent_grant": {
            "consent_id": "consent-1",
            "tenant": "t1",
            "subject": "s1",
            "purpose": "pilot_onboarding",
            "categories": ["risk_profile"],
            "notice_version": "1.0",
            "locale": "fa-IR",
            "policy_id": "pol-1",
            "policy_version": "1.0",
            "granted_at": "2026-12-28T09:00:00+00:00",
            "granted_by": "advisor-1",
            "revoked_at": None,
            "revoked_by": None,
        },
        "evidence": [{
            "evidence_id": "ev-1",
            "tenant": "t1",
            "subject": "s1",
            "kind": "risk_profile",
            "purpose": "pilot_onboarding",
            "source": "questionnaire",
            "acquisition": "api",
            "collected_at": "2026-12-29T08:00:00+00:00",
            "observed_at": "2026-12-29T08:00:00+00:00",
            "sha256": "a" * 64,
            "state": "verified",
            "verifier_id": "verifier-1",
            "valid_from": "2026-12-28T09:00:00+00:00",
            "expires_at": "2027-01-28T09:00:00+00:00",
            "jurisdiction": "IR",
            "locale": "fa-IR",
        }],
        "assertions": [{
            "evidence_id": "ev-1",
            "claim": "risk_capacity",
            "value": "medium",
        }],
    }


def request_body(**overrides):
    body = {"answers": mixed_answers(), "consent": True, "suitability": package()}
    body.update(overrides)
    return body


class _Auth:
    def authenticate(self, token):
        if token == "ok":
            return {"user_id": "u"}
        raise PermissionError("bad token")


def post(path, payload, token="ok"):
    return webapp.handle("POST", path, json.dumps(payload, ensure_ascii=False),
                         {"Authorization": f"Bearer {token}"}, auth=_Auth())


class HappyPathTests(unittest.TestCase):
    def test_released_profile_with_clear_package_only_opens_human_review(self):
        out = oa.suitability_precheck(request_body())
        self.assertIs(out["validated"], False)
        self.assertEqual(out["outcome"], "pending_human_review")
        self.assertIs(out["blocked"], False)
        self.assertIs(out["human_review_required"], True)
        self.assertEqual(out["next_step"], "route_to_human_review")
        self.assertEqual(out["gate_reasons"], ["automated_gates_passed_human_review_required"])
        self.assertEqual(out["reasons"], out["gate_reasons"])
        self.assertIsNotNone(out["review_case"])
        self.assertEqual(out["review_case"]["case_id"], "case-1")
        self.assertEqual(out["review_case"]["stage"], "open")
        self.assertEqual(out["evidence_ids"], ["ev-1"])
        self.assertEqual(out["policy"], {"id": "pol-1", "version": "1.0"})
        self.assertEqual(out["psychometric"]["assessment_status"], "RELEASED")
        self.assertIs(out["psychometric"]["review_required"], False)
        self.assertIs(out["psychometric"]["validated"], False)
        self.assertEqual(out["ledger"]["verified"], True)
        self.assertEqual(out["ledger"]["events"], 1)
        self.assertEqual(len(out["ledger"]["head_digest"]), 64)
        east = out["authority"]
        self.assertIs(east["investment_recommendation"], False)
        self.assertIs(east["allocation_authorized"], False)
        self.assertIs(east["execution_authorized"], False)

    def test_uniform_answers_are_flagged_and_still_never_bypass_review(self):
        out = oa.suitability_precheck(request_body(answers=uniform_answers()))
        self.assertEqual(out["outcome"], "pending_human_review")
        self.assertIs(out["human_review_required"], True)
        self.assertEqual(out["psychometric"]["assessment_status"], "REVIEW_REQUIRED")
        self.assertIs(out["psychometric"]["review_required"], True)
        self.assertIs(out["psychometric"]["uniform_response"], True)
        self.assertEqual(out["psychometric"]["models"], [])
        self.assertIn("psychometric_pattern_requires_human_review", out["reasons"])
        self.assertNotIn("psychometric_pattern_requires_human_review", out["gate_reasons"])
        self.assertIs(out["authority"]["allocation_authorized"], False)

    def test_document_digest_is_computed_when_omitted_and_accepted_when_explicit(self):
        import hashlib
        pkg = package()
        pkg["revisions"][0]["document_sha256"] = hashlib.sha256(
            pkg["revisions"][0]["document_text"].encode("utf-8")
        ).hexdigest()
        out = oa.suitability_precheck(request_body(suitability=pkg))
        self.assertEqual(out["outcome"], "pending_human_review")

    def test_governance_time_can_use_trailing_z(self):
        pkg = package()
        pkg["at"] = "2026-12-29T09:00:00Z"
        out = oa.suitability_precheck(request_body(suitability=pkg))
        self.assertEqual(out["outcome"], "pending_human_review")

    def test_input_payload_is_not_mutated(self):
        body = request_body()
        before = copy.deepcopy(body)
        oa.suitability_precheck(body)
        self.assertEqual(body, before)


class FailClosedGateTests(unittest.TestCase):
    def test_no_policy_revision_blocks(self):
        pkg = package()
        pkg["revisions"] = []
        out = oa.suitability_precheck(request_body(suitability=pkg))
        self.assertEqual(out["outcome"], "blocked_policy_not_approved")
        self.assertIs(out["blocked"], True)
        self.assertIs(out["human_review_required"], False)
        self.assertEqual(out["next_step"], "resolve_blockers")
        self.assertIsNone(out["review_case"])
        self.assertEqual(out["ledger"]["verified"], True)
        self.assertEqual(out["authority"]["allocation_authorized"], False)

    def test_draft_policy_is_not_enough(self):
        pkg = package()
        pkg["revisions"][0]["stage"] = "draft"
        out = oa.suitability_precheck(request_body(suitability=pkg))
        self.assertEqual(out["outcome"], "blocked_policy_not_approved")

    def test_missing_governance_consent_blocks_despite_psych_consent(self):
        pkg = package()
        pkg["consent_grant"] = None
        out = oa.suitability_precheck(request_body(suitability=pkg))
        self.assertEqual(out["outcome"], "blocked_no_valid_consent")
        self.assertIs(out["blocked"], True)
        self.assertIs(out["human_review_required"], False)
        self.assertIsNone(out["review_case"])

    def test_revoked_governance_consent_blocks(self):
        pkg = package()
        pkg["consent_grant"]["revoked_at"] = "2026-12-29T08:30:00+00:00"
        pkg["consent_grant"]["revoked_by"] = "subject"
        out = oa.suitability_precheck(request_body(suitability=pkg))
        self.assertEqual(out["outcome"], "blocked_no_valid_consent")

    def test_unverified_evidence_blocks_with_item_reason(self):
        pkg = package()
        pkg["evidence"][0]["state"] = "unverified"
        pkg["evidence"][0]["verifier_id"] = None
        out = oa.suitability_precheck(request_body(suitability=pkg))
        self.assertEqual(out["outcome"], "blocked_evidence_invalid")
        self.assertIn("ev-1:evidence_not_verified", out["reasons"])
        self.assertIsNone(out["review_case"])

    def test_missing_required_evidence_kind_blocks(self):
        pkg = package()
        pkg["evidence"][0]["kind"] = "identity"
        pkg["assertions"] = []
        out = oa.suitability_precheck(request_body(suitability=pkg))
        self.assertEqual(out["outcome"], "blocked_evidence_invalid")
        self.assertIn("required_evidence_type_missing", out["reasons"])

    def test_stale_evidence_blocks_when_max_age_is_exceeded(self):
        pkg = package()
        pkg["max_age_seconds"] = 3600
        pkg["evidence"][0]["observed_at"] = "2026-12-28T00:00:00+00:00"
        pkg["evidence"][0]["collected_at"] = "2026-12-28T00:00:00+00:00"
        out = oa.suitability_precheck(request_body(suitability=pkg))
        self.assertEqual(out["outcome"], "blocked_evidence_invalid")
        self.assertIn("ev-1:evidence_stale", out["reasons"])

    def test_conflicting_verified_assertions_route_to_human_review(self):
        pkg = package()
        second = copy.deepcopy(pkg["evidence"][0])
        second["evidence_id"] = "ev-2"
        pkg["evidence"].append(second)
        pkg["assertions"] = [
            {"evidence_id": "ev-1", "claim": "risk_capacity", "value": "medium"},
            {"evidence_id": "ev-2", "claim": "risk_capacity", "value": "high"},
        ]
        out = oa.suitability_precheck(request_body(suitability=pkg))
        self.assertEqual(out["outcome"], "conflict_requires_review")
        self.assertIs(out["human_review_required"], True)
        self.assertEqual(out["next_step"], "route_to_human_review")
        self.assertEqual(out["review_case"]["stage"], "open")
        self.assertEqual(out["evidence_ids"], ["ev-1", "ev-2"])
        self.assertIs(out["authority"]["investment_recommendation"], False)


class BoundaryValidationTests(unittest.TestCase):
    def test_psychometric_consent_is_still_required(self):
        body = request_body()
        body["consent"] = False
        with self.assertRaises(psy.AssessmentError) as ctx:
            oa.suitability_precheck(body)
        self.assertEqual(ctx.exception.code, psy.CONSENT_REQUIRED)

    def test_missing_suitability_package_is_rejected(self):
        body = request_body()
        body.pop("suitability")
        with self.assertRaisesRegex(ValueError, "suitability"):
            oa.suitability_precheck(body)

    def test_missing_required_field_is_named(self):
        pkg = package()
        pkg.pop("tenant")
        with self.assertRaisesRegex(ValueError, "suitability.tenant"):
            oa.suitability_precheck(request_body(suitability=pkg))

    def test_assertion_must_reference_supplied_evidence(self):
        pkg = package()
        pkg["assertions"][0]["evidence_id"] = "ev-404"
        with self.assertRaises(ValueError):
            oa.suitability_precheck(request_body(suitability=pkg))

    def test_duplicate_evidence_ids_are_rejected(self):
        pkg = package()
        pkg["evidence"].append(copy.deepcopy(pkg["evidence"][0]))
        with self.assertRaises(ValueError):
            oa.suitability_precheck(request_body(suitability=pkg))

    def test_naive_timestamp_is_rejected(self):
        pkg = package()
        pkg["at"] = "2026-12-29T09:00:00"
        with self.assertRaisesRegex(ValueError, "منطقه زمانی"):
            oa.suitability_precheck(request_body(suitability=pkg))

    def test_explicit_policy_digest_mismatch_is_rejected(self):
        pkg = package()
        pkg["revisions"][0]["document_sha256"] = "b" * 64
        with self.assertRaisesRegex(ValueError, "policy_document_digest_mismatch"):
            oa.suitability_precheck(request_body(suitability=pkg))

    def test_unknown_stage_and_state_are_rejected(self):
        pkg = package()
        pkg["revisions"][0]["stage"] = "published"
        with self.assertRaises(ValueError):
            oa.suitability_precheck(request_body(suitability=pkg))
        pkg = package()
        pkg["evidence"][0]["state"] = "trusted"
        with self.assertRaises(ValueError):
            oa.suitability_precheck(request_body(suitability=pkg))

    def test_negative_max_age_is_rejected(self):
        pkg = package()
        pkg["max_age_seconds"] = -1
        with self.assertRaises(ValueError):
            oa.suitability_precheck(request_body(suitability=pkg))


class HttpRouteTests(unittest.TestCase):
    def test_http_route_returns_structured_human_review_result(self):
        res = post("/api/suitability/precheck", request_body())
        self.assertEqual(res.status, 200)
        body = json.loads(res.body)
        self.assertEqual(body["outcome"], "pending_human_review")
        self.assertIs(body["human_review_required"], True)
        self.assertIs(body["validated"], False)
        self.assertIs(body["authority"]["allocation_authorized"], False)

    def test_http_route_maps_missing_package_to_400(self):
        body = request_body()
        body.pop("suitability")
        res = post("/api/suitability/precheck", body)
        self.assertEqual(res.status, 400)
        self.assertIn("suitability", json.loads(res.body)["error"])

    def test_http_route_maps_psychometric_error_to_422_with_code(self):
        body = request_body()
        body["consent"] = False
        res = post("/api/suitability/precheck", body)
        self.assertEqual(res.status, 422)
        payload = json.loads(res.body)
        self.assertEqual(payload["code"], psy.CONSENT_REQUIRED)

    def test_http_route_requires_authentication(self):
        res = post("/api/suitability/precheck", request_body(), token="bad")
        self.assertEqual(res.status, 401)

    def test_openapi_document_lists_precheck_route(self):
        doc = openapi.document()
        self.assertIn("/api/suitability/precheck", doc["paths"])
        self.assertIn("post", doc["paths"]["/api/suitability/precheck"])
        self.assertIn("/api/suitability/precheck", openapi.ROUTES)


if __name__ == "__main__":
    unittest.main()
