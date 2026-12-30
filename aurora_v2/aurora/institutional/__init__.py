"""Institutional layer: the absorbed strengths of the sibling repositories.

Provenance, per subpackage:
  risk/        NEXORA  (independent risk gate, evidence, state)         pure stdlib
  security/    NEXORA  (approval, data policy, egress, identity, signing) + quant-platform (vault, 2FA, defects fixed)
  governance/  NEXORA  (decision ledger)
  operations/  NEXORA  (resilience)
  markets/     aurora-quant-platform (intermarket, stress, portfolio models, journal, plugins)
  experimental/quarantined heuristics; never on a decision path
  suitability.py  AURORA-CAPITAL- (classification model, rewritten)
  suitability_governance.py  NEXORA pattern, re-implemented (policy/consent/evidence gate,
                             human review, appeals, hash-linked ledger; no authority granted)
  suitability_store.py       original SQLite store for that ledger (append-only triggers,
                             tenant/aggregate-scoped chains, checkpoints; no authority granted)

Every module here is standard-library only, so the trunk keeps its zero-dependency core.
"""
