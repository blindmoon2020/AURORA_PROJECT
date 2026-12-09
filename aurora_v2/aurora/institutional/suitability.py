"""Investor suitability: KYC tiers and risk-capacity classification.

Absorbed from AURORA-CAPITAL- (security_system.KYCLevel / SecurityTier / RiskLevel),
which held the product idea but shipped it as in-memory dataclasses with no tests and a
default database password. Only the classification model is kept, rewritten as pure
functions so it can be audited, tested and used as a hard constraint on portfolios.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class KycLevel(IntEnum):
    UNVERIFIED = 0
    BASIC = 1        # email + phone
    STANDARD = 2     # government ID
    ENHANCED = 3     # + proof of address
    PROFESSIONAL = 4 # full KYC + background


class ClientTier(IntEnum):
    RETAIL = 1
    PREMIUM = 2
    INSTITUTIONAL = 3
    ENTERPRISE = 4


class RiskCapacity(IntEnum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    VERY_HIGH = 4


# A client may not be sold a product whose minimum KYC exceeds their verified level.
PRODUCT_KYC_FLOOR: dict[str, KycLevel] = {
    "money_market": KycLevel.BASIC,
    "diversified_fund": KycLevel.BASIC,
    "single_equity": KycLevel.STANDARD,
    "leveraged_or_margin": KycLevel.ENHANCED,
    "derivatives": KycLevel.ENHANCED,
    "private_markets": KycLevel.PROFESSIONAL,
}


@dataclass(frozen=True)
class SuitabilityVerdict:
    allowed: bool
    reasons: tuple[str, ...]


def assess_product_access(kyc: KycLevel, capacity: RiskCapacity, product: str) -> SuitabilityVerdict:
    """Decide whether a client may be shown/executed a product.

    Two independent hard constraints: verified KYC level, and risk capacity. Capacity is a
    ceiling on product risk class; KYC is a legal gate. Neither can be overridden by an
    expected return, which is the whole point of separating them from the optimiser.
    """
    reasons: list[str] = []
    floor = PRODUCT_KYC_FLOOR.get(product)
    if floor is None:
        return SuitabilityVerdict(False, (f"unknown product: {product}",))
    if kyc < floor:
        reasons.append(f"KYC {kyc.name} below required {floor.name} for {product}")
    required_capacity = {
        "money_market": RiskCapacity.LOW,
        "diversified_fund": RiskCapacity.LOW,
        "single_equity": RiskCapacity.MEDIUM,
        "leveraged_or_margin": RiskCapacity.HIGH,
        "derivatives": RiskCapacity.HIGH,
        "private_markets": RiskCapacity.VERY_HIGH,
    }[product]
    if capacity < required_capacity:
        reasons.append(f"risk capacity {capacity.name} below required {required_capacity.name} for {product}")
    return SuitabilityVerdict(not reasons, tuple(reasons))
