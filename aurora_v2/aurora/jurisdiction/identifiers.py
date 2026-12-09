"""Identifiers that a regulator will one day ask you to have validated.

Iran and the global markets do not share an identity system, and each has a check digit
that must be verified before a trade or a report, not after. Everything here is a pure
function over a string: no network, no database, no I/O.
"""

from __future__ import annotations

import re

_DIGITS = re.compile(r"^\d+$")


class InvalidIdentifier(ValueError):
    pass


def _require_digits(value: str, length: int, label: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{label} must be a string")
    cleaned = value.strip()
    if not _DIGITS.match(cleaned):
        raise InvalidIdentifier(f"{label} must contain digits only")
    if len(cleaned) != length:
        raise InvalidIdentifier(f"{label} must be {length} digits, got {len(cleaned)}")
    return cleaned


def _iranian_check_digit(digits: str, weights_from: int) -> int:
    total = sum(int(d) * (weights_from - i) for i, d in enumerate(digits))
    remainder = total % 11
    return remainder if remainder < 2 else 11 - remainder


def validate_national_id(value: str) -> bool:
    """Iranian national ID (کد ملی): ten digits with a mod-11 check digit.

    Codes made of a single repeated digit pass the arithmetic but are never issued, so
    they are rejected explicitly.
    """
    digits = _require_digits(value, 10, "national ID")
    if len(set(digits)) == 1:
        return False
    return _iranian_check_digit(digits[:9], 10) == int(digits[9])


def validate_legal_entity_id(value: str) -> bool:
    """Iranian company registration ID (شناسهٔ ملی حقوقی): eleven digits, mod-11 check."""
    digits = _require_digits(value, 11, "legal entity ID")
    if len(set(digits)) == 1:
        return False
    return _iranian_check_digit(digits[:10], 11) == int(digits[10])


def _luhn_is_valid(number: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(number)):
        digit = int(char)
        if index % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def _expand_letters(value: str) -> str:
    out = []
    for char in value.upper():
        if char.isdigit():
            out.append(char)
        elif "A" <= char <= "Z":
            out.append(str(ord(char) - 55))
        else:
            raise InvalidIdentifier(f"unexpected character in identifier: {char!r}")
    return "".join(out)


def validate_isin(value: str) -> bool:
    """ISO 6166 ISIN: two-letter country, nine alphanumeric, one Luhn check digit."""
    if not isinstance(value, str):
        raise TypeError("ISIN must be a string")
    isin = value.strip().upper()
    if len(isin) != 12:
        raise InvalidIdentifier(f"ISIN must be 12 characters, got {len(isin)}")
    if not isin[:2].isalpha():
        raise InvalidIdentifier("ISIN must start with a two-letter country code")
    if not isin[:11].isalnum() or not isin[11].isdigit():
        raise InvalidIdentifier("ISIN has invalid characters")
    return _luhn_is_valid(_expand_letters(isin[:11]) + isin[11])


def validate_lei(value: str) -> bool:
    """ISO 17442 LEI: eighteen alphanumeric plus two mod-97 check digits."""
    if not isinstance(value, str):
        raise TypeError("LEI must be a string")
    lei = value.strip().upper()
    if len(lei) != 20:
        raise InvalidIdentifier(f"LEI must be 20 characters, got {len(lei)}")
    if not lei[:18].isalnum() or not lei[18:].isdigit():
        raise InvalidIdentifier("LEI has invalid characters")
    remainder = int(_expand_letters(lei[:18]) + "00") % 97
    return 98 - remainder == int(lei[18:])


def validate_iban(value: str) -> bool:
    """IBAN: country, two check digits, then the rearranged mod-97 test."""
    if not isinstance(value, str):
        raise TypeError("IBAN must be a string")
    iban = re.sub(r"\s+", "", value).upper()
    if not 15 <= len(iban) <= 34:
        raise InvalidIdentifier("IBAN length must be between 15 and 34 characters")
    if not iban[:2].isalpha() or not iban[2:4].isdigit():
        raise InvalidIdentifier("IBAN must start with a country code and two digits")
    rearranged = iban[4:] + iban[:4]
    return int(_expand_letters(rearranged)) % 97 == 1


def normalise_isin(value: str) -> str:
    return value.strip().upper()
