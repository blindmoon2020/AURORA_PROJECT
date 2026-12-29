"""P0-09 regression tests: canonical 24-item psychometrics, consent, review gate and API keys."""
import json
import pathlib
import unittest

from aurora.advice import models as mdl
from aurora.advice import psychometrics as psy
from aurora.advice import psy_life
from aurora.web import app as webapp
from aurora.web import onboarding_api as oa
from aurora.web import openapi, portal


def complete(value=2):
    return {it.id: value for it in psy.ITEMS}


def mixed(pattern=None):
    pattern = pattern or (3, 2, 3, 1, 3, 2, 3, 3, 2, 3, 1, 3, 2, 3, 3, 2, 3, 1, 2, 3, 2, 3, 1, 3)
    return {it.id: pattern[i % len(pattern)] for i, it in enumerate(psy.ITEMS)}


class _Auth:
    def authenticate(self, token):
        if token == "ok":
            return {"user_id": "u"}
        raise PermissionError("bad token")


def post(path, payload, token="ok"):
    return webapp.handle("POST", path, json.dumps(payload, ensure_ascii=False),
                         {"Authorization": f"Bearer {token}"}, auth=_Auth())


class ContractAndValidationTests(unittest.TestCase):
    def test_canonical_instrument_is_twenty_four_items_in_six_dimensions(self):
        self.assertEqual(len(psy.ITEMS), 24)
        self.assertEqual(len(psy.DIMENSIONS), 6)

    def test_consent_is_mandatory_and_strict_boolean(self):
        for payload in ({}, {"consent": False}, {"consent": 1}, {"consent": "true"}):
            with self.assertRaises(psy.AssessmentError) as ctx:
                psy.assess(complete(), **payload)
            self.assertEqual(ctx.exception.code, psy.CONSENT_REQUIRED)

    def test_a_single_answer_is_an_incomplete_assessment(self):
        with self.assertRaises(psy.AssessmentError) as ctx:
            psy.assess({"q1": 3}, consent=True)
        self.assertEqual(ctx.exception.code, psy.INCOMPLETE_ASSESSMENT)
        self.assertEqual(len(ctx.exception.details["missing"]), 23)
        self.assertEqual(ctx.exception.details["required"], 24)

    def test_twenty_three_of_twenty_four_is_still_incomplete(self):
        answers = complete()
        answers.pop("q24")
        with self.assertRaises(psy.AssessmentError) as ctx:
            psy.assess(answers, consent=True)
        self.assertEqual(ctx.exception.code, psy.INCOMPLETE_ASSESSMENT)
        self.assertEqual(ctx.exception.details["missing"], ["q24"])

    def test_bool_float_and_string_answers_are_rejected_not_coerced(self):
        for bad in (True, False, 2.0, "2", None, -1, 4):
            answers = complete()
            answers["q1"] = bad
            with self.assertRaises(psy.AssessmentError) as ctx:
                psy.assess(answers, consent=True)
            self.assertEqual(ctx.exception.code, psy.INVALID_ANSWER, repr(bad))

    def test_unknown_item_is_rejected_instead_of_ignored(self):
        answers = complete()
        answers["q99"] = 2
        with self.assertRaises(psy.AssessmentError) as ctx:
            psy.assess(answers, consent=True)
        self.assertEqual(ctx.exception.code, psy.UNKNOWN_ITEM)

    def test_error_has_json_ready_coded_payload(self):
        try:
            psy.assess({"q1": 3}, consent=True)
        except psy.AssessmentError as exc:
            body = exc.to_dict()
        self.assertEqual(body["code"], psy.INCOMPLETE_ASSESSMENT)
        json.dumps(body, ensure_ascii=False)


