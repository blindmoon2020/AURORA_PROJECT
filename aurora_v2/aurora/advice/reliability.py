"""Reliability of the questionnaire: Cronbach's alpha, computed from responses and not claimed.

Why this module exists
----------------------
The panel review of the instrument (docs/PANEL_REVIEW_v1.md, weakness W09) recorded that the
internal consistency of the questionnaire had never been computed. An instrument of unknown
reliability is a set of opinions with numbers attached: a dimension score may be the average of
items that do not measure the same thing, and every portfolio rule derived from that score
inherits the noise. Alpha answers one narrow question honestly - do the items that are
*supposed* to measure the same dimension move together across respondents?

The coefficient is the standard one (Cronbach, 1951):

    alpha = k / (k - 1) * (1 - sum(item_variance) / total_variance)

with sample variances (n - 1), k items, and "total" meaning each respondent's sum over those
items. The same formula is used for the whole instrument and for a single dimension; nothing is
approximated, smoothed or rounded inside this module.

What this module refuses to do
------------------------------
* It never invents a number. Fewer than two items, fewer than two respondents, or a total
  variance of zero raise ValueError with the reason. An alpha that cannot be computed is a
  finding; a returned 1.0 would be a fabricated result that survives code review.
* It does not clamp the coefficient into [0, 1]. Alpha goes negative when items disagree more
  than chance allows, and that is the most informative cell in the table.
* It does not restate the item-to-dimension mapping. The mapping is read from the questionnaire
  modules themselves, so an item cannot be counted in one dimension here and a different one in
  the scorer.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Dict, List, Optional, Tuple

from aurora.advice import psy_life_items as life
from aurora.advice import psychometrics as psy

# A coefficient quoted on fewer respondents than this is unstable enough to be misleading, so
# the reporting layer refuses to publish one. It is a reporting floor, not a mathematical limit:
# cronbach_alpha() itself only needs two respondents.
MIN_RESPONDENTS = 30

# alpha divides by (k - 1) and needs at least one pair of items to compare.
MIN_ITEMS = 2

# The instrument the panel review counts (36 items / 10 dimensions): the 24 psychometric items
# and the 12 life/capacity items. Order is the questionnaire's own order.
ALL_DIMENSIONS: Tuple[str, ...] = tuple(psy.DIMENSIONS) + tuple(life.LIFE_DIMENSIONS)

# Standard qualitative bands, highest first, lower bound inclusive.
BANDS: Tuple[Tuple[float, str], ...] = (
    (0.9, "excellent"),
    (0.8, "good"),
    (0.7, "acceptable"),
    (0.6, "questionable"),
)


# ------------------------------------------------------------------------ mapping
def item_dimension_map() -> Dict[str, str]:
    """Item id -> dimension, read from the questionnaires instead of restated here.

    psychometrics.ITEMS is the primary instrument (24 items, 6 dimensions) and
    psy_life_items.LIFE_ITEMS is the life/capacity half (12 items, 4 dimensions); together they
    are the 36 items and 10 dimensions the panel review counts. The older 12-item
    aurora.advice.psychology questionnaire is deliberately left out: it measures four of the same
    constructs with different wording, and mixing both would double-count those items.
    """
    mapping: Dict[str, str] = {item.id: item.dimension for item in psy.ITEMS}
    for item in life.LIFE_ITEMS:
        mapping.setdefault(item.id, item.dimension)
    return mapping


def items_by_dimension(item_keys: Sequence[str]) -> Dict[str, List[str]]:
    """Group the given item keys by their declared dimension, keeping the caller's order.

    Keys the questionnaire does not know are omitted: they are not part of a dimension, so they
    cannot contribute to a dimension's alpha (they still count in the overall coefficient).
    """
    mapping = item_dimension_map()
    grouped: Dict[str, List[str]] = {}
    for key in item_keys:
        dimension = mapping.get(key)
        if dimension is None:
            continue
        grouped.setdefault(dimension, []).append(key)
    return grouped


# -------------------------------------------------------------------------- maths
def _finite_number(value: object, where: str) -> float:
    """A single numeric response, or a ValueError naming the exact cell that is wrong."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where}: expected a number, got {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{where}: expected a finite number, got {value!r}")
    return number


def _as_matrix(rows: Sequence[Sequence[float]]) -> List[List[float]]:
    """Validate and normalise a respondents x items matrix.

    Every defect raises: a ragged or non-numeric matrix would otherwise be silently truncated or
    coerced, and the resulting coefficient would describe data nobody actually collected.
    """
    matrix: List[List[float]] = []
    for row_index, row in enumerate(rows):
        values = [_finite_number(value, f"respondent {row_index + 1}, item {column + 1}")
                  for column, value in enumerate(row)]
        matrix.append(values)
    if not matrix:
        raise ValueError("no respondents: an empty response set has no reliability")
    width = len(matrix[0])
    for row_index, row in enumerate(matrix):
        if len(row) != width:
            raise ValueError(
                f"ragged responses: respondent {row_index + 1} answered {len(row)} items "
                f"but respondent 1 answered {width}")
    return matrix


def _sample_variance(values: Sequence[float]) -> float:
    """Sample variance with the n - 1 denominator, as alpha requires."""
    n = len(values)
    if n < 2:
        raise ValueError(f"sample variance needs at least 2 observations, got {n}")
    mean = sum(values) / n
    return sum((value - mean) ** 2 for value in values) / (n - 1)


