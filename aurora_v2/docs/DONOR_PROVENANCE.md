# Donor Provenance Register

`AURORA_PROJECT` is the sole product repository. The repositories below are **donors only**:
material may be adapted after a matching ticket exists, with tests and a row in this register.
Wholesale copying is not allowed. If a donor has no license, only the pattern is re-implemented
and no code is copied verbatim.

Donor baselines read for this wave (resolved from the extracted snapshots):

| Donor | Ref | Commit SHA | License status |
|---|---|---|---|
| `blindmoon2020/NEXORA` | `main` | `3669c79a84afb556e61e5a98fdb3897785e64f8f` | No license file found — pattern only |
| `blindmoon2020/aurora-quant-platform` | `main` | `4351167be8d698c26f9313441eb00901a48c7db9` | MIT (`LICENSE`) |
| `blindmoon2020/AURORA-CAPITAL-` | `aurora-v2` | `44e2c1b1fd6b2928e380bec084a429afe0af3baa` | No license file found — content reference only |

## Adapted material

| # | Date | Donor repo & commit | Source path | What was adapted | Destination path in AURORA_PROJECT | Adaptation type | Ticket | Test evidence | Reviewer role |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 2026-12-28 | `NEXORA` `3669c79a84afb556e61e5a98fdb3897785e64f8f` | `src/nexora/suitability/governance.py`, `docs/STAGE6_PRIORITY3_SUITABILITY_BEHAVIOR_AUDIT.md` | Fail-closed release gate: an assessment that is not validated or needs human review may not drive a client allocation; the output is explicitly labelled `validated: false` and `review_required`. Re-implemented from the governance idea only; no NEXORA code was copied. | `aurora_v2/aurora/advice/psychometrics.py`, `aurora_v2/aurora/advice/models.py`, `aurora_v2/aurora/advice/psy_life.py`, `aurora_v2/aurora/web/onboarding_api.py` | Pattern re-implementation | P0-09 | `tests/test_psychometrics_hardening.py` (25 tests; run 2026-12-28, OK) | Market Psychologist + Security & Data |
| 2 | 2026-12-29 | `NEXORA` `3669c79a84afb556e61e5a98fdb3897785e64f8f` | `src/nexora/suitability/{governance,contradictions,audit_chain,review,assessment}.py`, `docs/P3_SUITABILITY_GOVERNANCE_AND_EVIDENCE_DESIGN.md`, `docs/P3_ASSESSMENT_ORCHESTRATOR.md` | Fail-closed suitability gate: exact approved policy revision with independent sign-off, purpose/tenant/subject/policy-bound consent and revocation, evidence verification/freshness/scope checks, exact-equality contradiction detection with no averaging, human review with separation of duties, appeals and linked re-review, and a tenant-scoped hash-linked decision ledger. Original re-implementation from the documented pattern only; no NEXORA code copied; names and structure differ. Onboarding bridge: `/api/suitability/precheck` composes the P0-09 psychometric score with this gate via a strict JSON boundary; a clean result only opens human review and never grants allocation/execution authority. | `aurora_v2/aurora/institutional/suitability_governance.py`, `aurora_v2/aurora/web/suitability_precheck.py`, `aurora_v2/aurora/web/onboarding_api.py`, `aurora_v2/aurora/web/app.py`, `aurora_v2/aurora/web/openapi.py`, `aurora_v2/docs/SUITABILITY_GOVERNANCE.md` | Pattern re-implementation | P0-05 / P1-07 | `tests/test_suitability_governance.py` (63 tests) + `tests/test_suitability_onboarding.py` (27 tests); combined run with `tests/test_psychometrics_hardening.py` 115 tests OK, 2026-12-29 | Security & Data + Software Engineer |

## Candidate references (not yet adapted; no claim of use)

| Donor | Source path | Intended ticket | Status |
|---|---|---|---|
| `NEXORA` | `src/nexora/security/tenant_context.py`, `storage/` | P0-04 / P1-01 | Reference only — RLS/tenant isolation to be evaluated in a later wave |
| `NEXORA` | `src/nexora/security/oidc.py`, `security/approval.py` | P1-01 | Reference only — SSO/approval pattern, not ported |
| `NEXORA` | `src/nexora/execution/` outbox/idempotency patterns | P1-03 | Reference only — not ported |
| `NEXORA` | `src/nexora/storage/migrations.py`, `backup_provider.py`, `security/data_policy.py` | P0-04 | Reference only — backup/restore and egress policy, not ported |
| `aurora-quant-platform` | `tests/test_risk.py`, `tests/test_allocation.py`, `tests/test_backtest.py`, `tests/test_turnover.py` | P1/P2 quant test wave | Reference only — MIT allows reuse with attribution, but nothing copied yet |
| `AURORA-CAPITAL-` | onboarding content / question bank | P1-05 / P1-08 | Content draft only, pending psychometric review — not merged into the instrument |

## Explicitly rejected (do not port)

| Donor | Material | Reason |
|---|---|---|
| `AURORA-CAPITAL-` | `security_system.py`, `backend/auth.py` | Claims not backed by tests; lower quality than AURORA's own auth. |
| `AURORA-CAPITAL-` | README claims ("match or exceed IBKR / BlackRock / …") | Contradicted by its own `analysis/weaknesses.md`; no evidence. |
| `NEXORA` | whole-repository copy, 3-file prototype UI | Out of AURORA's architecture; heavy; no license clarity. |
| `AURORA-CAPITAL-` | its old 12-question demo scoring as a live instrument | Superseded by canonical 24-item `psychometrics.py`; demo pages are marked noindex and deprecated. |

## Rules for adding a row

1. Reference a backlog ID (`P0-xx` / `P1-xx` / `P2-xx`).
2. Record the donor commit SHA (not only branch name) at adaptation time.
3. State the adaptation type honestly: `direct`, `pattern re-implementation`, `content draft`, or `reference only`.
4. Link the test or review that proves it works in AURORA_PROJECT.
5. If the donor has no license, do not copy code verbatim; take the pattern only and re-implement.