class UniformResponseAndModelGateTests(unittest.TestCase):
    def test_all_zero_all_one_all_two_all_three_require_review_and_no_models(self):
        for idx in (0, 1, 2, 3):
            prof = psy.assess(complete(idx), consent=True)
            self.assertTrue(prof.uniform_response, idx)
            self.assertTrue(prof.review_required, idx)
            self.assertEqual(prof.response_spread, 0.0)
            self.assertEqual(prof.models, ())
            self.assertEqual(mdl.propose(prof), [])
            self.assertIs(prof.validated, False)
            self.assertFalse(any("با دقت" in f for f in prof.flags), idx)
            self.assertTrue(any("بازبینی" in f for f in prof.flags), idx)

    def test_mixed_answers_are_released_with_models(self):
        prof = psy.assess(mixed(), consent=True)
        self.assertFalse(prof.uniform_response)
        self.assertFalse(prof.review_required)
        self.assertGreater(prof.response_spread, 0.0)
        self.assertLessEqual(prof.response_spread, 1.0)
        self.assertTrue(prof.models)
        self.assertGreater(len(mdl.propose(prof)), 0)

    def test_contradictory_profile_has_no_consistency_score(self):
        answers = mixed()
        for it in psy.ITEMS:
            if it.dimension == psy.RISK:
                answers[it.id] = 3
            if it.dimension == psy.LOSS:
                answers[it.id] = 0
        prof = psy.assess(answers, consent=True)
        self.assertFalse(hasattr(prof, "consistency"))
        self.assertFalse(hasattr(prof, "straight_lining"))
        self.assertTrue(any("زیان‌گریزی" in f for f in prof.flags))
        self.assertLess(prof.response_spread, 1.0)

    def test_review_required_profile_cannot_be_combined_with_life_cap(self):
        prof = psy.assess(complete(3), consent=True)
        life = psy_life.assess_life({it.id: 0 for it in psy_life.life.LIFE_ITEMS})
        with self.assertRaises(psy.AssessmentError) as ctx:
            psy_life.combine(prof, life)
        self.assertEqual(ctx.exception.code, psy.REVIEW_REQUIRED)


class OnboardingApiTests(unittest.TestCase):
    def test_form_declares_consent_versions_and_unvalidated_status(self):
        form = oa.assessment_form()
        self.assertIs(form["validated"], False)
        self.assertEqual(form["instrument_version"], psy.INSTRUMENT_VERSION)
        self.assertEqual(form["consent_version"], psy.CONSENT_VERSION)
        self.assertTrue(form["consent"]["required"])
        self.assertTrue(form["consent"]["text"])

    def test_assess_returns_neutral_review_fields_and_no_consistency(self):
        out = oa.assess({"answers": complete(3), "consent": True})
        self.assertEqual(json.loads(json.dumps(out))["review_required"], True)
        self.assertIs(out["validated"], False)
        self.assertIs(out["uniform_response"], True)
        self.assertEqual(out["models"], [])
        self.assertEqual(out["response_spread"], 0.0)
        self.assertEqual(out["segment_label"], "تهاجمی")
        self.assertIn("assessment_status", out)
        self.assertNotIn("consistency", out)
        self.assertNotIn("straight_lining", out)

    def test_legacy_psych_answers_alias_is_accepted(self):
        canonical = oa.assess({"answers": mixed(), "consent": True})
        legacy = oa.assess({"psych_answers": mixed(), "consent": True})
        self.assertEqual(canonical["overall"], legacy["overall"])
        self.assertFalse(legacy["review_required"])

    def test_conflicting_answers_and_psych_answers_are_rejected(self):
        other = mixed()
        other["q1"] = 0
        with self.assertRaises(psy.AssessmentError) as ctx:
            oa.assess({"answers": mixed(), "psych_answers": other, "consent": True})
        self.assertEqual(ctx.exception.code, psy.INVALID_ANSWER)

    def test_proposal_for_a_uniform_response_is_refused(self):
        with self.assertRaises(psy.AssessmentError) as ctx:
            oa.proposal({"answers": complete(3), "consent": True,
                         "capital": 1_000_000, "currency": "USD"})
        self.assertEqual(ctx.exception.code, psy.REVIEW_REQUIRED)

    def test_proposal_output_is_marked_unvalidated(self):
        out = oa.proposal({"answers": mixed(), "consent": True,
                           "capital": 1_000_000, "currency": "USD"})
        self.assertIs(out["validated"], False)
        self.assertTrue(out["plans"])


