"""Behavioral finance engine: Cronbach's alpha reliability & dynamic bias guardrails."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Sequence


@dataclass(frozen=True)
class BehavioralGuardrail:
    biases_detected: List[str] = field(default_factory=list)
    max_equity_cap: float = 1.0
    cooling_off_hours: int = 0
    escalate_to_human: bool = False
    recommendations: List[str] = field(default_factory=list)


def cronbach_alpha(item_matrix: Sequence[Sequence[float]]) -> float:
    """Compute Cronbach's alpha internal consistency for a respondents x items matrix."""
    if len(item_matrix) < 2 or not item_matrix[0] or len(item_matrix[0]) < 2:
        raise ValueError("need at least 2 respondents and 2 items")
    n_resp = len(item_matrix)
    n_items = len(item_matrix[0])

    item_vars: List[float] = []
    for j in range(n_items):
        col = [row[j] for row in item_matrix]
        mean = sum(col) / n_resp
        var = sum((x - mean) ** 2 for x in col) / (n_resp - 1)
        item_vars.append(var)

    totals = [sum(row) for row in item_matrix]
    t_mean = sum(totals) / n_resp
    t_var = sum((t - t_mean) ** 2 for t in totals) / (n_resp - 1)
    if t_var == 0:
        return 0.0
    alpha = (n_items / (n_items - 1)) * (1.0 - sum(item_vars) / t_var)
    return round(alpha, 4)


def evaluate_behavioral_guardrails(
    dimensions: Dict[str, float],
    market_drawdown: float = 0.0,
) -> BehavioralGuardrail:
    """Detect behavioral biases and emit portfolio construction guardrails."""
    biases: List[str] = []
    recs: List[str] = []
    cap = 1.0
    cooling = 0
    escalate = False

    loss_aversion = dimensions.get("loss_aversion", 50.0)
    emotional = dimensions.get("emotional_stability", 50.0)
    confidence = dimensions.get("confidence_calibration", 50.0)
    social = dimensions.get("social_influence", 50.0)

    if loss_aversion >= 70.0 or (market_drawdown >= 0.10 and emotional < 45.0):
        biases.append("panic_loss_aversion")
        cap = min(cap, 0.45)
        cooling = max(cooling, 24)
        recs.append("Cap equity exposure and enforce 24h cooling-off during drawdowns.")

    if confidence >= 80.0:
        biases.append("overconfidence")
        cap = min(cap, 0.65)
        recs.append("Limit single-asset concentration and require Risk Gate evidence.")

    if social >= 70.0:
        biases.append("herding_fomo")
        cooling = max(cooling, 12)
        recs.append("Apply 12h cooling-off before thematic or momentum allocations.")

    if len(biases) >= 2:
        escalate = True

    return BehavioralGuardrail(
        biases_detected=biases,
        max_equity_cap=round(cap, 2),
        cooling_off_hours=cooling,
        escalate_to_human=escalate,
        recommendations=recs,
    )
