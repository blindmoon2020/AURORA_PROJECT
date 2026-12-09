"""Intermarket Correlation Analysis Engine for Aurora Platform.
Measures rolling correlation between US Dollar Index (DXY), Gold (XAUUSD), and Crypto (BTC).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional
import math


@dataclass(frozen=True)
class IntermarketState:
    primary_symbol: str
    dxy_trend: str                # "BULLISH_STRONG", "BEARISH_STRONG", "NEUTRAL"
    correlation_with_dxy: Optional[float]  # Range [-1.0, 1.0]; None when not measurable
    market_regime: str            # "NORMAL_INVERSE", "CO_MOVING_ANOMALY", "DECOUPLED", "INSUFFICIENT_DATA"
    macro_adjustment_score: float # Multiplier to adjust trading confidence


class IntermarketCorrelationEngine:
    """Evaluates intermarket dynamics, focusing on DXY impact on precious metals and digital assets."""

    MIN_POINTS = 5

    @staticmethod
    def calculate_pearson_correlation(series_a: List[float], series_b: List[float]) -> Optional[float]:
        """Pearson r, or None when the sample cannot support an estimate.

        Fixed on integration: the inherited version returned 0.0 for fewer than five points
        and for zero-variance input. A risk system must be able to tell "not measured" from
        "measured as uncorrelated", so insufficient data now returns None instead of a number.
        """
        n = min(len(series_a), len(series_b))
        if n < IntermarketCorrelationEngine.MIN_POINTS:
            return None

        a = series_a[-n:]
        b = series_b[-n:]

        mean_a = sum(a) / n
        mean_b = sum(b) / n

        num = sum((a[i] - mean_a) * (b[i] - mean_b) for i in range(n))
        den_a = math.sqrt(sum((x - mean_a) ** 2 for x in a))
        den_b = math.sqrt(sum((y - mean_b) ** 2 for y in b))

        if den_a == 0 or den_b == 0:
            return None

        return round(num / (den_a * den_b), 3)

    def analyze_intermarket_impact(
        self,
        target_symbol: str,
        target_prices: List[float],
        dxy_prices: List[float],
    ) -> IntermarketState:
        """Analyzes how DXY shifts impact Gold, Silver, or Crypto assets."""
        corr = self.calculate_pearson_correlation(target_prices, dxy_prices)

        # Determine the DXY trend from recent prices. Guarded: the inherited version indexed
        # [-5] whenever there were at least two prices, so a four-point series raised IndexError.
        dxy_trend = "NEUTRAL"
        lookback = IntermarketCorrelationEngine.MIN_POINTS
        if len(dxy_prices) >= lookback:
            if dxy_prices[-1] > dxy_prices[-lookback]:
                dxy_trend = "BULLISH_STRONG"
            elif dxy_prices[-1] < dxy_prices[-lookback]:
                dxy_trend = "BEARISH_STRONG"

        # Regime classification. No correlation estimate means no regime call: a risk platform
        # must say "unknown" rather than fall through to a neutral multiplier that looks measured.
        sym = target_symbol.upper()
        if corr is None:
            regime = "INSUFFICIENT_DATA"
            score = 1.0
        elif "XAU" in sym or "BTC" in sym:
            if corr < -0.3:
                regime = "NORMAL_INVERSE"
                score = 1.2
            elif corr > 0.3:
                regime = "CO_MOVING_ANOMALY"
                score = 0.7
            else:
                regime = "DECOUPLED"
                score = 1.0
        else:
            regime = "DECOUPLED"
            score = 1.0

        return IntermarketState(
            primary_symbol=sym,
            dxy_trend=dxy_trend,
            correlation_with_dxy=corr,
            market_regime=regime,
            macro_adjustment_score=score,
        )
