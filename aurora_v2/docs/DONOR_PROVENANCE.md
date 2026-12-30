# Donor Provenance Register

`AURORA_PROJECT` is the sole product repository. The repositories below are **donors only**:
material may be adapted after a matching ticket exists, with tests and a row in this register.
Wholesale copying is not allowed. If a donor has no license and no recorded owner permission,
only the pattern is re-implemented and no code is copied verbatim.

Donor baselines read for this wave (resolved from the extracted snapshots):

| Donor | Ref | Commit SHA | License status |
|---|---|---|---|
| `blindmoon2020/NEXORA` | `main` | `3669c79a84afb556e61e5a98fdb3897785e64f8f` | No `LICENSE` file yet; **owner-written permission recorded 2026-12-29** — selective reuse or upgrade with attribution allowed (see permission log) |
| `blindmoon2020/NEXORA` | `main` | `aec7392cd9d9d7de43ff2cbaa9e51ae52b884d77` | Weekly review snapshot 2026-12-30; same recorded owner permission applies. Only inspected for candidates; nothing from this snapshot copied yet (see weekly review). |
| `blindmoon2020/aurora-quant-platform` | `main` | `4351167be8d698c26f9313441eb00901a48c7db9` | MIT (`LICENSE`) |
| `blindmoon2020/AURORA-CAPITAL-` | `aurora-v2` | `44e2c1b1fd6b2928e380bec084a429afe0af3baa` | No license file found — content reference only |

## Permission log

| Date | Donor | Grantor | Scope | Evidence |
|---|---|---|---|---|
| 2026-12-29 | `blindmoon2020/NEXORA` at `3669c79a84afb556e61e5a98fdb3897785e64f8f` | Repository owner (same owner as `AURORA_PROJECT`), stated in the project chat | NEXORA code may be reused in `AURORA_PROJECT` with source attribution, or upgraded, when the code is real, tested and does not harm AURORA. Each adapted item still needs a row below with commit SHA, destination paths, tests and review. | Owner message in the AURORA_PROJECT working chat, 2026-12-29 (Asia/Tehran). No `LICENSE` file has been added to NEXORA yet; this log records the permission, it is not a license text. |

## Adapted material

| # | Date | Donor repo & commit | Source path | What was adapted | Destination path in AURORA_PROJECT | Adaptation type | Ticket | Test evidence | Reviewer role |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 2026-12-28 | `NEXORA` `3669c79a84afb556e61e5a98fdb3897785e64f8f` | `src/nexora/suitability/governance.py`, `docs/STAGE6_PRIORITY3_SUITABILITY_BEHAVIOR_AUDIT.md` | Fail-closed release gate: an assessment that is not validated or needs human review may not drive a client allocation; the output is explicitly labelled `validated: false` and `review_required`. Re-implemented from the governance idea only; no NEXORA code was copied. | `aurora_v2/aurora/advice/psychometrics.py`, `aurora_v2/aurora/advice/models.py`, `aurora_v2/aurora/advice/psy_life.py`, `aurora_v2/aurora/web/onboarding_api.py` | Pattern re-implementation | P0-09 | `tests/test_psychometrics_hardening.py` (25 tests; run 2026-12-28, OK) | Market Psychologist + Security & Data |
| 2 | 2026-12-29 | `NEXORA` `3669c79a84afb556e61e5a98fdb3897785e64f8f` | `src/nexora/suitability/{governance,contradictions,audit_chain,review,assessment}.py`, `docs/P3_SUITABILITY_GOVERNANCE_AND_EVIDENCE_DESIGN.md`, `docs/P3_ASSESSMENT_ORCHESTRATOR.md` | Fail-closed suitability gate: exact approved policy revision with independent sign-off, purpose/tenant/subject/policy-bound consent and revocation, evidence verification/freshness/scope checks, exact-equality contradiction detection with no averaging, human review with separation of duties, appeals and linked re-review, and a tenant-scoped hash-linked decision ledger. Original re-implementation from the documented pattern only; no NEXORA code copied; names and structure differ. Onboarding bridge: `/api/suitability/precheck` composes the P0-09 psychometric score with this gate via a strict JSON boundary; a clean result only opens human review and never grants allocation/execution authority. | `aurora_v2/aurora/institutional/suitability_governance.py`, `aurora_v2/aurora/web/suitability_precheck.py`, `aurora_v2/aurora/web/onboarding_api.py`, `aurora_v2/aurora/web/app.py`, `aurora_v2/aurora/web/openapi.py`, `aurora_v2/docs/SUITABILITY_GOVERNANCE.md` | Pattern re-implementation | P0-05 / P1-07 | `tests/test_suitability_governance.py` (63 tests) + `tests/test_suitability_onboarding.py` (27 tests); combined run with `tests/test_psychometrics_hardening.py` 115 tests OK, 2026-12-29 | Security & Data + Software Engineer |
| 3 | 2026-12-30 | `NEXORA` `3669c79a84afb556e61e5a98fdb3897785e64f8f` (pattern), reviewed against `aec7392cd9d9d7de43ff2cbaa9e51ae52b884d77` | Ledger pattern from `src/nexora/suitability/audit_chain.py`; AURORA's own `suitability_governance` ledger contract | Durable append-only SQLite store for sealed suitability assessments: one hash-linked chain per `(tenant, aggregate)`, `BEFORE UPDATE`/`BEFORE DELETE` abort triggers re-checked on every use, `BEGIN IMMEDIATE` atomic prefix-validated append, idempotent retries, conflict refusal, full re-hash verification, pinned `LedgerCheckpoint` that exposes truncation/full-chain rewrite, fail-closed HTTP wiring (409 conflict, 503 corrupt), server default ledger file. Original AURORA implementation; no NEXORA code copied. Explicitly does not claim signatures, trusted timestamps, automatic external anchoring or at-rest encryption. | `aurora_v2/aurora/institutional/suitability_store.py`, `aurora_v2/aurora/institutional/suitability_governance.py`, `aurora_v2/aurora/web/suitability_precheck.py`, `aurora_v2/aurora/web/onboarding_api.py`, `aurora_v2/aurora/web/app.py`, `aurora_v2/aurora/web/server.py`, `aurora_v2/docs/SUITABILITY_GOVERNANCE.md` | Pattern re-implementation | P0-04 / P1-01 | `tests/test_suitability_durable_ledger.py` (41 tests OK locally, 2026-12-30, Python 3.15 Windows); broader run 226 tests with only 5 pre-existing Windows SQLite temp-cleanup errors in `test_platform_core` and 2 skips | Security & Data + Software Engineer |

