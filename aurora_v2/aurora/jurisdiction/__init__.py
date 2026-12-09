"""Jurisdiction layer: the dual-market foundation for Iran and global venues.

  calendar.py     Jalali and Gregorian conversion, Iranian and Western trading weeks
  money.py        Decimal money with Rial and Toman as distinct units, FX with provenance
  identifiers.py  national ID, legal entity ID, ISIN, LEI and IBAN check digits
  registry.py     venue rules: sessions, settlement, price bands, lot sizes, short selling
  regime.py       jurisdiction requirements: identity scheme, reporting currency, conduct

Standard library only, so the trunk keeps its zero-dependency core.
"""

from .calendar import JalaliDate, TradingCalendar, Weekday, from_gregorian, to_gregorian
from .identifiers import (
    InvalidIdentifier, validate_iban, validate_isin, validate_legal_entity_id,
    validate_lei, validate_national_id,
)
from .money import (
    Currency, CurrencyMismatch, FxRate, Money, StaleRate, convert, rial_toman_rate,
)
from .regime import ForeignOwnership, IdentityScheme, Jurisdiction, JURISDICTIONS
from .registry import IRANIAN_MARKETS, Market, UnknownMarket, all_markets, get, markets_for_country

__all__ = [
    "JalaliDate", "TradingCalendar", "Weekday", "from_gregorian", "to_gregorian",
    "Currency", "CurrencyMismatch", "FxRate", "Money", "StaleRate", "convert",
    "rial_toman_rate",
    "InvalidIdentifier", "validate_iban", "validate_isin", "validate_legal_entity_id",
    "validate_lei", "validate_national_id",
    "Market", "UnknownMarket", "all_markets", "get", "markets_for_country",
    "IRANIAN_MARKETS",
    "ForeignOwnership", "IdentityScheme", "Jurisdiction", "JURISDICTIONS",
]
