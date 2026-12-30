"""Durable, append-only store for suitability assessment ledgers (pure stdlib).

This module closes the "the ledger only lives in memory" gap (P0-04 / P1-01)
for the suitability governance chain. It persists one SQLite database file per
deployment.

Chain unit
----------
The sealed domain object :class:`SuitabilityAssessment` requires every event
of its ledger to belong to one assessment aggregate (``assessment_id``),
starting at sequence 1. The durable store therefore keeps **one hash-linked
chain per (tenant, assessment aggregate)**. A chain may grow when follow-up
review events of the same aggregate are appended; a different assessment is a
different chain even in the same tenant. There is no cross-assessment ordering
claim in this version.

Guarantees
----------
* **Append-only at the database level.** ``BEFORE UPDATE`` and ``BEFORE DELETE``
  triggers abort every attempt to change or remove a stored event. The
  presence of both triggers is re-checked on every read and append; a database
  whose guards were dropped is refused as corrupt rather than trusted.
* **Atomic chain extension.** ``persist`` runs inside ``BEGIN IMMEDIATE``. It
  verifies the stored chain, requires the assessment's sealed ledger to have
  the stored chain as an exact prefix, and inserts only the new tail. A failure
  at any point rolls back the whole transaction, so a reader can never observe
  a partially written assessment.
* **Tenant and aggregate isolation in the storage key.** Rows are keyed by
  ``(tenant, aggregate, seq)``; every chain starts at ``GENESIS``. Loading a
  chain only ever returns that tenant's and aggregate's rows, and an event
  carrying another tenant or aggregate is refused before it is written.
* **Tamper evidence.** Every stored row is re-hashed from its own fields with
  the same canonical material used by :mod:`suitability_governance`; broken
  links, reordered rows, edited fields or a repeated event id are reported.
* **Idempotent retries.** Persisting an assessment whose sealed ledger already
  equals the stored chain is a no-op that returns the current checkpoint.

What it does NOT claim
----------------------
* No digital signature, no trusted timestamp, no external anchor and no
  authentication of who wrote a row. Anyone who can write the database file
  can **rewrite or truncate** the whole chain together with its digests.
  ``LedgerCheckpoint`` closes that gap only when the checkpoint is kept
  somewhere the database writer cannot change (another system, a ticket, a
  transparency log). ``verify_checkpoint`` reports truncation or rewrite
  against such a pinned checkpoint; it cannot prevent it.
* SQLite triggers stop ordinary SQL through the application path; they are not
  a defence against an attacker who owns the file and drops them. That attack
  is detected by ``verify`` (missing guards, broken hashes) and by a pinned
  checkpoint (rewritten/truncated tail).
* No at-rest encryption and no key management; the file inherits operating
  system permissions. Only opaque ledger event metadata and digests belong in
  it - never raw personal or financial data.
* Synthetic fixtures only. This is not legal or regulatory compliance.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import os
import sqlite3
from typing import Optional, Sequence, Tuple, Union

from aurora.institutional import suitability_governance as sg


PathLike = Union[str, "os.PathLike[str]"]
GUARD_NAMES = ("suitability_ledger_no_update", "suitability_ledger_no_delete")


class LedgerStoreError(RuntimeError):
    """Base class for durable ledger failures."""


class LedgerConflict(LedgerStoreError):
    """The assessment does not extend the stored chain (or a write collided)."""


class LedgerCorruption(LedgerStoreError):
    """The stored ledger or its database guards failed verification."""


@dataclass(frozen=True, slots=True)
class LedgerCheckpoint:
    """A point-in-time head of one (tenant, aggregate) chain that can be pinned elsewhere."""

    tenant: str
    aggregate: str
    event_count: int
    head_digest: str
    first_digest: Optional[str]
    first_event_id: Optional[str]
    last_event_id: Optional[str]

    def to_dict(self) -> dict:
        return {
            "tenant": self.tenant,
            "aggregate": self.aggregate,
            "event_count": self.event_count,
            "head_digest": self.head_digest,
            "first_digest": self.first_digest,
            "first_event_id": self.first_event_id,
            "last_event_id": self.last_event_id,
        }

    @classmethod
    def from_dict(cls, raw: object) -> "LedgerCheckpoint":
        if not isinstance(raw, dict):
            raise ValueError("checkpoint must be an object")
        expected = {
            "tenant", "aggregate", "event_count", "head_digest", "first_digest",
            "first_event_id", "last_event_id",
        }
        if set(raw) != expected:
            raise ValueError("checkpoint fields are not exact")
        return cls(
            tenant=raw["tenant"],
            aggregate=raw["aggregate"],
            event_count=raw["event_count"],
            head_digest=raw["head_digest"],
            first_digest=raw["first_digest"],
            first_event_id=raw["first_event_id"],
            last_event_id=raw["last_event_id"],
        )


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS suitability_ledger_events (
        tenant TEXT NOT NULL CHECK (length(tenant) > 0),
        aggregate TEXT NOT NULL CHECK (length(aggregate) > 0),
        seq INTEGER NOT NULL CHECK (seq >= 1),
        event_id TEXT NOT NULL CHECK (length(event_id) > 0),
        kind TEXT NOT NULL CHECK (length(kind) > 0),
        actor TEXT NOT NULL CHECK (length(actor) > 0),
        at TEXT NOT NULL CHECK (length(at) > 0),
        payload_hash TEXT NOT NULL CHECK (length(payload_hash) = 64),
        prev_hash TEXT NOT NULL CHECK (length(prev_hash) = 64),
        digest TEXT NOT NULL CHECK (length(digest) = 64),
        PRIMARY KEY (tenant, aggregate, seq),
        UNIQUE (tenant, aggregate, event_id),
        UNIQUE (tenant, aggregate, digest)
    )
    """,
    """
    CREATE TRIGGER IF NOT EXISTS suitability_ledger_no_update
    BEFORE UPDATE ON suitability_ledger_events
    BEGIN
        SELECT RAISE(ABORT, 'append_only_ledger');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS suitability_ledger_no_delete
    BEFORE DELETE ON suitability_ledger_events
    BEGIN
        SELECT RAISE(ABORT, 'append_only_ledger');
    END
    """,
)

