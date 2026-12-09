"""Venue rules for Tehran and for the rest of the world, in one place.

The differences that break naive systems are not cosmetic: the Iranian week runs Saturday
to Wednesday, Iranian equities have a hard daily price band and no short selling, and
settlement cycles differ. Every rule here is data, so a new venue is a registry entry
rather than a code branch.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from .calendar import TradingCalendar

_IRAN_WEEK = frozenset({6, 7, 1, 2, 3})      # Saturday, Sunday, Monday, Tuesday, Wednesday
_WESTERN_WEEK = frozenset({1, 2, 3, 4, 5})   # Monday to Friday
_GULF_WEEK = frozenset({1, 2, 3, 4, 5})


class UnknownMarket(KeyError):
    pass


@dataclass(frozen=True)
class Market:
    code: str
    name: str
    country: str
    currency: str
    timezone: str
    calendar: TradingCalendar
    settlement_days: int
    #: Hard daily price band as a percentage, or None when the venue uses volatility
    #: auctions or bands instead of a fixed limit.
    price_limit_pct: Decimal | None
    #: Units per lot, or None when it is instrument-specific and must be read from the
    #: instrument record rather than assumed.
    lot_size: int | None
    short_selling_allowed: bool
    #: Which identity scheme a participant must hold to trade here.
    participant_id_scheme: str

    def __post_init__(self) -> None:
        ZoneInfo(self.timezone)  # fail fast on a bad timezone
        if self.settlement_days < 0:
            raise ValueError("settlement_days cannot be negative")
        if self.price_limit_pct is not None and not (0 < self.price_limit_pct <= 100):
            raise ValueError("price_limit_pct must be in (0, 100]")

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    def local_now(self, now: datetime) -> datetime:
        if now.tzinfo is None:
            raise ValueError("now must be timezone aware")
        return now.astimezone(self.tz)

    def is_open(self, day: date) -> bool:
        return self.calendar.is_trading_day(day)

    def settle(self, trade_date: date) -> date:
        return self.calendar.settle(trade_date, self.settlement_days)

    def clamp_to_band(self, previous_close: Decimal, proposed: Decimal) -> Decimal:
        """Clamp a price into the venue's daily band.

        Iran enforces this hard, so an order outside the band is simply not accepted. Where
        no band exists the price passes through untouched.
        """
        if self.price_limit_pct is None:
            return proposed
        band = self.price_limit_pct / Decimal(100)
        low = previous_close * (Decimal(1) - band)
        high = previous_close * (Decimal(1) + band)
        return min(max(proposed, low), high)


def _cal(code: str, week: frozenset[int]) -> TradingCalendar:
    return TradingCalendar(market_code=code, week=week)


_TSE = Market(
    code="TSETMC",
    name="Tehran Stock Exchange",
    country="IR",
    currency="IRR",
    timezone="Asia/Tehran",
    calendar=_cal("TSETMC", _IRAN_WEEK),
    settlement_days=2,
    price_limit_pct=Decimal("5"),
    lot_size=1,
    short_selling_allowed=False,
    participant_id_scheme="iran_national_id",
)

_IFB = Market(
    code="IFB",
    name="Iran Fara Bourse",
    country="IR",
    currency="IRR",
    timezone="Asia/Tehran",
    calendar=_cal("IFB", _IRAN_WEEK),
    settlement_days=2,
    price_limit_pct=Decimal("5"),
    lot_size=1,
    short_selling_allowed=False,
    participant_id_scheme="iran_national_id",
)

_REGISTRY: dict[str, Market] = {
    m.code: m
    for m in (
        _TSE,
        _IFB,
        Market(
            code="XNYS",
            name="New York Stock Exchange",
            country="US",
            currency="USD",
            timezone="America/New_York",
            calendar=_cal("XNYS", _WESTERN_WEEK),
            settlement_days=1,
            price_limit_pct=None,
            lot_size=1,
            short_selling_allowed=True,
            participant_id_scheme="us_tax_id",
        ),
        Market(
            code="XNAS",
            name="Nasdaq",
            country="US",
            currency="USD",
            timezone="America/New_York",
            calendar=_cal("XNAS", _WESTERN_WEEK),
            settlement_days=1,
            price_limit_pct=None,
            lot_size=1,
            short_selling_allowed=True,
            participant_id_scheme="us_tax_id",
        ),
        Market(
            code="XLON",
            name="London Stock Exchange",
            country="GB",
            currency="GBP",
            timezone="Europe/London",
            calendar=_cal("XLON", _WESTERN_WEEK),
            settlement_days=2,
            price_limit_pct=None,
            lot_size=1,
            short_selling_allowed=True,
            participant_id_scheme="lei",
        ),
        Market(
            code="XETR",
            name="Xetra",
            country="DE",
            currency="EUR",
            timezone="Europe/Berlin",
            calendar=_cal("XETR", _WESTERN_WEEK),
            settlement_days=2,
            price_limit_pct=None,
            lot_size=1,
            short_selling_allowed=True,
            participant_id_scheme="lei",
        ),
        Market(
            code="XTKS",
            name="Tokyo Stock Exchange",
            country="JP",
            currency="JPY",
            timezone="Asia/Tokyo",
            calendar=_cal("XTKS", _WESTERN_WEEK),
            settlement_days=2,
            price_limit_pct=None,
            lot_size=100,
            short_selling_allowed=True,
            participant_id_scheme="lei",
        ),
        Market(
            code="XHKG",
            name="Hong Kong Stock Exchange",
            country="HK",
            currency="HKD",
            timezone="Asia/Hong_Kong",
            calendar=_cal("XHKG", _WESTERN_WEEK),
            settlement_days=2,
            price_limit_pct=None,
            lot_size=None,   # board-lot varies by instrument
            short_selling_allowed=True,
            participant_id_scheme="lei",
        ),
        Market(
            code="DFM",
            name="Dubai Financial Market",
            country="AE",
            currency="AED",
            timezone="Asia/Dubai",
            calendar=_cal("DFM", _GULF_WEEK),
            settlement_days=2,
            price_limit_pct=Decimal("10"),
            lot_size=1,
            short_selling_allowed=False,
            participant_id_scheme="lei",
        ),
        Market(
            code="BIST",
            name="Borsa Istanbul",
            country="TR",
            currency="TRY",
            timezone="Europe/Istanbul",
            calendar=_cal("BIST", _WESTERN_WEEK),
            settlement_days=2,
            price_limit_pct=Decimal("10"),
            lot_size=1,
            short_selling_allowed=True,
            participant_id_scheme="lei",
        ),
    )
}

IRANIAN_MARKETS = ("TSETMC", "IFB")


def get(code: str) -> Market:
    try:
        return _REGISTRY[code.strip().upper()]
    except KeyError as exc:
        raise UnknownMarket(f"unknown market: {code}") from exc


def all_markets() -> tuple[Market, ...]:
    return tuple(_REGISTRY.values())


def markets_for_country(country: str) -> tuple[Market, ...]:
    wanted = country.strip().upper()
    return tuple(m for m in _REGISTRY.values() if m.country == wanted)
