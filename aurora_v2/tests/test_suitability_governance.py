"""Tests for aurora.institutional.suitability_governance (pure stdlib, synthetic fixtures)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import unittest

from aurora.institutional import suitability_governance as sg
from aurora.institutional.suitability_governance import (
    AppealRecord, Assertion, CaseStage, Check, ConflictKind, ConsentGrant,
    EvidenceItem, LedgerEvent, Outcome, PolicyLookupError, PolicyRevision,
    PolicySignoff, PolicyStage, ReviewCase, ReviewVerdict, SuitabilityAssessment,
    VerdictKind, Verification, append_ledger_event, consent_active,
    evaluate_suitability, file_appeal, find_conflicts, inspect_evidence,
    open_rereview, pick_policy, record_verdict, verify_ledger, withdraw_consent,
)

UTC = timezone.utc
T0 = datetime(2026, 12, 29, 9, 0, tzinfo=UTC)
DIGEST = "a" * 64


def make_signoff(**over):
    base = dict(approver_id="approver-1", role="compliance", signed_at=T0 - timedelta(days=5), approved=True)
    base.update(over)
    return PolicySignoff(**base)


def make_policy(**over):
    text = over.pop("document_text", "Synthetic AURORA pilot suitability policy v1.0")
    base = dict(
        policy_id="pol-1", version="1.0", jurisdiction="IR",
        valid_from=T0 - timedelta(days=30), valid_until=None, owner_id="owner-1",
        purposes=("pilot_onboarding",), required_document_kinds=("risk_profile",),
        document_text=text, document_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        stage=PolicyStage.ACTIVE, signoffs=(make_signoff(),),
    )
    base.update(over)
    return PolicyRevision(**base)


def make_consent(**over):
    base = dict(
        consent_id="consent-1", tenant="t1", subject="s1", purpose="pilot_onboarding",
        categories=("risk_profile",), notice_version="1.0", locale="fa-IR",
        policy_id="pol-1", policy_version="1.0",
        granted_at=T0 - timedelta(days=1), granted_by="advisor-1",
    )
    base.update(over)
    return ConsentGrant(**base)


def make_evidence(**over):
    base = dict(
        evidence_id="ev-1", tenant="t1", subject="s1", kind="risk_profile",
        purpose="pilot_onboarding", source="questionnaire", acquisition="api",
        collected_at=T0 - timedelta(hours=1), observed_at=T0 - timedelta(hours=1),
        sha256=DIGEST, state=Verification.VERIFIED, verifier_id="verifier-1",
        valid_from=T0 - timedelta(days=1), expires_at=T0 + timedelta(days=30),
        jurisdiction="IR", locale="fa-IR",
    )
    base.update(over)
    return EvidenceItem(**base)


def make_case(**over):
    base = dict(
        case_id="case-1", tenant="t1", subject="s1", purpose="pilot_onboarding",
        policy_id="pol-1", policy_version="1.0", evidence_ids=("ev-1",),
        opened_by="advisor-1", opened_at=T0,
    )
    base.update(over)
    return ReviewCase(**base)


def run_eval(**over):
    kwargs = dict(
        assessment_id="as-1", tenant="t1", subject="s1", purpose="pilot_onboarding",
        policy_id="pol-1", policy_version="1.0", jurisdiction="IR",
        revisions=(make_policy(),), consent=make_consent(), evidence=(make_evidence(),),
        assertions=(), at=T0, case_id="case-1", opened_by="advisor-1",
        actor="api-gateway",
    )
    kwargs.update(over)
    return evaluate_suitability(**kwargs)


class LedgerTests(unittest.TestCase):
    def _event(self, ledger, **over):
        base = dict(
            event_id="evt-1", tenant="t1", aggregate="agg-1",
            kind="suitability.review.opened", actor="advisor-1", at=T0,
            payload_hash=DIGEST,
        )
        base.update(over)
        return append_ledger_event(ledger, **base)

    def _two(self):
        one = self._event(())
        return self._event(one, event_id="evt-2", at=T0 + timedelta(minutes=1))

    def test_append_and_verify_chain(self):
        ledger = self._two()
        self.assertEqual([e.seq for e in ledger], [1, 2])
        self.assertEqual(ledger[0].prev_hash, sg.GENESIS)
        self.assertEqual(ledger[1].prev_hash, ledger[0].digest)
        self.assertEqual(verify_ledger(ledger), (True, None))

    def test_tampered_payload_breaks_digest(self):
        ledger = self._two()
        tampered = (replace(ledger[0], payload_hash="b" * 64), ledger[1])
        ok, reason = verify_ledger(tampered)
        self.assertFalse(ok)
        self.assertEqual(reason, "ledger_event_hash_mismatch")

    def test_rewritten_digest_breaks_next_link(self):
        ledger = self._two()
        first = ledger[0]
        fields = dict(
            seq=first.seq, event_id=first.event_id, tenant=first.tenant,
            aggregate=first.aggregate, kind=first.kind, actor=first.actor, at=first.at,
            payload_hash="b" * 64, prev_hash=first.prev_hash,
        )
        rewritten = replace(first, payload_hash="b" * 64, digest=sg._ledger_digest(**fields))
        ok, reason = verify_ledger((rewritten, ledger[1]))
        self.assertFalse(ok)
        self.assertEqual(reason, "ledger_previous_hash_mismatch")

    def test_reordered_events_rejected(self):
        ledger = self._two()
        ok, reason = verify_ledger((ledger[1], ledger[0]))
        self.assertFalse(ok)
        self.assertEqual(reason, "ledger_sequence_mismatch")

    def test_cross_tenant_append_refused(self):
        ledger = self._two()
        with self.assertRaisesRegex(ValueError, "ledger_tenant_mismatch"):
            self._event(ledger, event_id="evt-3", tenant="t2", at=T0 + timedelta(minutes=2))

    def test_time_cannot_go_backwards(self):
        ledger = self._two()
        with self.assertRaisesRegex(ValueError, "ledger_time_must_not_go_backwards"):
            self._event(ledger, event_id="evt-3", at=T0 - timedelta(seconds=1))

    def test_duplicate_event_id_refused(self):
        ledger = self._two()
        with self.assertRaisesRegex(ValueError, "duplicate_ledger_event_id"):
            self._event(ledger, event_id="evt-1", at=T0 + timedelta(minutes=2))

    def test_cannot_extend_tampered_ledger(self):
        ledger = self._two()
        tampered = (replace(ledger[0], payload_hash="b" * 64), ledger[1])
        with self.assertRaisesRegex(ValueError, "cannot extend invalid ledger"):
            self._event(tampered, event_id="evt-3", at=T0 + timedelta(minutes=2))

    def test_digest_shape_enforced(self):
        with self.assertRaisesRegex(ValueError, "payload_hash"):
            self._event((), payload_hash="not-a-digest")


class PolicyTests(unittest.TestCase):
    def _pick(self, revisions, **over):
        kwargs = dict(policy_id="pol-1", version="1.0", jurisdiction="IR",
                      purpose="pilot_onboarding", at=T0)
        kwargs.update(over)
        return pick_policy(revisions, **kwargs)

    def test_active_with_independent_signoff_is_usable(self):
        self.assertEqual(self._pick((make_policy(),)).version, "1.0")

    def test_draft_policy_rejected(self):
        with self.assertRaises(PolicyLookupError):
            self._pick((make_policy(stage=PolicyStage.DRAFT),))

    def test_retired_policy_rejected(self):
        with self.assertRaises(PolicyLookupError):
            self._pick((make_policy(stage=PolicyStage.RETIRED),))

    def test_owner_only_signoff_is_not_independent(self):
        policy = make_policy(signoffs=(make_signoff(approver_id="owner-1"),))
        self.assertFalse(policy.has_independent_signoff)
        with self.assertRaises(PolicyLookupError):
            self._pick((policy,))

    def test_unapproved_signoff_does_not_count(self):
        policy = make_policy(signoffs=(make_signoff(approved=False),))
        self.assertFalse(policy.has_independent_signoff)
        with self.assertRaises(PolicyLookupError):
            self._pick((policy,))

    def test_signoff_must_be_signed_by_as_of(self):
        policy = make_policy(signoffs=(make_signoff(signed_at=T0 + timedelta(seconds=1)),))
        with self.assertRaises(PolicyLookupError):
            self._pick((policy,))

    def test_exact_version_required_no_fallback(self):
        with self.assertRaisesRegex(PolicyLookupError, "missing_or_ambiguous"):
            self._pick((make_policy(),), version="1.1")

    def test_duplicate_policy_versions_rejected_as_ambiguous(self):
        with self.assertRaisesRegex(PolicyLookupError, "missing_or_ambiguous"):
            self._pick((make_policy(), make_policy()))

    def test_jurisdiction_and_purpose_must_match(self):
        with self.assertRaisesRegex(PolicyLookupError, "jurisdiction"):
            self._pick((make_policy(),), jurisdiction="DE")
        with self.assertRaises(PolicyLookupError):
            self._pick((make_policy(),), purpose="marketing")

    def test_effective_window_boundaries(self):
        policy = make_policy(valid_from=T0, valid_until=T0 + timedelta(days=10))
        self.assertEqual(self._pick((policy,)).version, "1.0")
        with self.assertRaises(PolicyLookupError):
            self._pick((policy,), at=T0 - timedelta(seconds=1))
        with self.assertRaises(PolicyLookupError):
            self._pick((policy,), at=T0 + timedelta(days=10))

    def test_document_digest_must_match_text(self):
        with self.assertRaisesRegex(ValueError, "policy_document_digest_mismatch"):
            make_policy(document_sha256="b" * 64)

    def test_naive_datetime_rejected(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            make_policy(valid_from=datetime(2026, 12, 1, 9, 0))


class ConsentTests(unittest.TestCase):
    def _active(self, consent, **over):
        kwargs = dict(tenant="t1", subject="s1", purpose="pilot_onboarding",
                      policy_id="pol-1", policy_version="1.0", at=T0)
        kwargs.update(over)
        return consent_active(consent, **kwargs)

    def test_valid_grant_is_active(self):
        self.assertTrue(self._active(make_consent()))

    def test_revocation_boundary_blocks_from_revoked_at(self):
        consent = make_consent(revoked_at=T0, revoked_by="subject")
        self.assertFalse(self._active(consent, at=T0))
        self.assertTrue(self._active(consent, at=T0 - timedelta(seconds=1)))

    def test_scope_mismatch_blocks(self):
        for field, value in (
            ("tenant", "t2"), ("subject", "s2"), ("purpose", "research"),
            ("policy_id", "pol-2"), ("policy_version", "2.0"),
        ):
            with self.subTest(field=field):
                self.assertFalse(self._active(make_consent(), **{field: value}))

    def test_grant_must_be_in_the_past_or_now(self):
        self.assertFalse(self._active(make_consent(granted_at=T0 + timedelta(seconds=1))))

    def test_withdraw_returns_new_snapshot(self):
        consent = make_consent()
        revoked = withdraw_consent(consent, at=T0, by="subject")
        self.assertIsNone(consent.revoked_at)
        self.assertEqual(revoked.revoked_at, T0)
        self.assertEqual(revoked.revoked_by, "subject")
        self.assertFalse(self._active(revoked))

    def test_withdraw_twice_or_before_grant_rejected(self):
        revoked = withdraw_consent(make_consent(), at=T0, by="subject")
        with self.assertRaisesRegex(ValueError, "already_revoked"):
            withdraw_consent(revoked, at=T0, by="subject")
        with self.assertRaisesRegex(ValueError, "cannot precede"):
            withdraw_consent(make_consent(), at=T0 - timedelta(days=2), by="subject")


class EvidenceTests(unittest.TestCase):
    def _inspect(self, item=None, **over):
        kwargs = dict(tenant="t1", subject="s1", purpose="pilot_onboarding", at=T0,
                      max_age=None, jurisdiction="IR")
        kwargs.update(over)
        return inspect_evidence(item or make_evidence(), **kwargs)

    def test_verified_fresh_evidence_passes(self):
        self.assertEqual(self._inspect(), (Check.PASS, ()))

    def test_unverified_or_rejected_evidence_blocks(self):
        for state, verifier in ((Verification.UNVERIFIED, None), (Verification.REJECTED, "v")):
            with self.subTest(state=state):
                item = make_evidence(state=state, verifier_id=verifier)
                check, reasons = self._inspect(item)
                self.assertIs(check, Check.BLOCK)
                self.assertIn("evidence_not_verified", reasons)

    def test_verified_requires_verifier_identity(self):
        with self.assertRaisesRegex(ValueError, "verifier_id"):
            make_evidence(verifier_id=None)

    def test_future_dated_evidence_blocks(self):
        item = make_evidence(collected_at=T0 + timedelta(seconds=1), observed_at=T0 - timedelta(hours=1))
        check, reasons = self._inspect(item)
        self.assertIs(check, Check.BLOCK)
        self.assertIn("evidence_future_dated", reasons)

    def test_expired_at_boundary_blocks(self):
        item = make_evidence(expires_at=T0)
        check, reasons = self._inspect(item)
        self.assertIs(check, Check.BLOCK)
        self.assertIn("evidence_expired", reasons)

    def test_not_yet_valid_blocks(self):
        item = make_evidence(valid_from=T0 + timedelta(days=1), expires_at=T0 + timedelta(days=2))
        check, reasons = self._inspect(item)
        self.assertIs(check, Check.BLOCK)
        self.assertIn("evidence_not_yet_valid", reasons)

    def test_staleness_limit_is_inclusive(self):
        item = make_evidence(observed_at=T0 - timedelta(hours=2), collected_at=T0 - timedelta(hours=2))
        self.assertIs(self._inspect(item, max_age=timedelta(hours=1))[0], Check.BLOCK)
        self.assertIn("evidence_stale", self._inspect(item, max_age=timedelta(hours=1))[1])
        self.assertEqual(self._inspect(item, max_age=timedelta(hours=2)), (Check.PASS, ()))

    def test_scope_mismatches_are_all_reported(self):
        item = make_evidence(tenant="t2", subject="s2", purpose="research", jurisdiction="DE")
        check, reasons = self._inspect(item)
        self.assertIs(check, Check.BLOCK)
        for reason in (
            "evidence_tenant_mismatch", "evidence_subject_mismatch",
            "evidence_purpose_mismatch", "evidence_jurisdiction_mismatch",
        ):
            self.assertIn(reason, reasons)

    def test_digest_shape_enforced(self):
        with self.assertRaisesRegex(ValueError, "sha256"):
            make_evidence(sha256="xyz")


class ConflictTests(unittest.TestCase):
    def _conflicts(self, assertions, **over):
        kwargs = dict(tenant="t1", subject="s1", purpose="pilot_onboarding", at=T0, jurisdiction="IR")
        kwargs.update(over)
        return find_conflicts(assertions, **kwargs)

    def test_no_assertions_is_unassessed(self):
        report = self._conflicts(())
        self.assertIs(report.kind, ConflictKind.UNASSESSED)
        self.assertEqual(report.groups, ())

    def test_single_and_agreeing_assertions_are_clear(self):
        ev1 = make_evidence(evidence_id="ev-1")
        ev2 = make_evidence(evidence_id="ev-2")
        report = self._conflicts((
            Assertion(ev1, "risk_capacity", "medium"),
            Assertion(ev2, "risk_capacity", "medium"),
        ))
        self.assertIs(report.kind, ConflictKind.CLEAR)
        self.assertEqual(report.groups, ())

    def test_disagreement_is_a_conflict_with_all_provenance(self):
        ev1 = make_evidence(evidence_id="ev-1")
        ev2 = make_evidence(evidence_id="ev-2")
        ev3 = make_evidence(evidence_id="ev-3")
        report = self._conflicts((
            Assertion(ev2, "risk_capacity", "high"),
            Assertion(ev1, "risk_capacity", "medium"),
            Assertion(ev3, "risk_capacity", "high"),
        ))
        self.assertIs(report.kind, ConflictKind.CONFLICT)
        self.assertEqual(len(report.groups), 1)
        group = report.groups[0]
        self.assertEqual(group.claim, "risk_capacity")
        self.assertEqual(group.evidence_ids, ("ev-1", "ev-2", "ev-3"))
        self.assertEqual(group.distinct_values, 2)

    def test_invalid_evidence_makes_report_invalid(self):
        good = make_evidence(evidence_id="ev-1")
        bad = make_evidence(evidence_id="ev-2", state=Verification.UNVERIFIED, verifier_id=None)
        report = self._conflicts((
            Assertion(good, "risk_capacity", "medium"),
            Assertion(bad, "risk_capacity", "high"),
        ))
        self.assertIs(report.kind, ConflictKind.INVALID_EVIDENCE)
        self.assertEqual(report.rejected, (("ev-2", ("evidence_not_verified",)),))
        self.assertEqual(report.groups, ())

    def test_assertion_requires_non_empty_claim_and_value(self):
        ev = make_evidence()
        with self.assertRaises(ValueError):
            Assertion(ev, " ", "medium")
        with self.assertRaises(ValueError):
            Assertion(ev, "risk_capacity", "")


class AssessmentTests(unittest.TestCase):
    def test_clear_file_passes_gates_and_only_opens_human_review(self):
        result = run_eval(assertions=(Assertion(make_evidence(), "risk_capacity", "medium"),))
        self.assertIsInstance(result, SuitabilityAssessment)
        self.assertIs(result.outcome, Outcome.HUMAN_REVIEW)
        self.assertIsNotNone(result.review_case)
        self.assertIs(result.review_case.stage, CaseStage.OPEN)
        self.assertEqual(result.reasons, ("automated_gates_passed_human_review_required",))
        self.assertEqual(result.evidence_ids, ("ev-1",))
        self.assertFalse(result.investment_recommendation)
        self.assertFalse(result.allocation_authorized)
        self.assertFalse(result.execution_authorized)
        self.assertEqual(verify_ledger(result.ledger), (True, None))
        self.assertEqual(result.ledger[0].aggregate, "as-1")
        self.assertEqual(result.ledger[0].tenant, "t1")
        self.assertEqual(result.ledger[0].kind, "suitability.assessment.pending_human_review")

    def test_unapproved_policy_blocks_before_consent(self):
        result = run_eval(revisions=(make_policy(stage=PolicyStage.DRAFT),), consent=None)
        self.assertIs(result.outcome, Outcome.POLICY_BLOCKED)
        self.assertIsNone(result.review_case)
        self.assertEqual(
            result.reasons, ("policy_exact_version_missing_unapproved_or_out_of_scope",)
        )
        self.assertEqual(result.ledger[0].kind, "suitability.assessment.blocked_policy_not_approved")

    def test_missing_or_revoked_consent_blocks(self):
        for consent in (None, make_consent(revoked_at=T0 - timedelta(hours=1), revoked_by="subject")):
            with self.subTest(consent=consent):
                result = run_eval(consent=consent)
                self.assertIs(result.outcome, Outcome.CONSENT_BLOCKED)
                self.assertIsNone(result.review_case)
                self.assertEqual(result.reasons, ("missing_withdrawn_or_scope_mismatched_consent",))
                self.assertEqual(result.ledger[0].kind, "suitability.assessment.blocked_no_valid_consent")

    def test_missing_required_evidence_kind_blocks(self):
        result = run_eval(evidence=(make_evidence(kind="identity"),))
        self.assertIs(result.outcome, Outcome.EVIDENCE_BLOCKED)
        self.assertIn("required_evidence_type_missing", result.reasons)
        self.assertIsNone(result.review_case)

    def test_invalid_evidence_blocks_with_item_reasons(self):
        result = run_eval(evidence=(make_evidence(state=Verification.UNVERIFIED, verifier_id=None),))
        self.assertIs(result.outcome, Outcome.EVIDENCE_BLOCKED)
        self.assertIn("ev-1:evidence_not_verified", result.reasons)
        self.assertIsNone(result.review_case)

    def test_conflict_routes_to_human_review_not_positive(self):
        ev1 = make_evidence(evidence_id="ev-1")
        ev2 = make_evidence(evidence_id="ev-2")
        result = run_eval(
            evidence=(ev2, ev1),
            assertions=(
                Assertion(ev1, "risk_capacity", "medium"),
                Assertion(ev2, "risk_capacity", "high"),
            ),
        )
        self.assertIs(result.outcome, Outcome.CONFLICT_REVIEW)
        self.assertIsNotNone(result.review_case)
        self.assertIs(result.review_case.stage, CaseStage.OPEN)
        self.assertEqual(result.evidence_ids, ("ev-1", "ev-2"))
        self.assertEqual(result.reasons, ("verified_evidence_conflict_requires_human_review",))
        self.assertEqual(result.ledger[0].kind, "suitability.assessment.conflict_requires_review")
        self.assertFalse(result.allocation_authorized)

    def test_assertion_must_reference_the_same_evidence_snapshot(self):
        snapshot = make_evidence()
        other = replace(snapshot, sha256="b" * 64)
        with self.assertRaisesRegex(ValueError, "snapshot"):
            run_eval(evidence=(snapshot,), assertions=(Assertion(other, "risk_capacity", "medium"),))

    def test_duplicate_evidence_ids_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate_evidence_id"):
            run_eval(evidence=(make_evidence(), make_evidence()))

    def test_authority_flags_cannot_be_turned_on_after_the_fact(self):
        result = run_eval()
        for field in ("investment_recommendation", "allocation_authorized", "execution_authorized"):
            with self.subTest(field=field):
                with self.assertRaisesRegex(ValueError, "cannot_grant"):
                    replace(result, **{field: True})

    def test_review_case_presence_must_match_outcome(self):
        result = run_eval()
        blocked = run_eval(consent=None)
        with self.assertRaisesRegex(ValueError, "review_case_presence"):
            replace(result, review_case=None)
        with self.assertRaisesRegex(ValueError, "review_case_presence"):
            replace(blocked, review_case=result.review_case)

    def test_tampered_result_ledger_is_rejected(self):
        result = run_eval()
        first = result.ledger[0]
        with self.assertRaisesRegex(ValueError, "assessment_ledger_invalid"):
            replace(result, ledger=(replace(first, payload_hash="c" * 64),))

    def test_policy_blocked_ledger_uses_requested_policy(self):
        result = run_eval(revisions=())
        self.assertEqual((result.policy_id, result.policy_version), ("pol-1", "1.0"))
        self.assertEqual(len(result.ledger), 1)
        self.assertEqual(result.ledger[0].kind, "suitability.assessment.blocked_policy_not_approved")


class ReviewTests(unittest.TestCase):
    def test_independent_approval_and_rejection(self):
        for verdict, stage in (
            (VerdictKind.APPROVE, CaseStage.APPROVED),
            (VerdictKind.REJECT, CaseStage.REJECTED),
        ):
            with self.subTest(verdict=verdict):
                case = make_case()
                decided = record_verdict(
                    case, reviewer_id="reviewer-1", reviewer_role="compliance_officer",
                    verdict=verdict, rationale="Checked against the approved policy.",
                    at=T0 + timedelta(hours=1),
                )
                self.assertIs(case.stage, CaseStage.OPEN)
                self.assertIs(decided.stage, stage)
                self.assertEqual(decided.verdict.reviewer_id, "reviewer-1")
                self.assertEqual(decided.verdict.verdict, verdict)

    def test_creator_and_evidence_editor_cannot_decide(self):
        case = make_case(evidence_editors=("analyst-1",))
        for reviewer in ("advisor-1", "analyst-1"):
            with self.subTest(reviewer=reviewer):
                with self.assertRaises(ValueError):
                    record_verdict(
                        case, reviewer_id=reviewer, reviewer_role="compliance_officer",
                        verdict=VerdictKind.APPROVE, rationale="ok", at=T0 + timedelta(hours=1),
                    )

    def test_barred_reviewer_cannot_decide(self):
        case = make_case(barred_reviewers=("reviewer-1",))
        with self.assertRaisesRegex(ValueError, "barred"):
            record_verdict(
                case, reviewer_id="reviewer-1", reviewer_role="compliance_officer",
                verdict=VerdictKind.APPROVE, rationale="ok", at=T0 + timedelta(hours=1),
            )

    def test_decided_case_cannot_be_decided_again(self):
        decided = record_verdict(
            make_case(), reviewer_id="reviewer-1", reviewer_role="compliance_officer",
            verdict=VerdictKind.APPROVE, rationale="ok", at=T0 + timedelta(hours=1),
        )
        with self.assertRaisesRegex(ValueError, "not_open"):
            record_verdict(
                decided, reviewer_id="reviewer-2", reviewer_role="compliance_officer",
                verdict=VerdictKind.REJECT, rationale="no", at=T0 + timedelta(hours=2),
            )

    def test_verdict_cannot_precede_case_opening(self):
        with self.assertRaisesRegex(ValueError, "cannot precede"):
            record_verdict(
                make_case(), reviewer_id="reviewer-1", reviewer_role="compliance_officer",
                verdict=VerdictKind.APPROVE, rationale="ok", at=T0 - timedelta(seconds=1),
            )

    def test_appeal_preserves_verdict_and_blocks_new_verdicts(self):
        decided = record_verdict(
            make_case(), reviewer_id="reviewer-1", reviewer_role="compliance_officer",
            verdict=VerdictKind.REJECT, rationale="insufficient evidence",
            at=T0 + timedelta(hours=1),
        )
        appealed = file_appeal(
            decided, appeal_id="appeal-1", appellant_id="subject", rationale="New evidence",
            at=T0 + timedelta(hours=2),
        )
        self.assertIs(appealed.stage, CaseStage.APPEALED)
        self.assertEqual(appealed.verdict, decided.verdict)
        self.assertEqual(appealed.appeal.appellant_id, "subject")
        with self.assertRaisesRegex(ValueError, "not_open"):
            record_verdict(
                appealed, reviewer_id="reviewer-2", reviewer_role="compliance_officer",
                verdict=VerdictKind.APPROVE, rationale="ok", at=T0 + timedelta(hours=3),
            )

    def test_open_case_cannot_be_appealed(self):
        with self.assertRaisesRegex(ValueError, "only_a_decided_case"):
            file_appeal(make_case(), appeal_id="appeal-1", appellant_id="subject",
                        rationale="why not", at=T0 + timedelta(hours=1))

    def test_appeal_cannot_precede_verdict(self):
        decided = record_verdict(
            make_case(), reviewer_id="reviewer-1", reviewer_role="compliance_officer",
            verdict=VerdictKind.APPROVE, rationale="ok", at=T0 + timedelta(hours=1),
        )
        with self.assertRaisesRegex(ValueError, "cannot precede"):
            file_appeal(decided, appeal_id="appeal-1", appellant_id="subject",
                        rationale="too soon", at=T0 + timedelta(minutes=30))

    def test_rereview_links_prior_case_and_bars_prior_reviewer(self):
        decided = record_verdict(
            make_case(), reviewer_id="reviewer-1", reviewer_role="compliance_officer",
            verdict=VerdictKind.REJECT, rationale="insufficient evidence",
            at=T0 + timedelta(hours=1),
        )
        appealed = file_appeal(
            decided, appeal_id="appeal-1", appellant_id="subject", rationale="New evidence",
            at=T0 + timedelta(hours=2),
        )
        fresh = open_rereview(
            appealed, case_id="case-2", opened_by="advisor-2", at=T0 + timedelta(hours=3),
        )
        self.assertIs(fresh.stage, CaseStage.OPEN)
        self.assertEqual(fresh.prior_case_id, "case-1")
        self.assertEqual(fresh.barred_reviewers, ("reviewer-1",))
        self.assertIsNone(fresh.verdict)
        self.assertIsNone(fresh.appeal)
        with self.assertRaisesRegex(ValueError, "barred"):
            record_verdict(
                fresh, reviewer_id="reviewer-1", reviewer_role="compliance_officer",
                verdict=VerdictKind.APPROVE, rationale="changed mind",
                at=T0 + timedelta(hours=4),
            )
        final = record_verdict(
            fresh, reviewer_id="reviewer-2", reviewer_role="compliance_officer",
            verdict=VerdictKind.APPROVE, rationale="new evidence verified",
            at=T0 + timedelta(hours=4),
        )
        self.assertIs(final.stage, CaseStage.APPROVED)

    def test_rereview_requires_appeal_and_new_case_id(self):
        with self.assertRaisesRegex(ValueError, "appeal_record_required"):
            open_rereview(make_case(), case_id="case-2", opened_by="advisor-2", at=T0)
        decided = record_verdict(
            make_case(), reviewer_id="reviewer-1", reviewer_role="compliance_officer",
            verdict=VerdictKind.REJECT, rationale="no", at=T0 + timedelta(hours=1),
        )
        appealed = file_appeal(decided, appeal_id="appeal-1", appellant_id="subject",
                               rationale="please", at=T0 + timedelta(hours=2))
        with self.assertRaisesRegex(ValueError, "new_case_id"):
            open_rereview(appealed, case_id="case-1", opened_by="advisor-2",
                          at=T0 + timedelta(hours=3))
        with self.assertRaisesRegex(ValueError, "cannot_precede"):
            open_rereview(appealed, case_id="case-2", opened_by="advisor-2",
                          at=T0 + timedelta(hours=1, minutes=30))


if __name__ == "__main__":
    unittest.main()
