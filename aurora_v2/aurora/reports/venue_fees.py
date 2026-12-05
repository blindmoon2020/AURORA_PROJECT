"""What a trade actually costs on each venue we name in an allocation.

`fee_schedule.py` already had three presets. An allocation names a venue per line (XNYS, XETRA,
LSE, TSE, HKEX, ASX, a crypto venue, TSE for Iran), so the report needs the cost of *that* line,
not a generic default. Every row carries `verified`: False means it is a published planning figure
that no broker has confirmed in writing, and the report must show it as such.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class Venue:
    code: str
    name: str
    commission_bps: float        # per side
    tax_bps_sell: float = 0.0    # stamp duty, transaction tax
    spread_bps: float = 0.0
    fx_bps: float = 0.0          # conversion cost for a non-domestic buyer
    verified: bool = False
    note: str = ""

    def round_trip_bps(self) -> float:
        return 2 * self.commission_bps + self.tax_bps_sell + self.spread_bps + self.fx_bps

    def cost_on(self, notional: float) -> float:
        return notional * self.round_trip_bps() / 10_000.0


VENUES: Dict[str, Venue] = {
    "XNYS": Venue("XNYS", "NYSE / Nasdaq (US)", 2.0, spread_bps=1.0, fx_bps=15.0,
                  note="کمیسیون صفر در کارگزاران تخفیفی؛ هزینه واقعی در تبدیل ارز است"),
    "XLON": Venue("XLON", "London Stock Exchange", 5.0, tax_bps_sell=50.0, spread_bps=2.0,
                  fx_bps=15.0, note="استمپ دیوتی ۰.۵٪ روی خرید سهام بریتانیا"),
    "XETR": Venue("XETR", "Xetra (Germany)", 6.0, tax_bps_sell=0.0, spread_bps=2.0, fx_bps=15.0),
    "XTKS": Venue("XTKS", "Tokyo Stock Exchange", 10.0, spread_bps=3.0, fx_bps=15.0),
    "XHKG": Venue("XHKG", "Hong Kong Exchange", 8.0, tax_bps_sell=13.0, spread_bps=3.0, fx_bps=15.0),
    "XASX": Venue("XASX", "Australian Securities Exchange", 8.0, spread_bps=3.0, fx_bps=15.0),
    "XTSE": Venue("XTSE", "Toronto Stock Exchange", 8.0, spread_bps=3.0, fx_bps=15.0),
    "TSE-IR": Venue("TSE-IR", "بورس تهران", 12.0, tax_bps_sell=50.0, spread_bps=20.0,
                    note="کارمزد کارگزاری و بورس حدود ۰.۴٪ هر طرف؛ مالیات نقل و انتقال ۰.۵٪ فروش"),
    "CRYPTO": Venue("CRYPTO", "صرافی رمزارز", 10.0, spread_bps=8.0,
                    note="میکر/تیکر متفاوت است؛ عدد محافظه‌کارانه"),
    "FX": Venue("FX", "بازار ارز (ECN)", 1.0, spread_bps=2.0),
}


def table(notional: float = 100_000_000.0) -> List[Dict[str, object]]:
    """Every venue with its round-trip cost on a given notional, unverified rows flagged."""
    return [{"code": v.code, "name": v.name, "round_trip_bps": round(v.round_trip_bps(), 1),
             "cost": round(v.cost_on(notional), 2), "verified": v.verified,
             "status": "تأییدشده" if v.verified else "تأییدنشده", "note": v.note}
            for v in sorted(VENUES.values(), key=lambda v: v.round_trip_bps())]


def allocation_cost(lines: List[Dict[str, object]], total: float) -> Dict[str, object]:
    """Cost of a whole allocation, line by line, plus the weighted average in bps."""
    rows, total_cost, weighted = [], 0.0, 0.0
    for line in lines:
        venue = VENUES.get(str(line.get("venue", "")))
        weight = float(line.get("weight", 0.0))
        notional = total * weight
        if venue is None:
            rows.append({**line, "cost": None, "round_trip_bps": None,
                         "problem": "بورس ناشناخته؛ هزینه محاسبه نشد"})
            continue
        cost = venue.cost_on(notional)
        total_cost += cost
        weighted += weight * venue.round_trip_bps()
        rows.append({**line, "cost": round(cost, 2), "round_trip_bps": round(venue.round_trip_bps(), 1),
                     "verified": venue.verified})
    return {"lines": rows, "total_cost": round(total_cost, 2),
            "weighted_bps": round(weighted, 1),
            "note": "هزینه‌ها برنامه‌ریزی‌اند نه اندازه‌گیری‌شده؛ ردیف تأییدنشده یعنی کارگزار کتباً تأیید نکرده"}
