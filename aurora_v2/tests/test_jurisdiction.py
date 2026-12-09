"""Tests for the dual-market foundation: Iran and the global venues, side by side.

The dates, identifiers and rates used here are real values checked against external
references, not values produced by the code under test.
"""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from aurora.jurisdiction.calendar import JalaliDate, TradingCalendar, Weekday, from_gregorian, to_gregorian
from aurora.jurisdiction.identifiers import (
    InvalidIdentifier, validate_iban, validate_isin, validate_legal_entity_id,
    validate_lei, validate_national_id,
)
from aurora.jurisdiction.money import (
    Currency, CurrencyMismatch, FxRate, Money, StaleRate, convert,
)
from aurora.jurisdiction.regime import ForeignOwnership, IdentityScheme, get as get_jurisdiction
from aurora.jurisdiction.registry import IRANIAN_MARKETS, UnknownMarket, all_markets, get, markets_for_country


class JalaliConversionTests(unittest.TestCase):
    KNOWN = [
        ((2026, 12, 9), (1405, 9, 18)),
        ((2025, 3, 21), (1404, 1, 1)),
        ((2025, 3, 20), (1403, 12, 30)),
        ((2020, 3, 20), (1399, 1, 1)),
        ((1979, 2, 11), (1357, 11, 22)),
        ((2021, 3, 21), (1400, 1, 1)),
        ((2000, 1, 1), (1378, 10, 11)),
        ((2026, 3, 21), (1405, 1, 1)),
        ((1990, 6, 15), (1369, 3, 25)),
    ]

    def test_known_date_pairs_both_directions(self):
        for gregorian, jalali in self.KNOWN:
            with self.subTest(gregorian=gregorian):
                got = from_gregorian(date(*gregorian))
                self.assertEqual((got.year, got.month, got.day), jalali)
                self.assertEqual(to_gregorian(*jalali), date(*gregorian))

    def test_round_trip_across_a_span_of_days(self):
        cursor = date(2015, 1, 1)
        while cursor < date(2035, 1, 1):
            jalali = from_gregorian(cursor)
            self.assertEqual(to_gregorian(jalali.year, jalali.month, jalali.day), cursor)
            cursor += timedelta(days=17)

    def test_leap_years(self):
        self.assertTrue(JalaliDate.is_leap(1403))
        self.assertFalse(JalaliDate.is_leap(1404))
        self.assertEqual(JalaliDate.month_length(1403, 12), 30)
        self.assertEqual(JalaliDate.month_length(1404, 12), 29)

    def test_first_six_months_have_31_days(self):
        for month in range(1, 7):
            self.assertEqual(JalaliDate.month_length(1405, month), 31)
        for month in range(7, 12):
            self.assertEqual(JalaliDate.month_length(1405, month), 30)

    def test_invalid_jalali_dates_are_refused(self):
        with self.assertRaises(ValueError):
            JalaliDate(1404, 12, 30)      # 1404 is not a leap year
        with self.assertRaises(ValueError):
            JalaliDate(1405, 13, 1)
        with self.assertRaises(ValueError):
            JalaliDate(1405, 7, 31)       # second half months have 30 days

    def test_month_names_are_persian(self):
        self.assertEqual(JalaliDate(1405, 9, 18).month_name_fa, "آذر")
        self.assertEqual(JalaliDate(1405, 1, 1).month_name_fa, "فروردین")

    def test_weekday_matches_gregorian(self):
        jalali = JalaliDate(1405, 9, 18)
        self.assertEqual(jalali.weekday(), Weekday.WEDNESDAY)
        self.assertEqual(jalali.weekday(), Weekday(jalali.to_gregorian().isoweekday()))

    def test_add_days_crosses_a_year_boundary(self):
        self.assertEqual(JalaliDate(1403, 12, 29).add_days(1), JalaliDate(1403, 12, 30))
        self.assertEqual(JalaliDate(1403, 12, 30).add_days(1), JalaliDate(1404, 1, 1))


