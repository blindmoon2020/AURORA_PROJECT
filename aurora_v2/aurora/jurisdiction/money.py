"""Money that cannot silently lose a factor of ten.

Iran quotes prices in Toman and settles in Rial. One Toman is ten Rial, and a platform
that stores both in the same float will one day book a portfolio at a tenth of its value.
Here the unit is part of the type, amounts are Decimal rather than binary floats, and any
operation that would mix currencies or units without an explicit rate raises.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from enum import Enum


class Currency(str, Enum):
    IRR = "IRR"   # Iranian Rial, the settlement unit
    IRT = "IRT"   # Iranian Toman, the quoting unit: 1 IRT = 10 IRR
    USD = "USD"
    EUR = "EUR"
    GBP = "GBP"
    CHF = "CHF"
    AED = "AED"
    JPY = "JPY"
    TRY = "TRY"
    HKD = "HKD"


#: Decimal places each currency is stored with.
MINOR_UNITS: dict[Currency, int] = {
    Currency.IRR: 0, Currency.IRT: 0, Currency.USD: 2, Currency.EUR: 2,
    Currency.GBP: 2, Currency.CHF: 2, Currency.AED: 2, Currency.JPY: 0,
    Currency.TRY: 2, Currency.HKD: 2,
}

#: Units per one Rial, for the currencies that share the Iranian monetary system.
RIAL_PER_UNIT: dict[Currency, Decimal] = {
    Currency.IRR: Decimal(1),
    Currency.IRT: Decimal(10),
}


class CurrencyMismatch(ValueError):
    """Raised when two different currencies meet without an explicit conversion."""


class StaleRate(ValueError):
    """Raised when an FX rate is older than the caller is willing to accept."""


def _to_decimal(value: object) -> Decimal:
    if isinstance(value, bool):
        raise TypeError("money amounts must not be booleans")
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, str):
        try:
            return Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(f"not a decimal amount: {value!r}") from exc
    if isinstance(value, float):
        raise TypeError(
            "floats are not accepted for money; pass Decimal, int or a decimal string "
            "so the amount is exact"
        )
    raise TypeError(f"unsupported money amount type: {type(value).__name__}")


@dataclass(frozen=True)
class Money:
    amount: Decimal
    currency: Currency

    def __post_init__(self) -> None:
        amount = _to_decimal(self.amount)
        if not amount.is_finite():
            raise ValueError("money amount must be finite")
        currency = Currency(self.currency)
        quantized = amount.quantize(Decimal(1).scaleb(-MINOR_UNITS[currency]))
        object.__setattr__(self, "amount", quantized)
        object.__setattr__(self, "currency", currency)

    @classmethod
    def zero(cls, currency: Currency) -> "Money":
        return cls(Decimal(0), currency)

    def _require(self, other: "Money") -> None:
        if not isinstance(other, Money):
            raise TypeError(f"expected Money, got {type(other).__name__}")
        if other.currency is not self.currency:
            raise CurrencyMismatch(
                f"cannot combine {self.currency.value} with {other.currency.value} "
                "without an explicit FX conversion"
            )

    def __add__(self, other: "Money") -> "Money":
        self._require(other)
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: "Money") -> "Money":
        self._require(other)
        return Money(self.amount - other.amount, self.currency)

    def __neg__(self) -> "Money":
        return Money(-self.amount, self.currency)

    def __abs__(self) -> "Money":
        return Money(abs(self.amount), self.currency)

    def scaled(self, factor: object) -> "Money":
        """Multiply by a dimensionless quantity such as a weight or a return."""
        f = _to_decimal(factor)
        if not f.is_finite():
            raise ValueError("factor must be finite")
        return Money(self.amount * f, self.currency)

    def __mul__(self, factor: object) -> "Money":
        return self.scaled(factor)

    def __truediv__(self, factor: object) -> "Money":
        f = _to_decimal(factor)
        if f == 0:
            raise ZeroDivisionError("cannot divide money by zero")
        return Money(self.amount / f, self.currency)

    def is_positive(self) -> bool:
        return self.amount > 0

    def is_zero(self) -> bool:
        return self.amount == 0

    def __str__(self) -> str:
        return f"{self.amount} {self.currency.value}"


@dataclass(frozen=True)
class FxRate:
    """A rate with provenance. A number without a timestamp is not a rate, it is a guess."""

    base: Currency
    quote: Currency
    rate: Decimal
    as_of: datetime
    source: str

    def __post_init__(self) -> None:
        rate = _to_decimal(self.rate)
        if not rate.is_finite() or rate <= 0:
            raise ValueError("an FX rate must be finite and strictly positive")
        object.__setattr__(self, "rate", rate)
        object.__setattr__(self, "base", Currency(self.base))
        object.__setattr__(self, "quote", Currency(self.quote))
        if self.base is self.quote:
            raise ValueError("an FX rate needs two different currencies")
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValueError("an FX rate must name its source")
        if not isinstance(self.as_of, datetime):
            raise TypeError("as_of must be a datetime")
        if self.as_of.tzinfo is None:
            raise ValueError("as_of must be timezone aware")

    def is_fresh(self, now: datetime, max_age_seconds: int) -> bool:
        if now.tzinfo is None:
            raise ValueError("now must be timezone aware")
        age = (now - self.as_of).total_seconds()
        return 0 <= age <= max_age_seconds


#: The Rial/Toman peg is fixed by law, so it needs no rate provider and cannot go stale.
def rial_toman_rate(as_of: datetime | None = None) -> FxRate:
    return FxRate(
        base=Currency.IRT,
        quote=Currency.IRR,
        rate=RIAL_PER_UNIT[Currency.IRT],
        as_of=as_of or datetime(1979, 2, 11, tzinfo=timezone.utc),
        source="statutory peg",
    )


def convert(amount: Money, target: Currency, rate: FxRate | None = None,
            *, now: datetime | None = None, max_age_seconds: int = 900) -> Money:
    """Convert between currencies, refusing to use an unknown or stale rate.

    The Rial/Toman peg is handled without a supplied rate because it is statutory.
    Every other pair must be given an explicit, fresh rate.
    """
    target = Currency(target)
    if amount.currency is target:
        return amount
    pair = {amount.currency, target}
    if pair == {Currency.IRR, Currency.IRT}:
        factor = RIAL_PER_UNIT[Currency.IRT]
        if amount.currency is Currency.IRT and target is Currency.IRR:
            return Money(amount.amount * factor, target)
        return Money(amount.amount / factor, target)
    if rate is None:
        raise CurrencyMismatch(
            f"no FX rate supplied for {amount.currency.value}/{target.value}"
        )
    if {rate.base, rate.quote} != pair:
        raise CurrencyMismatch(
            f"rate {rate.base.value}/{rate.quote.value} does not cover "
            f"{amount.currency.value}/{target.value}"
        )
    if now is not None and not rate.is_fresh(now, max_age_seconds):
        raise StaleRate(
            f"rate {rate.base.value}/{rate.quote.value} from {rate.as_of.isoformat()} "
            f"is older than {max_age_seconds}s"
        )
    if amount.currency is rate.base:
        return Money(amount.amount * rate.rate, target)
    return Money(amount.amount / rate.rate, target)
