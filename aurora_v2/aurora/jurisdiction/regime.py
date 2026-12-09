"""What a jurisdiction demands of a wealth manager, kept as data.

Only the structural facts live here: which identity scheme applies, what the reporting
currency is, whether the venue permits short selling at all, and which identity validator
to run. The policy strings are placeholders to be confirmed by counsel before launch;
they exist so the code has one place to change when that happens, instead of a rewrite.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from . import identifiers
from .money import Currency


class ForeignOwnership(str, Enum):
    OPEN = "open"
    RESTRICTED = "restricted"   # permitted within quotas or with approval
    LICENSED = "licensed"       # requires a local licence or a licensed intermediary


class IdentityScheme(str, Enum):
    IRAN_NATIONAL_ID = "iran_national_id"
    IRAN_LEGAL_ENTITY_ID = "iran_legal_entity_id"
    US_TAX_ID = "us_tax_id"
    LEI = "lei"


_VALIDATORS = {
    IdentityScheme.IRAN_NATIONAL_ID: identifiers.validate_national_id,
    IdentityScheme.IRAN_LEGAL_ENTITY_ID: identifiers.validate_legal_entity_id,
    IdentityScheme.LEI: identifiers.validate_lei,
}


@dataclass(frozen=True)
class Jurisdiction:
    code: str
    name: str
    reporting_currency: Currency
    identity_scheme: IdentityScheme
    foreign_ownership: ForeignOwnership
    short_selling_permitted: bool
    #: Name of the suitability or conduct regime that applies. Reviewed by counsel.
    suitability_regime: str
    #: Whether a retail client must be assessed before a product is shown.
    suitability_assessment_required: bool
    #: Calendar system used for regulatory and client reporting.
    reporting_calendar: str

    def validate_client_id(self, value: str) -> bool:
        validator = _VALIDATORS.get(self.identity_scheme)
        if validator is None:
            raise NotImplementedError(
                f"no validator registered for {self.identity_scheme.value}"
            )
        return validator(value)


JURISDICTIONS: dict[str, Jurisdiction] = {
    "IR": Jurisdiction(
        code="IR",
        name="Iran",
        reporting_currency=Currency.IRR,
        identity_scheme=IdentityScheme.IRAN_NATIONAL_ID,
        foreign_ownership=ForeignOwnership.RESTRICTED,
        short_selling_permitted=False,
        suitability_regime="SEBA investor suitability",
        suitability_assessment_required=True,
        reporting_calendar="jalali",
    ),
    "US": Jurisdiction(
        code="US",
        name="United States",
        reporting_currency=Currency.USD,
        identity_scheme=IdentityScheme.US_TAX_ID,
        foreign_ownership=ForeignOwnership.OPEN,
        short_selling_permitted=True,
        suitability_regime="SEC Reg BI",
        suitability_assessment_required=True,
        reporting_calendar="gregorian",
    ),
    "GB": Jurisdiction(
        code="GB",
        name="United Kingdom",
        reporting_currency=Currency.GBP,
        identity_scheme=IdentityScheme.LEI,
        foreign_ownership=ForeignOwnership.OPEN,
        short_selling_permitted=True,
        suitability_regime="FCA COBS suitability",
        suitability_assessment_required=True,
        reporting_calendar="gregorian",
    ),
    "DE": Jurisdiction(
        code="DE",
        name="Germany",
        reporting_currency=Currency.EUR,
        identity_scheme=IdentityScheme.LEI,
        foreign_ownership=ForeignOwnership.OPEN,
        short_selling_permitted=True,
        suitability_regime="MiFID II suitability",
        suitability_assessment_required=True,
        reporting_calendar="gregorian",
    ),
    "AE": Jurisdiction(
        code="AE",
        name="United Arab Emirates",
        reporting_currency=Currency.AED,
        identity_scheme=IdentityScheme.LEI,
        foreign_ownership=ForeignOwnership.RESTRICTED,
        short_selling_permitted=False,
        suitability_regime="SCA conduct rules",
        suitability_assessment_required=True,
        reporting_calendar="gregorian",
    ),
}


def get(code: str) -> Jurisdiction:
    try:
        return JURISDICTIONS[code.strip().upper()]
    except KeyError as exc:
        raise KeyError(f"unknown jurisdiction: {code}") from exc


def reporting_currency_for(country: str) -> Currency:
    return get(country).reporting_currency