## Candidate references (not yet adapted; no claim of use)

| Donor | Source path | Intended ticket | Status |
|---|---|---|---|
| `NEXORA` | `src/nexora/security/tenant_context.py`, `storage/` | P0-04 / P1-01 | Reference only — RLS/tenant isolation to be evaluated in a later wave |
| `NEXORA` | `src/nexora/security/oidc.py`, `security/approval.py` | P1-01 | Reference only — SSO/approval pattern, not ported |
| `NEXORA` | `src/nexora/execution/` outbox/idempotency patterns | P1-03 | Reference only — not ported |
| `NEXORA` | `src/nexora/storage/migrations.py`, `backup_provider.py`, `security/data_policy.py` | P0-04 | Reference only — backup/restore and egress policy, not ported |
| `NEXORA` | `src/nexora/data/temporal_integrity.py` (at `aec7392c`) | P0-06 data integrity | Candidate from weekly review 2026-12-30 — point-in-time visibility envelope that rejects look-ahead and ambiguous revisions; not ported yet |
| `NEXORA` | `src/nexora/data/public_series_rights.py`, `public_series_gateway.py`, `public_series_store.py` (at `aec7392c`) | P1-xx data licensing | Candidate from weekly review 2026-12-30 — fail-closed public series rights manifest/licence gate; not ported yet |
| `NEXORA` | `src/nexora/portfolio/quant_diagnostics.py` (at `aec7392c`) | P1/P2 quant diagnostics | Candidate from weekly review 2026-12-30 — Jacobi covariance conditioning and compound FX stress; not ported yet |
| `aurora-quant-platform` | `tests/test_risk.py`, `tests/test_allocation.py`, `tests/test_backtest.py`, `tests/test_turnover.py` | P1/P2 quant test wave | Reference only — MIT allows reuse with attribution, but nothing copied yet |
| `AURORA-CAPITAL-` | onboarding content / question bank | P1-05 / P1-08 | Content draft only, pending psychometric review — not merged into the instrument |

## Explicitly rejected (do not port)

| Donor | Material | Reason |
|---|---|---|
| `AURORA-CAPITAL-` | `security_system.py`, `backend/auth.py` | Claims not backed by tests; lower quality than AURORA's own auth. |
| `AURORA-CAPITAL-` | README claims ("match or exceed IBKR / BlackRock / …") | Contradicted by its own `analysis/weaknesses.md`; no evidence. |
| `NEXORA` | whole-repository copy, 3-file prototype UI | Out of AURORA's architecture and heavy; the owner permission allows selective, tested reuse with attribution, not wholesale copying. |
| `AURORA-CAPITAL-` | its old 12-question demo scoring as a live instrument | Superseded by canonical 24-item `psychometrics.py`; demo pages are marked noindex and deprecated. |

## Rules for adding a row

1. Reference a backlog ID (`P0-xx` / `P1-xx` / `P2-xx`).
2. Record the donor commit SHA (not only branch name) at adaptation time.
3. State the adaptation type honestly: `direct`, `pattern re-implementation`, `content draft`, or `reference only`.
4. Link the test or review that proves it works in AURORA_PROJECT.
5. If the donor has no license and no recorded owner permission, do not copy code verbatim; take the pattern only and re-implement. With recorded owner permission, selective reuse or upgrade is allowed with attribution, a provenance row, tests and review.
