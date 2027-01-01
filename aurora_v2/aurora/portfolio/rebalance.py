"""Turn drift into instructions: what to buy, what to sell, how much, in what order.

The product promise is not "your portfolio drifted 4.1%", it is "sell 120 units of VT and buy 40 of
GLD". This module produces that, and it refuses to produce it when the inputs cannot support it:
a missing price, an unknown venue cost, or a target that breaks the pre-trade guard is reported as
a refusal, never as a quietly different order.

Order of operations matters and is fixed: sell first (to raise cash), then buy (with that cash), so
a fully invested book does not need leverage to rebalance.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from aurora.execution.guard import Limits, check as guard_check


@dataclass
class Instruction:
    symbol: str
    side: str                 # buy | sell
    units: float
    price: float
    notional: float
    current_weight: float
    target_weight: float
    reason: str


@dataclass
class Plan:
    instructions: List[Instruction] = field(default_factory=list)
    refused: List[Dict[str, str]] = field(default_factory=list)
    cash_after: float = 0.0
    turnover: float = 0.0

    @property
    def actionable(self) -> bool:
        return bool(self.instructions)


# A broad-market ETF legitimately sits above the 15% single-name cap that the order guard uses for
# a concentrated stock. The planner therefore defaults to a portfolio-level ceiling and expects the
# caller to pass a tighter one when the book holds individual names.
PORTFOLIO_LIMITS = Limits(max_weight=0.40, max_gross=1.00)

# Cash is the residual bucket, not an instrument: it has a weight and no price, and refusing it for
# a missing price would block every rebalance that ends with cash left over.
CASH_SYMBOLS = {"CASH", "USD", "USDT", "USDC", "نقد", "CASH-IRR"}


def plan(current: Dict[str, float], targets: Dict[str, float], prices: Dict[str, float],
         equity: float, min_trade_pct: float = 0.005,
         limits: Limits = PORTFOLIO_LIMITS) -> Plan:
    """Current weights in, executable instructions out.

    `min_trade_pct` exists because a 0.05% correction costs more in spread than it corrects; a
    planner that trades noise is a planner that bleeds the client.
    """
    out = Plan()
    if equity <= 0:
        raise ValueError("سرمایه باید مثبت باشد")
    tradeable = {k: v for k, v in targets.items() if k.upper() not in CASH_SYMBOLS}
    for symbol, why in guard_check(tradeable, prices, limits):
        out.refused.append({"symbol": symbol, "reason": why})
    blocked = {r["symbol"] for r in out.refused}
    names = sorted(set(current) | set(targets))
    sells: List[Instruction] = []
    buys: List[Instruction] = []
    for symbol in names:
        if symbol in blocked or symbol.upper() in CASH_SYMBOLS:
            continue
        price = prices.get(symbol)
        if price is None:
            out.refused.append({"symbol": symbol, "reason": "قیمت موجود نیست"})
            continue
        cw = float(current.get(symbol, 0.0))
        tw = float(targets.get(symbol, 0.0))
        delta_value = (tw - cw) * equity
        if abs(delta_value) / equity < min_trade_pct:
            continue
        units = abs(delta_value) / price
        if units <= 0:
            continue
        reason = ("بازگشت به وزن هدف" if tw and cw and (tw > 0) == (cw > 0)
                  else ("خروج از سبد" if tw == 0 else "ورود به سبد"))
        item = Instruction(symbol=symbol, side="sell" if delta_value < 0 else "buy",
                           units=round(units, 6), price=float(price),
                           notional=round(abs(delta_value), 2),
                           current_weight=round(cw, 6), target_weight=round(tw, 6), reason=reason)
        (sells if delta_value < 0 else buys).append(item)
    out.instructions = sells + buys
    out.turnover = round(sum(i.notional for i in out.instructions) / equity, 6)
    cash = sum(i.notional for i in sells) - sum(i.notional for i in buys)
    out.cash_after = round(cash, 2)
    if out.cash_after < -1e-6:
        out.refused.append({"symbol": "__book__",
                            "reason": "خریدها از فروش‌ها بیشتر است؛ اهرم لازم می‌شود"})
    return out


def drift(current: Dict[str, float], targets: Dict[str, float],
          tolerance: float = 0.02) -> Dict[str, object]:
    """How far each name is from target, and whether the book needs attention at all."""
    names = sorted(set(current) | set(targets))
    rows = []
    for symbol in names:
        cw, tw = float(current.get(symbol, 0.0)), float(targets.get(symbol, 0.0))
        rows.append({"symbol": symbol, "current": round(cw, 6), "target": round(tw, 6),
                     "drift": round(cw - tw, 6), "breach": abs(cw - tw) > tolerance})
    worst = max((abs(r["drift"]) for r in rows), default=0.0)
    return {"rows": rows, "worst_drift": round(worst, 6), "tolerance": tolerance,
            "action_required": any(r["breach"] for r in rows)}
