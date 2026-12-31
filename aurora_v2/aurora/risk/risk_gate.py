"""Independent, fail-closed Risk Gate inspired by NEXORA institutional controls."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass(frozen=True)
class RiskGatePolicy:
    max_position_weight: float = 0.25
    max_drawdown_limit: float = 0.20
    require_suitability_approval: bool = True
    require_evidence: bool = True


@dataclass(frozen=True)
class RiskGateDecision:
    approved: bool
    reasons: List[str] = field(default_factory=list)
    evidence_hash: str = ""


def evaluate_risk_gate(
    proposal: Dict[str, Any],
    suitability: Dict[str, Any],
    policy: RiskGatePolicy = RiskGatePolicy(),
) -> RiskGateDecision:
    """Evaluate a portfolio proposal against independent risk & suitability controls.

    Fail-closed: return targets cannot override suitability or risk limits.
    """
    reasons: List[str] = []

    if policy.require_suitability_approval:
        if not suitability or suitability.get("review_required", True):
            reasons.append("suitability_review_required")

    weights: Dict[str, float] = proposal.get("weights") or {}
    if not weights:
        reasons.append("empty_portfolio_weights")
    else:
        for sym, w in weights.items():
            if w < 0:
                reasons.append(f"negative_weight:{sym}")
            if w > policy.max_position_weight:
                reasons.append(f"concentration_exceeded:{sym}:{w:.2f}>{policy.max_position_weight:.2f}")

    est_dd = float(proposal.get("estimated_max_drawdown", 0.0))
    if est_dd > policy.max_drawdown_limit:
        reasons.append(f"drawdown_limit_exceeded:{est_dd:.2f}>{policy.max_drawdown_limit:.2f}")

    if policy.require_evidence and not proposal.get("evidence_ids"):
        reasons.append("missing_evidence_provenance")

    payload = json.dumps({"proposal": proposal, "suitability": suitability, "reasons": reasons},
                         sort_keys=True, ensure_ascii=False)
    ev_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return RiskGateDecision(approved=(len(reasons) == 0), reasons=reasons, evidence_hash=ev_hash)