def cronbach_alpha(rows: Sequence[Sequence[float]]) -> float:
    """Cronbach's alpha for a respondents x items matrix of raw item scores.

    Why the guards exist: alpha is a ratio whose denominator is the variance of the total score.
    With one item the factor k/(k - 1) is undefined; with one respondent every variance is
    undefined; with zero total variance the ratio is 0/0. Each case raises ValueError with its
    reason, so a caller can never mistake "not measurable" for "perfectly reliable".
    """
    matrix = _as_matrix(rows)
    n = len(matrix)
    k = len(matrix[0])
    if k < MIN_ITEMS:
        raise ValueError(
            f"alpha needs at least {MIN_ITEMS} items, got {k}: a single item has no internal "
            "consistency to measure")
    if n < 2:
        raise ValueError(
            f"alpha needs at least 2 respondents, got {n}: sample variances are undefined for a "
            "single respondent")
    item_variances = [_sample_variance([row[column] for row in matrix]) for column in range(k)]
    total_variance = _sample_variance([sum(row) for row in matrix])
    if total_variance <= 0.0:
        raise ValueError(
            "total variance is zero: every respondent produced the same total score, so the "
            "ratio inside alpha is 0/0 and alpha is undefined")
    return (k / (k - 1.0)) * (1.0 - sum(item_variances) / total_variance)


def alpha_by_dimension(rows: Sequence[Sequence[float]],
                       item_keys: Sequence[str],
                       dimensions: Sequence[str] = ALL_DIMENSIONS) -> Dict[str, Optional[float]]:
    """Alpha per dimension, grouping the columns with the questionnaire's own item mapping.

    rows must be a respondents x len(item_keys) matrix whose columns are in item_keys order. A
    dimension with fewer than two of its items present gets None: it is not measurable from this
    response set, and a one-item "reliability" would be a meaningless number dressed as evidence.
    A dimension that does have its items inherits cronbach_alpha's guards, so an unmeasurable
    response set raises instead of quietly returning None.
    """
    keys = list(item_keys)
    matrix = _as_matrix(rows)
    if len(matrix[0]) != len(keys):
        raise ValueError(
            f"item_keys lists {len(keys)} items but each response has {len(matrix[0])} values")
    mapping = item_dimension_map()
    result: Dict[str, Optional[float]] = {}
    for dimension in dimensions:
        columns = [index for index, key in enumerate(keys) if mapping.get(key) == dimension]
        if len(columns) < MIN_ITEMS:
            result[dimension] = None
            continue
        result[dimension] = cronbach_alpha([[row[index] for index in columns] for row in matrix])
    return result


def interpret(alpha: float) -> str:
    """The standard qualitative bands, with the boundary values included in the better band.

    0.9 and above excellent, 0.8 and above good, 0.7 and above acceptable, 0.6 and above
    questionable, anything lower poor. For a client-facing instrument, anything under 0.7 should
    be reported as a defect of the instrument rather than rounded up to "almost acceptable".
    """
    value = _finite_number(alpha, "alpha")
    for threshold, label in BANDS:
        if value >= threshold:
            return label
    return "poor"


# ------------------------------------------------------------------------- inputs
def complete_rows(records: Sequence[Mapping[str, float]],
                  item_keys: Sequence[str]) -> List[List[float]]:
    """The respondents who answered every listed item, as vectors in item_keys order.

    Complete-case analysis is deliberate: alpha compares item variances *within the same
    respondents*, so imputing a missing answer would manufacture the consistency being measured.
    Respondents with a gap are dropped and counted by the caller, never filled in.
    """
    keys = list(item_keys)
    rows: List[List[float]] = []
    for index, record in enumerate(records):
        if not isinstance(record, Mapping):
            raise ValueError(
                f"respondent {index + 1}: expected a mapping of item id -> score, got "
                f"{type(record).__name__}")
        if any(key not in record for key in keys):
            continue
        rows.append([_finite_number(record[key], f"respondent {index + 1}, item {key}")
                     for key in keys])
    return rows


def coverage(rows: Sequence[Mapping[str, float]]) -> Dict[str, object]:
    """How much of the instrument the collected responses actually cover.

    Reported instead of assumed: the number of respondents, and for each of the ten dimensions
    whether there are enough respondents (MIN_RESPONDENTS) and enough of its own items
    (MIN_ITEMS) for an alpha that means anything. The dimensions that are not yet sufficient are
    named, so a report can say which part of the questionnaire is still unvalidated instead of
    presenting the whole instrument as validated.
    """
    seen: List[str] = []
    for index, record in enumerate(rows):
        if not isinstance(record, Mapping):
            raise ValueError(
                f"respondent {index + 1}: coverage needs responses keyed by item id, got "
                f"{type(record).__name__}")
        for key in record:
            if key not in seen:
                seen.append(key)

    n = len(rows)
    mapping = item_dimension_map()
    known = [key for key in mapping if key in seen]
    unmapped = sorted(key for key in seen if key not in mapping)
    grouped = items_by_dimension(known)

    dimensions: Dict[str, Dict[str, object]] = {}
    for dimension in ALL_DIMENSIONS:
        items = tuple(grouped.get(dimension, ()))
        dimensions[dimension] = {
            "items": items,
            "n_items": len(items),
            "enough": n >= MIN_RESPONDENTS and len(items) >= MIN_ITEMS,
        }

    usable = tuple(dimension for dimension in ALL_DIMENSIONS if dimensions[dimension]["enough"])
    return {
        "n_respondents": n,
        "minimum_respondents": MIN_RESPONDENTS,
        "sufficient": n >= MIN_RESPONDENTS,
        "dimensions": dimensions,
        "usable_dimensions": usable,
        "missing_dimensions": tuple(d for d in ALL_DIMENSIONS if d not in usable),
        "unmapped_items": tuple(unmapped),
    }
