"""Threshold alerts: the platform tells the client, instead of the client watching the platform.

An alert is a claim about the world, so it carries the value that tripped it, the threshold, and
when it was evaluated. Nothing here sends a message; it produces events that the outbox delivers,
which keeps the "who was told and when" question answerable months later.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence


@dataclass(frozen=True)
class Alert:
    kind: str            # drift | drawdown | price_above | price_below | stale_data
    subject: str
    message: str
    value: float
    threshold: float
    severity: str = "info"      # info | warning | critical

    def to_dict(self) -> Dict[str, object]:
        return {"kind": self.kind, "subject": self.subject, "message": self.message,
                "value": round(self.value, 6), "threshold": self.threshold,
                "severity": self.severity}


def drift_alerts(current: Dict[str, float], targets: Dict[str, float],
                 tolerance: float = 0.02) -> List[Alert]:
    out: List[Alert] = []
    for symbol in sorted(set(current) | set(targets)):
        gap = float(current.get(symbol, 0.0)) - float(targets.get(symbol, 0.0))
        if abs(gap) > tolerance:
            out.append(Alert("drift", symbol,
                             f"{symbol}: انحراف {gap:+.1%} از وزن هدف (تحمل {tolerance:.0%})",
                             gap, tolerance, "warning"))
    return out


def drawdown_alert(equity_series: Sequence[float], threshold: float = 0.10) -> Optional[Alert]:
    """Peak-to-trough on the observed series, positive number."""
    if len(equity_series) < 2:
        return None
    peak, worst = equity_series[0], 0.0
    for value in equity_series:
        peak = max(peak, value)
        if peak > 0:
            worst = max(worst, (peak - value) / peak)
    if worst <= threshold:
        return None
    return Alert("drawdown", "portfolio",
                 f"افت از سقف {worst:.1%} از آستانه {threshold:.0%} گذشت", worst, threshold,
                 "critical" if worst > 2 * threshold else "warning")


def price_alerts(quotes: Dict[str, float], above: Optional[Dict[str, float]] = None,
                 below: Optional[Dict[str, float]] = None) -> List[Alert]:
    out: List[Alert] = []
    for symbol, level in (above or {}).items():
        price = quotes.get(symbol)
        if price is not None and price > level:
            out.append(Alert("price_above", symbol,
                             f"{symbol} بالای {level:,.2f} است ({price:,.2f})", price, level))
    for symbol, level in (below or {}).items():
        price = quotes.get(symbol)
        if price is not None and price < level:
            out.append(Alert("price_below", symbol,
                             f"{symbol} زیر {level:,.2f} است ({price:,.2f})", price, level,
                             "warning"))
    return out


def stale_data_alerts(ages_seconds: Dict[str, int], max_age: int = 900) -> List[Alert]:
    """A price older than the tolerance is a bug, not a market condition."""
    return [Alert("stale_data", symbol,
                  f"داده {symbol} از {age} ثانیه پیش است (حد {max_age})", age, max_age,
                  "critical")
            for symbol, age in ages_seconds.items() if age > max_age]


def publish(alerts: Iterable[Alert], outbox, topic: str = "alert.raised") -> int:
    """Queue every alert on the transactional outbox. Returns how many were queued."""
    count = 0
    for alert in alerts:
        outbox.enqueue(topic, alert.to_dict())
        count += 1
    return count