class HttpAndPortalTests(unittest.TestCase):
    def test_http_single_answer_returns_422_with_incomplete_code(self):
        res = post("/api/assess", {"answers": {"q1": 3}, "consent": True})
        self.assertEqual(res.status, 422)
        body = json.loads(res.body)
        self.assertEqual(body["code"], psy.INCOMPLETE_ASSESSMENT)
        self.assertIn("error", body)

    def test_http_without_consent_returns_422_consent_required(self):
        res = post("/api/assess", {"answers": mixed()})
        self.assertEqual(res.status, 422)
        self.assertEqual(json.loads(res.body)["code"], psy.CONSENT_REQUIRED)

    def test_http_bool_float_string_are_rejected(self):
        for bad in (True, 2.0, "2"):
            answers = mixed()
            answers["q1"] = bad
            res = post("/api/assess", {"answers": answers, "consent": True})
            self.assertEqual(res.status, 422, repr(bad))
            self.assertEqual(json.loads(res.body)["code"], psy.INVALID_ANSWER)

    def test_http_accepts_canonical_key_and_legacy_alias(self):
        for key in ("answers", "psych_answers"):
            res = post("/api/assess", {key: mixed(), "consent": True})
            self.assertEqual(res.status, 200, key)
            body = json.loads(res.body)
            self.assertEqual(body["segment_label"], oa.assess({"answers": mixed(), "consent": True})["segment_label"])
            self.assertIs(body["validated"], False)
            self.assertNotIn("consistency", body)
            self.assertNotIn("straight_lining", body)

    def test_http_uniform_is_200_review_required_and_proposal_is_422(self):
        res = post("/api/assess", {"answers": complete(3), "consent": True})
        self.assertEqual(res.status, 200)
        body = json.loads(res.body)
        self.assertTrue(body["review_required"])
        self.assertEqual(body["models"], [])
        prop = post("/api/proposal", {"answers": complete(3), "consent": True,
                                      "capital": 1_000_000, "currency": "USD"})
        self.assertEqual(prop.status, 422)
        self.assertEqual(json.loads(prop.body)["code"], psy.REVIEW_REQUIRED)

    def test_http_proposal_with_mixed_answers_returns_plans(self):
        res = post("/api/proposal", {"psych_answers": mixed(), "consent": True,
                                     "capital": 1_000_000, "currency": "USD"})
        self.assertEqual(res.status, 200)
        body = json.loads(res.body)
        self.assertTrue(body["plans"])

    def test_legacy_public_questionnaire_is_retired(self):
        res = webapp.handle("GET", "/api/questionnaire")
        self.assertEqual(res.status, 410)
        self.assertEqual(json.loads(res.body)["successor"], "/api/assessment")
        self.assertNotIn("/api/questionnaire", openapi.document()["paths"])

    def test_portal_uses_canonical_key_consent_and_response_fields(self):
        html = portal.render()
        self.assertIn("{ answers: answers, consent: true }", html)
        self.assertIn("{ answers: S.psych, consent: true,", html)
        self.assertIn('id="consent"', html)
        self.assertIn("out.segment_label", html)
        self.assertIn("p.label", html)
        self.assertIn("p.holdings", html)
        self.assertNotIn("psych_answers", html)
        self.assertNotIn("out.segment_title", html)
        site_copy = pathlib.Path("site/portal.html").read_text(encoding="utf-8")
        self.assertEqual(site_copy, html)


if __name__ == "__main__":
    unittest.main()
