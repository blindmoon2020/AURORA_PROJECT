"""The client's own balance sheet: what they own, how fast it turns into cash, what is already promised.

Two rules make this module different from a net-worth calculator.

1. Nothing is read without permission. `permission=False` returns a refusal, not a zero, because a
   silent zero reads like "this client owns nothing" and would size a portfolio off a lie.
2. Illiquid assets are counted at a haircut, not at the price the client quotes. A house is not
   investable capital next month; treating it as such is how a client ends up over-allocated.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

# days to turn into spendable cash, and the share of the quoted value we are willing to count
LIQUIDITY: Dict[str, Tuple[int, float]] = {
    "cash": (1, 1.00),
    "deposit": (7, 1.00),
    "gold": (3, 0.95),
    "equity": (3, 0.90),
    "fund": (7, 0.95),
    "crypto": (2, 0.85),
    "property": (180, 0.70),
    "receivable": (90, 0.50),
    "other": (30, 0.50),
}

EMERGENCY_MONTHS = 6.0


@dataclass(frozen=True)
class Asset:
    kind: str
    value: float
    label: str = ""

    @property
    def counted(self) -> float:
        return self.value * LIQUIDITY.get(self.kind, (30, 0.50))[1]

    @property
    def days(self) -> int:
        return LIQUIDITY.get(self.kind, (30, 0.50))[0]


@dataclass(frozen=True)
class Need:
    label: str
    amount: float
    due_days: int


@dataclass
class BalanceSheet:
    permission: bool
    total: float = 0.0
    liquid: float = 0.0
    illiquid: float = 0.0
    needs_due: float = 0.0
    emergency: float = 0.0
    investable: float = 0.0
    rows: List[Dict[str, object]] = field(default_factory=list)
    gaps: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, object]:
        return {"permission": self.permission, "total": round(self.total, 2),
                "liquid": round(self.liquid, 2), "illiquid": round(self.illiquid, 2),
                "needs_due": round(self.needs_due, 2), "emergency": round(self.emergency, 2),
                "investable": round(self.investable, 2), "rows": self.rows,
                "gaps": self.gaps, "notes": self.notes}


def investable(assets: Sequence[Asset], needs: Sequence[Need], monthly_spend: float,
               permission: bool) -> BalanceSheet:
    """Investable capital = liquid, haircut-adjusted assets minus near-term needs and the buffer."""
    sheet = BalanceSheet(permission=permission)
    if not permission:
        sheet.gaps.append("بدون اجازه صریح مشتری، فهرست دارایی‌ها دریافت و پردازش نمی‌شود")
        return sheet
    if not assets:
        sheet.gaps.append("هیچ دارایی‌ای ثبت نشده است؛ سرمایه قابل سرمایه‌گذاری نامعلوم است")
        return sheet
    if monthly_spend < 0:
        sheet.gaps.append("هزینه ماهانه نمی‌تواند منفی باشد")
        return sheet

    for a in assets:
        counted = a.counted
        sheet.total += a.value
        if a.days <= 7:
            sheet.liquid += counted
        else:
            sheet.illiquid += counted
        sheet.rows.append({"label": a.label or a.kind, "kind": a.kind, "value": round(a.value, 2),
                           "counted": round(counted, 2), "days": a.days,
                           "haircut": round(1 - (counted / a.value if a.value else 0), 2)})

    horizon = 365
    sheet.needs_due = sum(n.amount for n in needs if n.due_days <= horizon)
    sheet.emergency = monthly_spend * EMERGENCY_MONTHS
    sheet.investable = sheet.liquid - sheet.needs_due - sheet.emergency

    if sheet.investable < 0:
        sheet.gaps.append(
            f"دارایی نقدی پس از تعهدات و ذخیره احتیاط ({sheet.emergency:,.0f}) کافی نیست؛ "
            f"کمبود {-sheet.investable:,.0f}")
    if sheet.illiquid > sheet.liquid:
        sheet.notes.append("بیشتر ثروت این مشتری غیرنقد است؛ سبد باید کوچک و نقدپذیر بماند")
    if not needs:
        sheet.notes.append("تعهد زمانی ثبت نشده است؛ ذخیره احتیاط بر پایه هزینه ماهانه گرفته شد")
    return sheet