class IranianTradingWeekTests(unittest.TestCase):
    def setUp(self):
        self.tse = get("TSETMC")

    def test_thursday_and_friday_are_closed(self):
        thursday = date(2026, 12, 10)
        friday = date(2026, 12, 11)
        self.assertFalse(self.tse.is_open(thursday))
        self.assertFalse(self.tse.is_open(friday))

    def test_saturday_is_a_trading_day(self):
        self.assertTrue(self.tse.is_open(date(2026, 12, 12)))

    def test_next_trading_day_skips_the_weekend(self):
        self.assertEqual(self.tse.calendar.next_trading_day(date(2026, 12, 9)),
                         date(2026, 12, 12))

    def test_settlement_skips_closures(self):
        # Wednesday plus two trading days lands on Sunday, not Friday.
        self.assertEqual(self.tse.settle(date(2026, 12, 9)), date(2026, 12, 13))

    def test_holiday_is_respected(self):
        calendar = TradingCalendar(
            market_code="TSETMC",
            week=frozenset({6, 7, 1, 2, 3}),
            holidays=frozenset({date(2026, 12, 12)}),
        )
        self.assertFalse(calendar.is_trading_day(date(2026, 12, 12)))
        self.assertEqual(calendar.next_trading_day(date(2026, 12, 9)), date(2026, 12, 13))

    def test_negative_settlement_days_are_refused(self):
        with self.assertRaises(ValueError):
            self.tse.calendar.settle(date(2026, 12, 9), -1)


class MoneyTests(unittest.TestCase):
    def test_floats_are_refused(self):
        with self.assertRaises(TypeError):
            Money(0.1, Currency.USD)

    def test_amounts_are_quantized_to_the_currency(self):
        self.assertEqual(Money(Decimal("1.005"), Currency.USD).amount, Decimal("1.00"))
        self.assertEqual(Money(Decimal("1000.7"), Currency.IRR).amount, Decimal("1001"))

    def test_adding_across_currencies_raises(self):
        with self.assertRaises(CurrencyMismatch):
            Money(Decimal(1), Currency.USD) + Money(Decimal(1), Currency.EUR)

    def test_toman_and_rial_are_not_interchangeable_without_conversion(self):
        with self.assertRaises(CurrencyMismatch):
            Money(Decimal(1), Currency.IRT) + Money(Decimal(10), Currency.IRR)

    def test_statutory_peg_converts_exactly(self):
        self.assertEqual(convert(Money(Decimal(1), Currency.IRT), Currency.IRR),
                         Money(Decimal(10), Currency.IRR))
        self.assertEqual(convert(Money(Decimal(10), Currency.IRR), Currency.IRT),
                         Money(Decimal(1), Currency.IRT))

    def test_a_foreign_pair_without_a_rate_raises(self):
        with self.assertRaises(CurrencyMismatch):
            convert(Money(Decimal(100), Currency.USD), Currency.IRR)

    def test_rate_direction_is_respected(self):
        now = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
        rate = FxRate(Currency.USD, Currency.IRR, Decimal("1000000"), now, "test")
        self.assertEqual(convert(Money(Decimal(2), Currency.USD), Currency.IRR, rate, now=now),
                         Money(Decimal(2000000), Currency.IRR))
        self.assertEqual(convert(Money(Decimal(2000000), Currency.IRR), Currency.USD, rate, now=now),
                         Money(Decimal(2), Currency.USD))

    def test_stale_rate_is_refused(self):
        issued = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
        rate = FxRate(Currency.USD, Currency.IRR, Decimal("1000000"), issued, "test")
        later = issued + timedelta(hours=2)
        with self.assertRaises(StaleRate):
            convert(Money(Decimal(1), Currency.USD), Currency.IRR, rate, now=later, max_age_seconds=900)

    def test_rate_for_the_wrong_pair_is_refused(self):
        now = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
        rate = FxRate(Currency.EUR, Currency.USD, Decimal("1.1"), now, "test")
        with self.assertRaises(CurrencyMismatch):
            convert(Money(Decimal(1), Currency.GBP), Currency.USD, rate, now=now)

    def test_rate_requires_provenance(self):
        with self.assertRaises(ValueError):
            FxRate(Currency.USD, Currency.IRR, Decimal("1"), datetime.now(timezone.utc), "")
        with self.assertRaises(ValueError):
            FxRate(Currency.USD, Currency.IRR, Decimal("1"), datetime(2026, 1, 1), "naive")

    def test_non_positive_rate_is_refused(self):
        with self.assertRaises(ValueError):
            FxRate(Currency.USD, Currency.IRR, Decimal(0), datetime.now(timezone.utc), "test")

    def test_scaling_and_division(self):
        m = Money(Decimal(100), Currency.USD)
        self.assertEqual(m.scaled(Decimal("0.25")), Money(Decimal(25), Currency.USD))
        self.assertEqual(m / 4, Money(Decimal(25), Currency.USD))
        with self.assertRaises(ZeroDivisionError):
            m / 0