_COLUMNS = "tenant, aggregate, seq, event_id, kind, actor, at, payload_hash, prev_hash, digest"


class DurableSuitabilityLedger:
    """SQLite-backed append-only store for sealed suitability assessment chains."""

    def __init__(self, path: PathLike, *, busy_timeout_ms: int = 15000) -> None:
        raw_path = os.fspath(path)
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ValueError("path must be a non-empty filesystem path")
        if raw_path == ":memory:":
            raise ValueError("durable ledger requires a file path, not :memory:")
        if type(busy_timeout_ms) is not int or busy_timeout_ms < 0:
            raise ValueError("busy_timeout_ms must be a non-negative integer")
        self.path = raw_path
        self._busy_timeout_ms = busy_timeout_ms
        parent = os.path.dirname(os.path.abspath(raw_path))
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        db = self._connect()
        try:
            for statement in _SCHEMA:
                db.execute(statement)
        finally:
            db.close()

    # -- connection ---------------------------------------------------------

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(
            self.path, timeout=self._busy_timeout_ms / 1000.0, isolation_level=None
        )
        try:
            db.execute("PRAGMA busy_timeout=%d" % self._busy_timeout_ms)
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA foreign_keys=ON")
        except Exception:
            db.close()
            raise
        return db

    @staticmethod
    def _guards_present(db: sqlite3.Connection) -> bool:
        placeholders = ",".join("?" for _ in GUARD_NAMES)
        rows = db.execute(
            f"SELECT name FROM sqlite_master WHERE type='trigger' AND name IN ({placeholders})",
            GUARD_NAMES,
        ).fetchall()
        return {row[0] for row in rows} == set(GUARD_NAMES)

    def _ensure_guards(self, db: sqlite3.Connection) -> None:
        if not self._guards_present(db):
            raise LedgerCorruption("append_only_guards_missing")

    # -- row mapping ----------------------------------------------------------

    @staticmethod
    def _row_to_event(row: Sequence[object]) -> sg.LedgerEvent:
        (tenant, aggregate, seq, event_id, kind, actor, at, payload_hash,
         prev_hash, digest) = row
        if not isinstance(at, str):
            raise LedgerCorruption("ledger_timestamp_malformed")
        try:
            parsed_at = datetime.fromisoformat(at)
            return sg.LedgerEvent(
                seq=seq,  # type: ignore[arg-type]
                event_id=event_id,  # type: ignore[arg-type]
                tenant=tenant,  # type: ignore[arg-type]
                aggregate=aggregate,  # type: ignore[arg-type]
                kind=kind,  # type: ignore[arg-type]
                actor=actor,  # type: ignore[arg-type]
                at=parsed_at,
                payload_hash=payload_hash,  # type: ignore[arg-type]
                prev_hash=prev_hash,  # type: ignore[arg-type]
                digest=digest,  # type: ignore[arg-type]
            )
        except (TypeError, ValueError) as exc:
            raise LedgerCorruption(f"ledger_row_malformed:{exc}") from exc

    @staticmethod
    def _fetch_rows(db: sqlite3.Connection, tenant: str, aggregate: str) -> list:
        return db.execute(
            f"SELECT {_COLUMNS} FROM suitability_ledger_events "
            "WHERE tenant=? AND aggregate=? ORDER BY seq",
            (tenant, aggregate),
        ).fetchall()

    # -- verification ---------------------------------------------------------

    @staticmethod
    def _verify_chain(tenant: str, aggregate: str,
                      chain: Tuple[sg.LedgerEvent, ...]) -> tuple[bool, str | None]:
        prev_hash = sg.GENESIS
        previous_at: Optional[datetime] = None
        seen: set[str] = set()
        for expected_seq, event in enumerate(chain, start=1):
            if event.tenant != tenant:
                return False, "ledger_tenant_mismatch"
            if event.aggregate != aggregate:
                return False, "ledger_aggregate_mismatch"
            if event.seq != expected_seq:
                return False, "ledger_sequence_mismatch"
            if event.event_id in seen:
                return False, "duplicate_ledger_event_id"
            seen.add(event.event_id)
            if event.prev_hash != prev_hash:
                return False, "ledger_previous_hash_mismatch"
            if previous_at is not None and event.at < previous_at:
                return False, "ledger_time_not_monotonic"
            if sg.ledger_event_digest(event) != event.digest:
                return False, "ledger_event_hash_mismatch"
            prev_hash = event.digest
            previous_at = event.at
        return True, None

    def _verify_connection_chain(self, db: sqlite3.Connection, tenant: str,
                                 aggregate: str) -> tuple[bool, str | None, Tuple[sg.LedgerEvent, ...]]:
        if not self._guards_present(db):
            return False, "append_only_guards_missing", ()
        try:
            chain = tuple(self._row_to_event(row)
                          for row in self._fetch_rows(db, tenant, aggregate))
        except LedgerCorruption as exc:
            return False, str(exc), ()
        ok, reason = self._verify_chain(tenant, aggregate, chain)
        return ok, reason, chain

    def verify(self, tenant: Optional[str] = None,
               aggregate: Optional[str] = None) -> tuple[bool, str | None]:
        """Re-hash stored chains: one chain, all chains of a tenant, or every chain."""
        if aggregate is not None and tenant is None:
            raise ValueError("aggregate requires tenant")
        db = self._connect()
        try:
            if not self._guards_present(db):
                return False, "append_only_guards_missing"
            if tenant is not None:
                tenant = _text(tenant, "tenant")
                if aggregate is not None:
                    aggregate = _text(aggregate, "aggregate")
                    ok, reason, _ = self._verify_connection_chain(db, tenant, aggregate)
                    return ok, reason
                aggregates = [row[0] for row in db.execute(
                    "SELECT DISTINCT aggregate FROM suitability_ledger_events "
                    "WHERE tenant=? ORDER BY aggregate", (tenant,)
                ).fetchall()]
                for item in aggregates:
                    ok, reason, _ = self._verify_connection_chain(db, tenant, item)
                    if not ok:
                        return False, reason
                return True, None
            pairs = db.execute(
                "SELECT DISTINCT tenant, aggregate FROM suitability_ledger_events "
                "ORDER BY tenant, aggregate"
            ).fetchall()
            for item_tenant, item_aggregate in pairs:
                ok, reason, _ = self._verify_connection_chain(db, item_tenant, item_aggregate)
                if not ok:
                    return False, reason
            return True, None
        finally:
            db.close()

    # -- reading --------------------------------------------------------------

    def load_chain(self, tenant: str, aggregate: str) -> Tuple[sg.LedgerEvent, ...]:
        """Return stored events of one chain ordered by sequence (rows only, no hashing)."""
        tenant = _text(tenant, "tenant")
        aggregate = _text(aggregate, "aggregate")
        db = self._connect()
        try:
            self._ensure_guards(db)
            try:
                return tuple(self._row_to_event(row)
                             for row in self._fetch_rows(db, tenant, aggregate))
            except LedgerCorruption:
                raise
            except (TypeError, ValueError) as exc:
                raise LedgerCorruption(f"ledger_row_malformed:{exc}") from exc
        finally:
            db.close()

    def load_verified_chain(self, tenant: str, aggregate: str) -> Tuple[sg.LedgerEvent, ...]:
        """Return a stored chain only if guards and every hash verify."""
        tenant = _text(tenant, "tenant")
        aggregate = _text(aggregate, "aggregate")
        db = self._connect()
        try:
            ok, reason, chain = self._verify_connection_chain(db, tenant, aggregate)
            if not ok:
                raise LedgerCorruption(reason or "ledger_corrupt")
            return chain
        finally:
            db.close()

    def events(self, tenant: str, aggregate: str) -> Tuple[sg.LedgerEvent, ...]:
        """Verified read of one chain."""
        return self.load_verified_chain(tenant, aggregate)

    def checkpoint(self, tenant: str, aggregate: str) -> LedgerCheckpoint:
        """Build the checkpoint of a stored chain (row read only; verify separately)."""
        tenant = _text(tenant, "tenant")
        aggregate = _text(aggregate, "aggregate")
        db = self._connect()
        try:
            self._ensure_guards(db)
            rows = db.execute(
                "SELECT seq, event_id, digest FROM suitability_ledger_events "
                "WHERE tenant=? AND aggregate=? ORDER BY seq",
                (tenant, aggregate),
            ).fetchall()
        finally:
            db.close()
        if not rows:
            return LedgerCheckpoint(
                tenant=tenant, aggregate=aggregate, event_count=0, head_digest=sg.GENESIS,
                first_digest=None, first_event_id=None, last_event_id=None,
            )
        count = len(rows)
        if rows[-1][0] != count:
            raise LedgerCorruption("ledger_sequence_mismatch")
        return LedgerCheckpoint(
            tenant=tenant, aggregate=aggregate, event_count=count,
            head_digest=rows[-1][2], first_digest=rows[0][2],
            first_event_id=rows[0][1], last_event_id=rows[-1][1],
        )

    def anchor(self, tenant: str, aggregate: str) -> dict:
        """Return a JSON-ready checkpoint to pin outside the database."""
        return self.checkpoint(tenant, aggregate).to_dict()

    def verify_checkpoint(self, checkpoint: LedgerCheckpoint) -> tuple[bool, str | None]:
        """Compare the live chain with a checkpoint pinned elsewhere.

        Detects truncation and full-chain rewrites that a self-consistent
        re-hash of the database alone cannot reveal.
        """
        if not isinstance(checkpoint, LedgerCheckpoint):
            raise TypeError("checkpoint must be a LedgerCheckpoint")
        tenant = _text(checkpoint.tenant, "tenant")
        aggregate = _text(checkpoint.aggregate, "aggregate")
        if (isinstance(checkpoint.event_count, bool)
                or not isinstance(checkpoint.event_count, int)
                or checkpoint.event_count < 0):
            return False, "checkpoint_malformed"
        db = self._connect()
        try:
            ok, reason, chain = self._verify_connection_chain(db, tenant, aggregate)
        finally:
            db.close()
        if not ok:
            return False, reason
        if len(chain) != checkpoint.event_count:
            return False, "checkpoint_count_mismatch"
        if checkpoint.event_count == 0:
            if checkpoint.head_digest != sg.GENESIS or checkpoint.first_digest is not None:
                return False, "checkpoint_malformed"
            return True, None
        if chain[-1].digest != checkpoint.head_digest:
            return False, "checkpoint_head_mismatch"
        if checkpoint.first_digest != chain[0].digest:
            return False, "checkpoint_genesis_mismatch"
        if (checkpoint.first_event_id != chain[0].event_id
                or checkpoint.last_event_id != chain[-1].event_id):
            return False, "checkpoint_event_id_mismatch"
        return True, None

    # -- writing --------------------------------------------------------------

    def persist(self, assessment: sg.SuitabilityAssessment) -> LedgerCheckpoint:
        """Atomically append the new tail of a sealed assessment's ledger.

        The stored chain for ``(assessment.tenant, assessment.assessment_id)``
        must be an exact prefix of ``assessment.ledger``; every remaining event
        is inserted in the same transaction, or nothing is.
        """
        if not isinstance(assessment, sg.SuitabilityAssessment):
            raise TypeError("assessment must be a SuitabilityAssessment")
        ok, reason = sg.verify_ledger(assessment.ledger)
        if not ok:
            raise LedgerConflict(f"assessment_ledger_invalid:{reason}")
        tenant = _text(assessment.tenant, "tenant")
        aggregate = _text(assessment.assessment_id, "aggregate")
        total = len(assessment.ledger)
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            self._ensure_guards(db)
            stored = tuple(self._row_to_event(row)
                           for row in self._fetch_rows(db, tenant, aggregate))
            ok, reason = self._verify_chain(tenant, aggregate, stored)
            if not ok:
                raise LedgerCorruption(reason or "ledger_corrupt")
            count = len(stored)
            if total < count:
                raise LedgerConflict("assessment_ledger_shorter_than_stored_chain")
            if assessment.ledger[:count] != stored:
                raise LedgerConflict("assessment_ledger_diverges_from_stored_chain")
            expected_seq = count + 1
            expected_prev = stored[-1].digest if stored else sg.GENESIS
            for event in assessment.ledger[count:]:
                if event.tenant != tenant or event.aggregate != aggregate:
                    raise LedgerConflict("cross_tenant_or_aggregate_event_refused")
                if event.seq != expected_seq or event.prev_hash != expected_prev:
                    raise LedgerConflict("ledger_continuity_violation")
                if event.digest != sg.ledger_event_digest(event):
                    raise LedgerConflict("event_digest_mismatch")
                db.execute(
                    "INSERT INTO suitability_ledger_events "
                    f"({_COLUMNS}) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        tenant, aggregate, event.seq, event.event_id, event.kind,
                        event.actor, event.at.isoformat(), event.payload_hash,
                        event.prev_hash, event.digest,
                    ),
                )
                expected_seq += 1
                expected_prev = event.digest
            db.execute("COMMIT")
        except sqlite3.IntegrityError as exc:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise LedgerConflict("ledger_integrity_conflict") from exc
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()
        # Read back a fresh checkpoint; verification of what is returned is the caller's
        # choice via verify()/verify_checkpoint(), matching the public contract.
        return self.checkpoint(tenant, aggregate)


__all__ = [
    "DurableSuitabilityLedger", "GUARD_NAMES", "LedgerCheckpoint", "LedgerConflict",
    "LedgerCorruption", "LedgerStoreError",
]
