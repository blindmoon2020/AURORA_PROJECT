"""Pre-trade guard and ticket bridge, adopted from AURORA-CAPITAL- with two fixes.

The other repository had the right instinct: a human copying orders into a broker with no API
needs sized, expiring tickets, and the risk budget must be checked *before* the ticket exists.
What it did not have was a refusal path that a test could hold on to, so this module returns
reasons instead of raising, and it never invents a fill.

Adapted, not copied: the limits are ours, the rounding rule is ours, and a target without a
price is skipped with a named reason rather than silently dropped.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class Limits:
    max_weight: float = 0.15          # per name
    max_gross: float = 1.00           # fully invested is the ceiling, not 1.5
    max_names: int = 40
    min_ticket_value: float = 0.0     # below this, a ticket costs more than it moves


@dataclass
class Ticket:
    symbol: str
    side: str
    units: float
    limit_price: float
    value: float
    expires_ts: int
    decision_id: str


@dataclass
class GuardResult:
    tickets: List[Ticket] = field(default_factory=list)
    refused: List[Tuple[str, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.tickets)


def check(targets: Dict[str, float], prices: Dict[str, float],
          limits: Limits = Limits()) -> List[Tuple[str, str]]:
    """Every reason the target book would be refused, before any ticket is built."""
    reasons: List[Tuple[str, str]] = []
    gross = sum(abs(w) for w in targets.values())
    if gross > limits.max_gross + 1e-9:
        reasons.append(("__book__", f"ناخالص {gross:.0%} از سقف {limits.max_gross:.0%} بیشتر است"))
    if len([s for s, w in targets.items() if abs(w) > 1e-9]) > limits.max_names:
        reasons.append(("__book__", f"تعداد نام‌ها از {limits.max_names} بیشتر است"))
    for sym, weight in sorted(targets.items()):
        if abs(weight) > limits.max_weight + 1e-9:
            reasons.append((sym, f"وزن {weight:.1%} از سقف تک‌نام {limits.max_weight:.0%} بیشتر است"))
        if abs(weight) > 1e-9 and sym not in prices:
            reasons.append((sym, "قیمت تصمیم موجود نیست؛ بلیت بدون قیمت ساخته نمی‌شود"))
    return reasons


def tickets(targets: Dict[str, float], prices: Dict[str, float], equity: float,
            decision_id: str, now_ts: int, ttl_seconds: int = 6 * 3600,
            limit_buffer_bps: float = 0.0, limits: Limits = Limits()) -> GuardResult:
    """Target weights in, broker-ready tickets out. Refusals are returned, never hidden."""
    out = GuardResult()
    reasons = check(targets, prices, limits)
    out.refused.extend(reasons)
    if any(sym == "__book__" for sym, _ in reasons):
        return out
    blocked = {sym for sym, _ in reasons}
    for sym, weight in sorted(targets.items()):
        if sym in blocked or abs(weight) < 1e-9:
            continue
        price = float(prices[sym])
        value = abs(weight) * equity
        if value < limits.min_ticket_value:
            out.refused.append((sym, f"ارزش بلیت {value:,.0f} زیر کف است"))
            continue
        buffer_ = price * limit_buffer_bps / 10_000.0
        out.tickets.append(Ticket(
            symbol=sym, side="buy" if weight > 0 else "sell",
            units=round(value / price, 6),
            limit_price=round(price + buffer_ if weight > 0 else price - buffer_, 4),
            value=round(value, 2), expires_ts=now_ts + ttl_seconds, decision_id=decision_id))
    return out
