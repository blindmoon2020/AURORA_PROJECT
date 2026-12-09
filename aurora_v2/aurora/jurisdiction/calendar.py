"""Two calendars, one clock: Jalali for Iran, Gregorian for everything else.

A platform that trades Tehran and New York on the same day cannot treat the Persian
calendar as a display detail. Settlement dates, trading days, contract expiries and
reporting periods all differ, and the Iranian week starts on Saturday, not Monday.

The conversion follows the Borkowski algorithm used by jalaali-js, which is exact for
the years this platform will ever trade (1178 to 1633 AP). Integer arithmetic only, so
it runs on the same zero-dependency core as the rest of the trunk.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from enum import IntEnum

_BREAKS = (
    -61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181,
    1210, 1635, 2060, 2097, 2192, 2262, 2324, 2394, 2456, 3178,
)


def _div(a: int, b: int) -> int:
    """Truncating division, matching the reference algorithm's semantics."""
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def _mod(a: int, b: int) -> int:
    return a - _div(a, b) * b


class Weekday(IntEnum):
    """ISO weekday numbering. Saturday is 6, which is why the Iranian week wraps."""

    MONDAY = 1
    TUESDAY = 2
    WEDNESDAY = 3
    THURSDAY = 4
    FRIDAY = 5
    SATURDAY = 6
    SUNDAY = 7


@dataclass(frozen=True, order=True)
class JalaliDate:
    year: int
    month: int
    day: int

    def __post_init__(self) -> None:
        if not 1 <= self.month <= 12:
            raise ValueError(f"Jalali month out of range: {self.month}")
        if not 1 <= self.day <= self.month_length(self.year, self.month):
            raise ValueError(
                f"day {self.day} is not valid in Jalali month {self.month} of {self.year}"
            )

    @staticmethod
    def is_leap(year: int) -> bool:
        return _jal_cal(year)[1] == 0

    @staticmethod
    def month_length(year: int, month: int) -> int:
        if month <= 6:
            return 31
        if month <= 11:
            return 30
        return 30 if JalaliDate.is_leap(year) else 29

    @property
    def month_name_fa(self) -> str:
        return _JALALI_MONTHS_FA[self.month - 1]

    def to_gregorian(self) -> date:
        return _day_number_to_gregorian(_jalali_to_day_number(self.year, self.month, self.day))

    def weekday(self) -> Weekday:
        return Weekday(self.to_gregorian().isoweekday())

    def add_days(self, days: int) -> "JalaliDate":
        return from_gregorian(self.to_gregorian() + timedelta(days=days))

    def isoformat(self) -> str:
        return f"{self.year:04d}-{self.month:02d}-{self.day:02d}"

    def __str__(self) -> str:
        return self.isoformat()


_JALALI_MONTHS_FA = (
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
)


def _jal_cal(jy: int) -> tuple[int, int]:
    """Return (day of March on which Farvardin 1 falls, leap offset).

    The offset is the reference algorithm's raw value: 0 marks a leap year, and 1 is the
    only other value the conversion arithmetic distinguishes. Do not read it as a boolean.
    """
    if not _BREAKS[0] <= jy < _BREAKS[-1]:
        raise ValueError(f"Jalali year outside the supported range: {jy}")
    gy = jy + 621
    leap_j = -14
    jp = _BREAKS[0]
    jump = 0
    for jm in _BREAKS[1:]:
        jump = jm - jp
        if jy < jm:
            break
        leap_j += _div(jump, 33) * 8 + _div(_mod(jump, 33), 4)
        jp = jm
    n = jy - jp
    leap_j += _div(n, 33) * 8 + _div(_mod(n, 33) + 3, 4)
    if _mod(jump, 33) == 4 and jump - n == 4:
        leap_j += 1
    leap_g = _div(gy, 4) - _div((_div(gy, 100) + 1) * 3, 4) - 150
    march = 20 + leap_j - leap_g
    if jump - n < 6:
        n = n - jump + _div(jump + 4, 33) * 33
    leap = _mod(_mod(n + 1, 33) - 1, 4)
    if leap == -1:
        leap = 4
    return march, leap


def _gregorian_to_day_number(gy: int, gm: int, gd: int) -> int:
    d = (
        _div((gy + _div(gm - 8, 6) + 100100) * 1461, 4)
        + _div(153 * _mod(gm + 9, 12) + 2, 5)
        + gd
        - 34840408
    )
    return d - _div(_div(gy + 100100 + _div(gm - 8, 6), 100) * 3, 4) + 752


def _day_number_to_gregorian(jdn: int) -> date:
    j = 4 * jdn + 139361631
    j = j + _div(_div(4 * jdn + 183187720, 146097) * 3, 4) * 4 - 3908
    i = _div(_mod(j, 1461), 4) * 5 + 308
    gd = _div(_mod(i, 153), 5) + 1
    gm = _mod(_div(i, 153), 12) + 1
    gy = _div(j, 1461) - 100100 + _div(8 - gm, 6)
    return date(gy, gm, gd)


def _jalali_to_day_number(jy: int, jm: int, jd: int) -> int:
    march, _ = _jal_cal(jy)
    return (
        _gregorian_to_day_number(jy + 621, 3, march)
        + (jm - 1) * 31
        - _div(jm, 7) * (jm - 7)
        + jd
        - 1
    )


def from_gregorian(value: date) -> JalaliDate:
    """Convert a Gregorian date to Jalali."""
    jdn = _gregorian_to_day_number(value.year, value.month, value.day)
    gy = _day_number_to_gregorian(jdn).year
    jy = gy - 621
    march, leap = _jal_cal(jy)
    first = _gregorian_to_day_number(gy, 3, march)
    k = jdn - first
    if k >= 0:
        if k <= 185:
            return JalaliDate(jy, 1 + _div(k, 31), _mod(k, 31) + 1)
        k -= 186
    else:
        jy -= 1
        k += 179
        if leap == 1:
            k += 1
    return JalaliDate(jy, 7 + _div(k, 30), _mod(k, 30) + 1)


def to_gregorian(jy: int, jm: int, jd: int) -> date:
    """Convert a Jalali date to Gregorian."""
    JalaliDate(jy, jm, jd)  # validation
    return _day_number_to_gregorian(_jalali_to_day_number(jy, jm, jd))


@dataclass(frozen=True)
class TradingCalendar:
    """Which days a venue is actually open.

    `week` holds ISO weekdays. Iran's exchange week is Saturday to Wednesday, which no
    Monday-to-Friday assumption survives.
    """

    market_code: str
    week: frozenset[int]
    holidays: frozenset[date] = frozenset()

    def is_trading_day(self, day: date) -> bool:
        return day.isoweekday() in self.week and day not in self.holidays

    def next_trading_day(self, day: date, inclusive: bool = False) -> date:
        cursor = day if inclusive else day + timedelta(days=1)
        for _ in range(30):
            if self.is_trading_day(cursor):
                return cursor
            cursor += timedelta(days=1)
        raise ValueError(f"no trading day found within 30 days of {day} on {self.market_code}")

    def settle(self, trade_date: date, days: int) -> date:
        """Add `days` trading days, skipping closures."""
        if days < 0:
            raise ValueError("settlement days cannot be negative")
        cursor = self.next_trading_day(trade_date)
        for _ in range(days - 1):
            cursor = self.next_trading_day(cursor)
        return cursor if days else trade_date
