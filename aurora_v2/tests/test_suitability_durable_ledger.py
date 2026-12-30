"""Tests for the durable append-only suitability ledger (P0-04 / P1-01).

Synthetic fixtures only. Covers chain persistence, tenant/aggregate isolation,
idempotent retry, conflict refusal, database-level append-only guards,
tamper/truncation detection, checkpoints, concurrency and HTTP wiring.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import copy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import sqlite3
import tempfile
import threading
import unittest

from aurora.institutional import suitability_governance as sg
from aurora.institutional.suitability_store import (
    DurableSuitabilityLedger,
    LedgerCheckpoint,
    LedgerConflict,
    LedgerCorruption,
)
from aurora.web import app as webapp
from aurora.web import onboarding_api as oa
from tests.test_suitability_onboarding import request_body

UTC = timezone.utc
AT = datetime(2026, 12, 29, 9, 0, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Synthetic sealed assessments (domain layer, independent of the web bridge)
# ---------------------------------------------------------------------------


def _policy() -> sg.PolicyRevision:
    text = "Synthetic AURORA policy v1.0 for durable ledger tests"
    return sg.PolicyRevision(
        policy_id="pol-1", version="1.0", jurisdiction="IR",
        valid_from=datetime(2026, 11, 29, 9, 0, tzinfo=UTC), valid_until=None,
        owner_id="owner-1", purposes=("pilot_onboarding",),
        required_document_kinds=("risk_profile",), document_text=text,
        document_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        stage=sg.PolicyStage.ACTIVE,
        signoffs=(sg.PolicySignoff(
            approver_id="approver-1", role="compliance",
            signed_at=datetime(2026, 12, 24, 9, 0, tzinfo=UTC), approved=True,
        ),),
    )


def _evidence(tenant="t1", subject="s1", purpose="pilot_onboarding", at=AT) -> sg.EvidenceItem:
    return sg.EvidenceItem(
        evidence_id="ev-1", tenant=tenant, subject=subject, kind="risk_profile",
        purpose=purpose, source="questionnaire", acquisition="api",
        collected_at=at - timedelta(hours=1), observed_at=at - timedelta(hours=1),
        sha256="a" * 64, state=sg.Verification.VERIFIED, verifier_id="verifier-1",
        valid_from=at - timedelta(days=1), expires_at=at + timedelta(days=30),
        jurisdiction="IR", locale="fa-IR",
    )


def sealed(
    assessment_id="as-1", *, tenant="t1", subject="s1", purpose="pilot_onboarding",
    at=AT, ledger=(), case_id="case-1", opened_by="advisor-1", actor="test-suite",
    risk_value="medium",
) -> sg.SuitabilityAssessment:
    ev = _evidence(tenant=tenant, subject=subject, purpose=purpose, at=at)
    consent = sg.ConsentGrant(
        consent_id="consent-1", tenant=tenant, subject=subject, purpose=purpose,
        categories=("risk_profile",), notice_version="1.0", locale="fa-IR",
        policy_id="pol-1", policy_version="1.0",
        granted_at=datetime(2026, 12, 28, 9, 0, tzinfo=UTC), granted_by="advisor-1",
    )
    return sg.evaluate_suitability(
        assessment_id=assessment_id, tenant=tenant, subject=subject, purpose=purpose,
        policy_id="pol-1", policy_version="1.0", jurisdiction="IR",
        revisions=(_policy(),), consent=consent, evidence=(ev,),
        assertions=(sg.Assertion(ev, "risk_capacity", risk_value),),
        at=at, case_id=case_id, opened_by=opened_by, actor=actor, ledger=ledger,
    )


def extend(
    base: sg.SuitabilityAssessment, *, kind="suitability.review.verdict_approved",
    actor="reviewer-1", at=AT + timedelta(hours=1), payload_hash="b" * 64,
) -> sg.SuitabilityAssessment:
    """Return a sealed assessment whose ledger carries one follow-up review event."""
    position = len(base.ledger) + 1
    chain = sg.append_ledger_event(
        base.ledger, event_id=f"{base.assessment_id}:{position}", tenant=base.tenant,
        aggregate=base.assessment_id, kind=kind, actor=actor, at=at,
        payload_hash=payload_hash,
    )
    return replace(base, ledger=chain)


class _Auth:
    def authenticate(self, token):
        if token == "ok":
            return {"user_id": "u"}
        raise PermissionError("bad token")


def post(path, payload, store=None, token="ok"):
    return webapp.handle(
        "POST", path, json.dumps(payload, ensure_ascii=False),
        {"Authorization": f"Bearer {token}"}, auth=_Auth(), suitability_store=store,
    )


class _StoreCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "suitability_ledger.sqlite3")
        self.store = DurableSuitabilityLedger(self.path)

    def tearDown(self):
        self._tmp.cleanup()

    @contextmanager
    def raw(self):
        db = sqlite3.connect(self.path, isolation_level=None)
        try:
            yield db
        finally:
            db.close()

    def drop_triggers(self):
        with self.raw() as db:
            db.execute("DROP TRIGGER suitability_ledger_no_update")
            db.execute("DROP TRIGGER suitability_ledger_no_delete")

    def reopen(self):
        """Re-create guard definitions after an out-of-band database edit."""
        self.store = DurableSuitabilityLedger(self.path)


# ---------------------------------------------------------------------------
# Empty store and input validation
# ---------------------------------------------------------------------------


class EmptyLedgerTests(_StoreCase):
    def test_new_ledger_is_empty_and_verifies(self):
        self.assertEqual(self.store.verify(), (True, None))
        self.assertEqual(self.store.verify("t1"), (True, None))
        self.assertEqual(self.store.verify("t1", "as-1"), (True, None))
        self.assertEqual(self.store.events("t1", "as-1"), ())
        cp = self.store.checkpoint("t1", "as-1")
        self.assertEqual(cp.event_count, 0)
        self.assertEqual(cp.aggregate, "as-1")
        self.assertEqual(cp.head_digest, sg.GENESIS)
        self.assertIsNone(cp.first_digest)
        self.assertEqual(self.store.verify_checkpoint(cp), (True, None))
        self.assertEqual(self.store.anchor("t1", "as-1"), cp.to_dict())

    def test_memory_path_is_rejected(self):
        with self.assertRaises(ValueError):
            DurableSuitabilityLedger(":memory:")

    def test_blank_tenant_or_aggregate_is_rejected(self):
        with self.assertRaises(ValueError):
            self.store.load_chain("", "as-1")
        with self.assertRaises(ValueError):
            self.store.load_chain("t1", "  ")
        with self.assertRaises(ValueError):
            self.store.checkpoint("t1", "")
        with self.assertRaises(ValueError):
            self.store.verify(aggregate="as-1")

    def test_persist_requires_a_sealed_assessment(self):
        with self.assertRaises(TypeError):
            self.store.persist({"not": "an assessment"})  # type: ignore[arg-type]

    def test_nested_parent_directory_is_created(self):
        nested = os.path.join(self._tmp.name, "a", "b", "ledger.sqlite3")
        store = DurableSuitabilityLedger(nested)
        self.assertEqual(store.verify(), (True, None))
        self.assertTrue(os.path.exists(nested))


# ---------------------------------------------------------------------------
# Persistence, extension, isolation, conflicts
# ---------------------------------------------------------------------------


class PersistenceTests(_StoreCase):
    def test_persist_first_assessment_survives_reopen(self):
        result = sealed()
        cp = self.store.persist(result)
        self.assertEqual(cp.event_count, 1)
        self.assertEqual(cp.tenant, "t1")
        self.assertEqual(cp.aggregate, "as-1")
        self.assertEqual(cp.head_digest, result.ledger[-1].digest)
        self.assertEqual(cp.first_digest, result.ledger[0].digest)
        self.assertEqual(cp.first_event_id, result.ledger[0].event_id)
        self.assertEqual(cp.last_event_id, result.ledger[-1].event_id)
        self.assertEqual(self.store.events("t1", "as-1"), result.ledger)
        self.assertEqual(self.store.verify(), (True, None))

        reopened = DurableSuitabilityLedger(self.path)
        self.assertEqual(reopened.events("t1", "as-1"), result.ledger)
        self.assertEqual(reopened.checkpoint("t1", "as-1"), cp)
        self.assertEqual(reopened.verify_checkpoint(cp), (True, None))

    def test_persisting_the_same_assessment_again_is_idempotent(self):
        result = sealed()
        first = self.store.persist(result)
        second = self.store.persist(result)
        self.assertEqual(first, second)
        self.assertEqual(len(self.store.events("t1", "as-1")), 1)

    def test_review_followup_extends_the_same_chain(self):
        base = sealed()
        cp1 = self.store.persist(base)
        extended = extend(base)
        self.assertEqual(len(extended.ledger), 2)
        self.assertEqual(extended.ledger[0], base.ledger[0])
        self.assertEqual(extended.ledger[1].seq, 2)
        self.assertEqual(extended.ledger[1].prev_hash, base.ledger[0].digest)

        cp2 = self.store.persist(extended)
        self.assertEqual(cp2.event_count, 2)
        self.assertEqual(cp2.head_digest, extended.ledger[1].digest)
        self.assertEqual(cp2.first_digest, cp1.first_digest)
        self.assertEqual(self.store.events("t1", "as-1"), extended.ledger)
        self.assertEqual(self.store.verify("t1", "as-1"), (True, None))

    def test_storing_an_already_extended_chain_at_once(self):
        base = sealed()
        extended = extend(extend(base, payload_hash="b" * 64), kind="suitability.review.closed",
                          payload_hash="c" * 64, at=AT + timedelta(hours=2))
        cp = self.store.persist(extended)
        self.assertEqual(cp.event_count, 3)
        self.assertEqual(self.store.events("t1", "as-1"), extended.ledger)
        self.assertEqual(self.store.verify(), (True, None))

    def test_tenant_and_aggregate_chains_are_independent(self):
        cp_t1 = self.store.persist(sealed("as-1", tenant="t1"))
        cp_t2 = self.store.persist(sealed("as-1", tenant="t2"))
        cp_other = self.store.persist(sealed("as-2", tenant="t1", case_id="case-2"))
        self.assertEqual((cp_t1.event_count, cp_t2.event_count, cp_other.event_count), (1, 1, 1))
        self.assertNotEqual(cp_t1.head_digest, cp_t2.head_digest)
        self.assertNotEqual(cp_t1.head_digest, cp_other.head_digest)
        self.assertEqual([e.tenant for e in self.store.events("t1", "as-1")], ["t1"])
        self.assertEqual([e.tenant for e in self.store.events("t2", "as-1")], ["t2"])
        self.assertEqual([e.aggregate for e in self.store.events("t1", "as-2")], ["as-2"])
        self.assertEqual(self.store.verify(), (True, None))
        # Extending t2/as-1 leaves t1 chains untouched.
        second_t2 = extend(sealed("as-1", tenant="t2"))
        cp_t2b = self.store.persist(second_t2)
        self.assertEqual(cp_t2b.event_count, 2)
        self.assertEqual(self.store.checkpoint("t1", "as-1"), cp_t1)
        self.assertEqual(self.store.checkpoint("t1", "as-2"), cp_other)

    def test_divergent_first_event_is_refused_without_changing_the_store(self):
        original = sealed("as-1", actor="first-writer")
        self.store.persist(original)
        conflict = sealed("as-1", actor="other-writer")
        with self.assertRaises(LedgerConflict):
            self.store.persist(conflict)
        self.assertEqual(self.store.events("t1", "as-1"), original.ledger)
        self.assertEqual(self.store.checkpoint("t1", "as-1").event_count, 1)
        self.assertEqual(self.store.verify(), (True, None))

    def test_shorter_ledger_is_refused(self):
        base = sealed("as-1")
        self.store.persist(base)
        extended = extend(base)
        self.store.persist(extended)
        with self.assertRaises(LedgerConflict) as ctx:
            self.store.persist(base)
        self.assertIn("shorter", str(ctx.exception))
        self.assertEqual(len(self.store.events("t1", "as-1")), 2)

    def test_divergent_tail_is_refused(self):
        base = sealed("as-1")
        self.store.persist(base)
        stored_tail = extend(base, kind="suitability.review.verdict_approved", actor="reviewer-1")
        self.store.persist(stored_tail)
        stale_tail = extend(base, kind="suitability.review.verdict_rejected", actor="reviewer-2")
        with self.assertRaises(LedgerConflict):
            self.store.persist(stale_tail)
        self.assertEqual(self.store.events("t1", "as-1"), stored_tail.ledger)
        self.assertEqual(self.store.verify(), (True, None))

    def test_conflicting_extension_from_existing_prefix_is_refused(self):
        base = sealed()
        self.store.persist(base)
        first_ext = extend(base, payload_hash="b" * 64)
        self.store.persist(first_ext)
        second_ext = extend(base, payload_hash="c" * 64)
        with self.assertRaises(LedgerConflict):
            self.store.persist(second_ext)
        self.assertEqual(self.store.events("t1", "as-1"), first_ext.ledger)


# ---------------------------------------------------------------------------
# Database-level append-only guards
# ---------------------------------------------------------------------------


class AppendOnlyGuardTests(_StoreCase):
    def test_update_is_aborted_by_the_database_trigger(self):
        result = sealed()
        self.store.persist(result)
        with self.assertRaises(sqlite3.DatabaseError) as ctx:
            with self.raw() as db:
                db.execute("UPDATE suitability_ledger_events SET kind='tampered' WHERE tenant='t1'")
        self.assertIn("append_only_ledger", str(ctx.exception))
        self.assertEqual(self.store.events("t1", "as-1"), result.ledger)
        self.assertEqual(self.store.verify(), (True, None))

    def test_delete_is_aborted_by_the_database_trigger(self):
        self.store.persist(sealed())
        with self.assertRaises(sqlite3.DatabaseError) as ctx:
            with self.raw() as db:
                db.execute("DELETE FROM suitability_ledger_events WHERE tenant='t1'")
        self.assertIn("append_only_ledger", str(ctx.exception))
        self.assertEqual(len(self.store.events("t1", "as-1")), 1)

    def test_dropped_guards_are_detected_and_writes_are_refused(self):
        result = sealed()
        self.store.persist(result)
        self.drop_triggers()
        self.assertEqual(self.store.verify(), (False, "append_only_guards_missing"))
        with self.assertRaises(LedgerCorruption):
            self.store.load_chain("t1", "as-1")
        with self.assertRaises(LedgerCorruption):
            self.store.events("t1", "as-1")
        with self.assertRaises(LedgerCorruption):
            self.store.persist(result)
        with self.assertRaises(LedgerCorruption):
            self.store.checkpoint("t1", "as-1")

    def test_reopening_restores_guards_but_still_verifies_rows(self):
        result = sealed()
        self.store.persist(result)
        self.drop_triggers()
        # Reopen re-creates the missing trigger definitions.
        reopened = DurableSuitabilityLedger(self.path)
        self.assertEqual(reopened.verify("t1"), (True, None))
        with self.assertRaises(sqlite3.DatabaseError):
            with self.raw() as db:
                db.execute("DELETE FROM suitability_ledger_events WHERE tenant='t1'")

    def test_repeated_construction_is_idempotent(self):
        DurableSuitabilityLedger(self.path)
        DurableSuitabilityLedger(self.path)
        self.assertEqual(self.store.verify(), (True, None))


# ---------------------------------------------------------------------------
# Tamper / truncation detection and checkpoints
# ---------------------------------------------------------------------------


class TamperDetectionTests(_StoreCase):
    def test_edited_field_is_detected(self):
        result = sealed()
        self.store.persist(result)
        self.drop_triggers()
        with self.raw() as db:
            db.execute("UPDATE suitability_ledger_events SET actor='intruder' WHERE tenant='t1'")
        self.reopen()
        self.assertEqual(self.store.verify("t1", "as-1"), (False, "ledger_event_hash_mismatch"))
        self.assertEqual(self.store.verify(), (False, "ledger_event_hash_mismatch"))
        with self.assertRaises(LedgerCorruption):
            self.store.events("t1", "as-1")
        with self.assertRaises(LedgerCorruption):
            self.store.persist(result)

    def test_edited_link_is_detected(self):
        base = sealed()
        self.store.persist(base)
        extended = extend(base)
        self.store.persist(extended)
        self.drop_triggers()
        with self.raw() as db:
            db.execute("UPDATE suitability_ledger_events SET prev_hash=? WHERE tenant='t1' AND seq=2",
                       ("f" * 64,))
        self.reopen()
        self.assertEqual(self.store.verify("t1", "as-1"), (False, "ledger_previous_hash_mismatch"))

    def test_deleted_row_is_detected_as_a_sequence_gap(self):
        base = sealed()
        self.store.persist(base)
        extended = extend(base)
        self.store.persist(extended)
        self.drop_triggers()
        with self.raw() as db:
            db.execute("DELETE FROM suitability_ledger_events WHERE tenant='t1' AND seq=1")
        self.reopen()
        self.assertEqual(self.store.verify("t1", "as-1"), (False, "ledger_sequence_mismatch"))

    def test_truncated_tail_is_caught_by_a_pinned_checkpoint(self):
        base = sealed()
        self.store.persist(base)
        extended = extend(base)
        self.store.persist(extended)
        pinned = self.store.checkpoint("t1", "as-1")
        self.assertEqual(pinned.event_count, 2)
        self.drop_triggers()
        with self.raw() as db:
            db.execute("DELETE FROM suitability_ledger_events WHERE tenant='t1' AND seq=2")
        self.reopen()
        # The shortened chain is internally consistent ...
        self.assertEqual(self.store.verify("t1", "as-1"), (True, None))
        self.assertEqual(len(self.store.events("t1", "as-1")), 1)
        # ... and only the checkpoint pinned outside the database reveals the cut.
        self.assertEqual(self.store.verify_checkpoint(pinned),
                         (False, "checkpoint_count_mismatch"))

    def test_fully_rewritten_chain_is_caught_by_a_pinned_checkpoint(self):
        original = sealed("as-1", actor="original-writer")
        self.store.persist(original)
        pinned = self.store.checkpoint("t1", "as-1")
        forged = sealed("as-1", actor="forged-writer", at=AT + timedelta(hours=2),
                        risk_value="high")
        self.drop_triggers()
        with self.raw() as db:
            db.execute("DELETE FROM suitability_ledger_events WHERE tenant='t1' AND aggregate='as-1'")
            ev = forged.ledger[0]
            db.execute(
                "INSERT INTO suitability_ledger_events (tenant, aggregate, seq, event_id, kind, "
                "actor, at, payload_hash, prev_hash, digest) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (ev.tenant, ev.aggregate, ev.seq, ev.event_id, ev.kind, ev.actor,
                 ev.at.isoformat(), ev.payload_hash, ev.prev_hash, ev.digest),
            )
        self.reopen()
        # A self-consistent forgery passes plain verification ...
        self.assertEqual(self.store.verify("t1", "as-1"), (True, None))
        # ... but cannot match the checkpoint pinned elsewhere.
        self.assertEqual(self.store.verify_checkpoint(pinned),
                         (False, "checkpoint_head_mismatch"))

    def test_checkpoint_roundtrip_and_tamper_cases(self):
        self.store.persist(sealed())
        cp = self.store.checkpoint("t1", "as-1")
        restored = LedgerCheckpoint.from_dict(json.loads(json.dumps(cp.to_dict())))
        self.assertEqual(restored, cp)
        self.assertEqual(self.store.verify_checkpoint(restored), (True, None))

        bad_count = LedgerCheckpoint(**{**cp.to_dict(), "event_count": 99})
        self.assertEqual(self.store.verify_checkpoint(bad_count),
                         (False, "checkpoint_count_mismatch"))
        bad_genesis = LedgerCheckpoint(**{**cp.to_dict(), "first_digest": "0" * 64})
        self.assertEqual(self.store.verify_checkpoint(bad_genesis),
                         (False, "checkpoint_genesis_mismatch"))
        bad_head = LedgerCheckpoint(**{**cp.to_dict(), "head_digest": "1" * 64})
        self.assertEqual(self.store.verify_checkpoint(bad_head),
                         (False, "checkpoint_head_mismatch"))
        bad_id = LedgerCheckpoint(**{**cp.to_dict(), "last_event_id": "other"})
        self.assertEqual(self.store.verify_checkpoint(bad_id),
                         (False, "checkpoint_event_id_mismatch"))
        with self.assertRaises(TypeError):
            self.store.verify_checkpoint(cp.to_dict())  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            LedgerCheckpoint.from_dict({"tenant": "t1"})
        with self.assertRaises(ValueError):
            LedgerCheckpoint.from_dict([])

    def test_empty_chain_checkpoint_detects_later_writes(self):
        pinned = self.store.checkpoint("t1", "as-1")
        self.assertEqual(self.store.verify_checkpoint(pinned), (True, None))
        self.store.persist(sealed())
        self.assertEqual(self.store.verify_checkpoint(pinned),
                         (False, "checkpoint_count_mismatch"))

    def test_checkpoint_does_not_mask_corruption(self):
        self.store.persist(sealed())
        cp = self.store.checkpoint("t1", "as-1")
        self.drop_triggers()
        with self.raw() as db:
            db.execute("UPDATE suitability_ledger_events SET actor='x' WHERE tenant='t1'")
        self.reopen()
        self.assertEqual(self.store.verify_checkpoint(cp),
                         (False, "ledger_event_hash_mismatch"))


# ---------------------------------------------------------------------------
# Concurrency
# ---------------------------------------------------------------------------


class ConcurrencyTests(_StoreCase):
    def test_parallel_persists_for_different_tenants_all_succeed(self):
        barrier = threading.Barrier(4)
        assessments = [sealed(f"as-{i}", tenant=f"t{i}") for i in range(4)]

        def work(result):
            barrier.wait(timeout=10)
            return self.store.persist(result)

        with ThreadPoolExecutor(max_workers=4) as pool:
            checkpoints = list(pool.map(work, assessments))
        self.assertEqual([c.event_count for c in checkpoints], [1, 1, 1, 1])
        self.assertEqual(self.store.verify(), (True, None))
        for i in range(4):
            self.assertEqual(len(self.store.events(f"t{i}", f"as-{i}")), 1)

    def test_parallel_conflicting_first_events_let_exactly_one_win(self):
        barrier = threading.Barrier(2)
        a = sealed("as-1", actor="racer-a")
        b = sealed("as-1", actor="racer-b")

        def work(result):
            barrier.wait(timeout=10)
            try:
                return self.store.persist(result)
            except LedgerConflict:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(work, [a, b]))
        winners = [o for o in outcomes if o != "conflict"]
        self.assertEqual(len(winners), 1)
        self.assertEqual(outcomes.count("conflict"), 1)
        self.assertEqual(len(self.store.events("t1", "as-1")), 1)
        self.assertEqual(self.store.verify(), (True, None))


# ---------------------------------------------------------------------------
# HTTP and onboarding wiring
# ---------------------------------------------------------------------------


def _second_body():
    body = request_body()
    body["suitability"] = copy.deepcopy(body["suitability"])
    body["suitability"]["assessment_id"] = "as-2"
    body["suitability"]["case_id"] = "case-2"
    body["suitability"]["at"] = "2026-12-29T10:00:00+00:00"
    return body


class HttpIntegrationTests(_StoreCase):
    def test_http_precheck_with_store_returns_durable_ledger_and_persists(self):
        res = post("/api/suitability/precheck", request_body(), store=self.store)
        self.assertEqual(res.status, 200)
        out = json.loads(res.body)
        self.assertIs(out["validated"], False)
        self.assertEqual(out["outcome"], "pending_human_review")
        self.assertIs(out["ledger"]["verified"], True)
        self.assertIs(out["ledger"]["durable"], True)
        self.assertEqual(out["ledger"]["events"], 1)
        self.assertEqual(out["ledger"]["tenant"], "t1")
        self.assertEqual(out["ledger"]["aggregate"], "as-1")
        cp = self.store.checkpoint("t1", "as-1")
        self.assertEqual(out["ledger"]["head_digest"], cp.head_digest)
        self.assertEqual(cp.event_count, 1)
        chain = self.store.events("t1", "as-1")
        self.assertEqual(len(chain), 1)
        self.assertEqual(chain[0].actor, "onboarding-api")
        # Authority flags remain false and the response is still review-only.
        self.assertIs(out["authority"]["investment_recommendation"], False)
        self.assertIs(out["authority"]["allocation_authorized"], False)
        self.assertIs(out["authority"]["execution_authorized"], False)

    def test_second_assessment_gets_its_own_durable_chain(self):
        first = post("/api/suitability/precheck", request_body(), store=self.store)
        self.assertEqual(first.status, 200)
        res = post("/api/suitability/precheck", _second_body(), store=self.store)
        self.assertEqual(res.status, 200)
        out = json.loads(res.body)
        self.assertEqual(out["ledger"]["events"], 1)
        self.assertEqual(out["ledger"]["aggregate"], "as-2")
        chain_a = self.store.events("t1", "as-1")
        chain_b = self.store.events("t1", "as-2")
        self.assertEqual((len(chain_a), len(chain_b)), (1, 1))
        self.assertEqual(out["ledger"]["head_digest"], chain_b[-1].digest)
        self.assertNotEqual(chain_a[-1].digest, chain_b[-1].digest)
        self.assertEqual(self.store.verify(), (True, None))

    def test_idempotent_http_retry_does_not_duplicate_events(self):
        first = post("/api/suitability/precheck", request_body(), store=self.store)
        again = post("/api/suitability/precheck", request_body(), store=self.store)
        self.assertEqual((first.status, again.status), (200, 200))
        self.assertEqual(json.loads(again.body)["ledger"]["events"], 1)
        self.assertEqual(len(self.store.events("t1", "as-1")), 1)

    def test_same_assessment_id_with_changed_content_conflicts_with_409(self):
        first = post("/api/suitability/precheck", request_body(), store=self.store)
        self.assertEqual(first.status, 200)
        changed = copy.deepcopy(request_body())
        changed["suitability"]["actor"] = "someone-else"
        res = post("/api/suitability/precheck", changed, store=self.store)
        self.assertEqual(res.status, 409)
        self.assertEqual(len(self.store.events("t1", "as-1")), 1)

    def test_blocked_assessment_is_persisted_too(self):
        body = request_body()
        body["suitability"] = copy.deepcopy(body["suitability"])
        body["suitability"]["revisions"][0]["stage"] = "draft"
        res = post("/api/suitability/precheck", body, store=self.store)
        self.assertEqual(res.status, 200)
        out = json.loads(res.body)
        self.assertIs(out["blocked"], True)
        self.assertIsNone(out["review_case"])
        self.assertIs(out["ledger"]["durable"], True)
        chain = self.store.events("t1", "as-1")
        self.assertEqual(len(chain), 1)
        self.assertTrue(chain[0].kind.startswith("suitability.assessment.blocked_"))

    def test_http_without_store_keeps_the_in_memory_shape(self):
        res = post("/api/suitability/precheck", request_body())
        self.assertEqual(res.status, 200)
        out = json.loads(res.body)
        self.assertEqual(out["ledger"]["events"], 1)
        self.assertNotIn("durable", out["ledger"])
        self.assertEqual(self.store.events("t1", "as-1"), ())

    def test_onboarding_api_direct_call_persists(self):
        out = oa.suitability_precheck(request_body(), store=self.store)
        self.assertIs(out["ledger"]["durable"], True)
        self.assertEqual(len(self.store.events("t1", "as-1")), 1)

    def test_corrupt_store_fails_closed_with_503(self):
        self.store.persist(sealed())
        self.drop_triggers()
        with self.raw() as db:
            db.execute("UPDATE suitability_ledger_events SET actor='intruder' WHERE tenant='t1'")
        res = post("/api/suitability/precheck", _second_body(), store=self.store)
        self.assertEqual(res.status, 503)
        body = json.loads(res.body)
        self.assertIn("error", body)
        self.assertNotIn("outcome", body)
        # No new event was written to the corrupted store.
        with self.raw() as db:
            count = db.execute("SELECT COUNT(*) FROM suitability_ledger_events").fetchone()[0]
        self.assertEqual(count, 1)

    def test_hash_tampered_store_with_guards_also_fails_closed(self):
        self.store.persist(sealed())
        self.drop_triggers()
        with self.raw() as db:
            db.execute("UPDATE suitability_ledger_events SET actor='intruder' WHERE tenant='t1'")
        self.reopen()  # guards exist again, rows are tampered -> hash mismatch path
        res = post("/api/suitability/precheck", request_body(), store=self.store)
        self.assertEqual(res.status, 503)
        with self.raw() as db:
            count = db.execute("SELECT COUNT(*) FROM suitability_ledger_events").fetchone()[0]
        self.assertEqual(count, 1)

    def test_ledger_conflict_maps_to_409(self):
        class _ConflictingStore:
            def load_verified_chain(self, tenant, aggregate):
                return ()

            def persist(self, result):
                raise LedgerConflict("racing writer appended first")

        res = post("/api/suitability/precheck", request_body(), store=_ConflictingStore())
        self.assertEqual(res.status, 409)
        body = json.loads(res.body)
        self.assertIn("error", body)
        self.assertNotIn("outcome", body)

    def test_missing_store_does_not_hide_validation_errors(self):
        body = request_body()
        del body["suitability"]["tenant"]
        res = post("/api/suitability/precheck", body, store=self.store)
        self.assertEqual(res.status, 400)
        self.assertEqual(self.store.events("t1", "as-1"), ())


class ServerWiringTests(unittest.TestCase):
    def test_make_server_creates_the_durable_ledger_file(self):
        from aurora.web import server as webserver
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            ledger_path = os.path.join(tmp, "suitability_ledger.sqlite3")
            srv, _auth = webserver.make_server(
                "127.0.0.1", 0, os.path.join(tmp, "aurora.db"),
                suitability_ledger_path=ledger_path,
            )
            try:
                self.assertTrue(os.path.exists(ledger_path))
                store = DurableSuitabilityLedger(ledger_path)
                self.assertEqual(store.verify(), (True, None))
            finally:
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