class IdentifierTests(unittest.TestCase):
    def test_real_national_ids(self):
        self.assertTrue(validate_national_id("0499370899"))
        self.assertTrue(validate_national_id("0013542419"))

    def test_bad_national_ids(self):
        self.assertFalse(validate_national_id("1234567890"))
        self.assertFalse(validate_national_id("1111111111"))   # repeated digits

    def test_national_id_shape_errors(self):
        with self.assertRaises(InvalidIdentifier):
            validate_national_id("12345")
        with self.assertRaises(InvalidIdentifier):
            validate_national_id("123456789a")

    def test_legal_entity_id(self):
        self.assertTrue(validate_legal_entity_id("10101010109"))
        self.assertFalse(validate_legal_entity_id("10101010101"))

    def test_real_isin(self):
        self.assertTrue(validate_isin("US0378331005"))    # Apple
        self.assertFalse(validate_isin("US0378331004"))

    def test_isin_shape_errors(self):
        with self.assertRaises(InvalidIdentifier):
            validate_isin("US03783310")
        with self.assertRaises(InvalidIdentifier):
            validate_isin("1S0378331005")

    def test_real_lei(self):
        self.assertTrue(validate_lei("HWUPKR0MPOU8FGXBT394"))   # Apple Inc
        self.assertFalse(validate_lei("HWUPKR0MPOU8FGXBT395"))

    def test_real_iban(self):
        self.assertTrue(validate_iban("DE89370400440532013000"))
        self.assertTrue(validate_iban("GB82 WEST 1234 5698 7654 32"))
        self.assertFalse(validate_iban("DE89370400440532013001"))


class MarketRegistryTests(unittest.TestCase):
    def test_iran_has_a_price_band_and_no_short_selling(self):
        tse = get("TSETMC")
        self.assertEqual(tse.price_limit_pct, Decimal("5"))
        self.assertFalse(tse.short_selling_allowed)
        self.assertEqual(tse.currency, "IRR")

    def test_iranian_markets_are_both_present(self):
        self.assertEqual(set(markets_for_country("IR")), {get(c) for c in IRANIAN_MARKETS})

    def test_us_settles_next_day(self):
        self.assertEqual(get("XNYS").settlement_days, 1)
        self.assertEqual(get("XNYS").settle(date(2026, 12, 9)), date(2026, 12, 10))

    def test_japan_lot_size(self):
        self.assertEqual(get("XTKS").lot_size, 100)

    def test_hong_kong_lot_size_is_instrument_specific(self):
        self.assertIsNone(get("XHKG").lot_size)

    def test_price_band_clamps_both_sides(self):
        tse = get("TSETMC")
        self.assertEqual(tse.clamp_to_band(Decimal(1000), Decimal(1200)), Decimal(1050))
        self.assertEqual(tse.clamp_to_band(Decimal(1000), Decimal(800)), Decimal(950))
        self.assertEqual(tse.clamp_to_band(Decimal(1000), Decimal(1010)), Decimal(1010))

    def test_market_without_a_band_passes_prices_through(self):
        self.assertEqual(get("XNYS").clamp_to_band(Decimal(100), Decimal(300)), Decimal(300))

    def test_unknown_market(self):
        with self.assertRaises(UnknownMarket):
            get("NOPE")

    def test_every_market_is_usable(self):
        self.assertGreaterEqual(len(all_markets()), 8)
        for market in all_markets():
            self.assertTrue(market.timezone)
            self.assertGreaterEqual(market.settlement_days, 0)
            self.assertTrue(market.calendar.week)

    def test_local_now_converts_timezone(self):
        tse = get("TSETMC")
        utc = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
        self.assertEqual(tse.local_now(utc).utcoffset(), timedelta(hours=3, minutes=30))


class JurisdictionTests(unittest.TestCase):
    def test_iran_reports_in_rial_on_the_jalali_calendar(self):
        iran = get_jurisdiction("IR")
        self.assertEqual(iran.reporting_currency, Currency.IRR)
        self.assertEqual(iran.reporting_calendar, "jalali")
        self.assertFalse(iran.short_selling_permitted)
        self.assertEqual(iran.foreign_ownership, ForeignOwnership.RESTRICTED)

    def test_iran_validates_national_ids(self):
        self.assertTrue(get_jurisdiction("IR").validate_client_id("0499370899"))

    def test_global_jurisdictions_validate_leis(self):
        self.assertTrue(get_jurisdiction("DE").validate_client_id("HWUPKR0MPOU8FGXBT394"))

    def test_unknown_jurisdiction(self):
        with self.assertRaises(KeyError):
            get_jurisdiction("ZZ")

    def test_us_identity_scheme_has_no_validator_and_says_so(self):
        with self.assertRaises(NotImplementedError):
            get_jurisdiction("US").validate_client_id("123-45-6789")


if __name__ == "__main__":
    unittest.main()
