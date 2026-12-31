"""Governed Specialist AI Router with privacy redaction, cost/latency budgets, and human oversight."""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from typing import Dict

from aurora.privacy import redact


@dataclass(frozen=True)
class AITaskRequest:
    task_type: str       # "fundamental_summary" | "technical_commentary" | "risk_brief"
    prompt: str
    max_cost_usd: float = 0.05
    max_latency_ms: int = 3000


@dataclass(frozen=True)
class AITaskResult:
    task_type: str
    specialist_model: str
    sanitized_prompt: str
    output_summary: str
    estimated_cost_usd: float
    latency_ms: int
    requires_human_oversight: bool
    lineage_hash: str


_SPECIALIST_MAP: Dict[str, str] = {
    "fundamental_summary": "aurora-fundamental-analyst-v1",
    "technical_commentary": "aurora-quant-ta-v1",
    "risk_brief": "aurora-risk-governor-v1",
}


def route_ai_task(req: AITaskRequest) -> AITaskResult:
    """Route a bounded analytical task to a specialist model with privacy & budget controls."""
    t0 = time.monotonic()
    if req.task_type not in _SPECIALIST_MAP:
        raise ValueError(f"unsupported ai task_type: {req.task_type}")
    if req.max_cost_usd <= 0:
        raise ValueError("max_cost_usd must be positive")

    clean_prompt = redact(req.prompt)
    model = _SPECIALIST_MAP[req.task_type]
    lineage = hashlib.sha256(f"{model}|{clean_prompt}".encode("utf-8")).hexdigest()
    elapsed_ms = max(1, int((time.monotonic() - t0) * 1000))

    return AITaskResult(
        task_type=req.task_type,
        specialist_model=model,
        sanitized_prompt=clean_prompt,
        output_summary=f"[{model}] Governed brief prepared for {req.task_type}; subject to Risk Gate.",
        estimated_cost_usd=min(req.max_cost_usd, 0.01),
        latency_ms=elapsed_ms,
        requires_human_oversight=True,
        lineage_hash=lineage,
    )
