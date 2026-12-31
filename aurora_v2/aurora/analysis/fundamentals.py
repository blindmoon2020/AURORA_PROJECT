"""Institutional fundamental valuation & multi-factor scoring engine."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass(frozen=True)
class FundamentalInput:
    symbol: str
    pe_ratio: float
    pb_ratio: float
    ev_to_ebitda: float
    roe: float               # e.g. 0.18 for 18%
    debt_to_equity: float
    fcf_yield: float         # e.g. 0.05 for 5%
    revenue_growth: float    # YoY, e.g. 0.12 for 12%
    dividend_yield: float = 0.0


@dataclass(frozen=True)
class FundamentalReport:
    symbol: str
    score: float             # 0..100
    verdict: str             # "UNDERVALUED" | "FAIR" | "OVERVALUED"
    highlights: List[str] = field(default_factory=list)


def score_fundamentals(data: FundamentalInput) -> FundamentalReport:
    """Compute a transparent, evidence-backed 0-100 fundamental score."""
    score = 50.0
    highlights: List[str] = []

    if 0 < data.pe_ratio <= 15:
        score += 12.0
        highlights.append("attractive_pe")
    elif data.pe_ratio > 35 or data.pe_ratio <= 0:
        score -= 10.0
        highlights.append("elevated_or_negative_pe")

    if 0 < data.ev_to_ebitda <= 10:
        score += 10.0
        highlights.append("healthy_ev_ebitda")
    elif data.ev_to_ebitda > 22:
        score -= 8.0

    if data.roe >= 0.15:
        score += 12.0
        highlights.append("strong_roe")
    elif data.roe < 0.05:
        score -= 8.0

    if data.debt_to_equity <= 0.8:
        score += 8.0
        highlights.append("conservative_leverage")
    elif data.debt_to_equity > 2.0:
        score -= 10.0
        highlights.append("high_leverage_risk")

    if data.fcf_yield >= 0.04:
        score += 10.0
        highlights.append("strong_fcf_yield")

    if data.revenue_growth >= 0.10:
        score += 8.0
        highlights.append("solid_revenue_growth")

    if data.dividend_yield >= 0.02:
        score += 3.0

    bounded = round(max(0.0, min(100.0, score)), 2)
    if bounded >= 70.0:
        verdict = "UNDERVALUED"
    elif bounded >= 45.0:
        verdict = "FAIR"
    else:
        verdict = "OVERVALUED"

    return FundamentalReport(
        symbol=data.symbol,
        score=bounded,
        verdict=verdict,
        highlights=highlights,
    )
