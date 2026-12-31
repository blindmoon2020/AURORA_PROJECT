"""Suitability assessment v2: the questionnaire, the segments, and the model each segment gets.

Why this replaces the 12-item version:

* six dimensions instead of four, because "risk tolerance" alone cannot separate a client who
  panics at a 10% drawdown from one who panics at 30%;
* reverse-scored items and both polarities, so answering everything at one end of the scale does
  not produce a clean score. A uniform response pattern is flagged for human review and no
  portfolio model is released from it (P0-09);
* all 24 items, an explicit consent flag and strict integer validation are required; a partial,
  coerced or unconsented response sheet is refused with a stable machine-readable error code;
* the segments are declared *in advance* (SEGMENTS below). The client is placed into a
  pre-existing bucket; the bucket is never invented after seeing the answers, which is how
  suitability questionnaires quietly become sales tools;
* the instrument self-reports ``validated=False`` until a validation study is published.

Scores are 0-100 per dimension. Nothing here predicts returns: this measures the client, not
the market, and the output is a constraint set plus a named model, never a promise.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------- contract
# Bump these when the wording of items or the consent text changes. They travel with every
# scored response so a stored result always says which instrument produced it.
INSTRUMENT_VERSION = "2.1"
CONSENT_VERSION = "1.0"

# Stable, machine-readable reason codes. The HTTP layer returns them alongside the message.
INCOMPLETE_ASSESSMENT = "INCOMPLETE_ASSESSMENT"
INVALID_ANSWER = "INVALID_ANSWER"
UNKNOWN_ITEM = "UNKNOWN_ITEM"
CONSENT_REQUIRED = "CONSENT_REQUIRED"
REVIEW_REQUIRED = "REVIEW_REQUIRED"

# A response pattern that gives the same option to every item is treated as a uniform response.
# It is NOT labelled careless or invalid: the result is simply not released until a human
# reviews it (P0-09, AURORA_PROJECT execution plan v2).
UNIFORM_RESPONSE = "UNIFORM_RESPONSE"


class AssessmentError(ValueError):
    """A refused assessment input. ``code`` is stable; ``str(exc)`` is the Persian message."""

    def __init__(self, message: str, code: str = INVALID_ANSWER,
                 details: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"error": self.message, "code": self.code}
        if self.details:
            out["details"] = self.details
        return out


# ---------------------------------------------------------------- dimensions
RISK = "risk_tolerance"
LOSS = "loss_aversion"
DISCIPLINE = "discipline"
KNOWLEDGE = "knowledge"
HORIZON = "horizon"
SOCIAL = "social_influence"          # herding / following the crowd

DIMENSIONS: Tuple[str, ...] = (RISK, LOSS, DISCIPLINE, KNOWLEDGE, HORIZON, SOCIAL)

DIMENSION_LABELS: Dict[str, str] = {
    RISK: "تحمل ریسک",
    LOSS: "زیان‌گریزی",
    DISCIPLINE: "نظم اجرایی",
    KNOWLEDGE: "دانش بازار",
    HORIZON: "افق زمانی",
    SOCIAL: "تأثیرپذیری از جمع",
}


@dataclass(frozen=True)
class Item:
    id: str
    text: str
    dimension: str
    options: Tuple[str, ...]
    reverse: bool = False           # high answer index = LOW dimension score


ITEMS: Tuple[Item, ...] = (
    Item("q1", "اگر سبد شما در یک ماه ۱۰٪ افت کند، چه می‌کنید؟", RISK,
         ("همه را می‌فروشم", "بخشی را می‌فروشم", "صبر می‌کنم", "اضافه می‌کنم")),
    Item("q2", "بزرگ‌ترین افت سرمایه‌ای که شب راحت می‌خوابید با آن چیست؟", RISK,
         ("۵٪", "۱۰٪", "۲۰٪", "بیش از ۳۰٪")),
    Item("q3", "اگر سرمایه اصلی شما فردا لازم شود، چه می‌کنید؟", RISK,
         ("بخشی از سبد را می‌فروشم", "از جای دیگر قرض می‌گیرم", "نقد دارم", "برنامه‌ام اینطور نیست")),
    Item("q4", "پس از سه معامله زیان‌ده پشت‌سرهم، معمولاً چه می‌کنید؟", DISCIPLINE,
         ("ریسک را چند برابر می‌کنم", "قواعد را کنار می‌گذارم", "با همان قاعده ادامه می‌دهم", "توقف می‌کنم و بازبینی می‌کنم")),
    Item("q5", "قبل از ورود به معامله، حد ضرر خود را از قبل می‌نویسید؟", DISCIPLINE,
         ("هرگز", "گاهی", "اغلب", "همیشه")),
    Item("q6", "ژورنال معاملات خود را چند وقت یک‌بار مرور می‌کنید؟", DISCIPLINE,
         ("هیچ‌وقت", "وقتی ضرر کنم", "ماهانه", "هفتگی")),
    Item("q7", "چند سال است در بازارهای مالی فعال هستید؟", KNOWLEDGE,
         ("کمتر از یک سال", "یک تا سه سال", "سه تا هفت سال", "بیش از هفت سال")),
    Item("q8", "معنی «کشش بازدهی» یا «افت حداکثری» را می‌دانید؟", KNOWLEDGE,
         ("نه", "نامش را شنیده‌ام", "تقریباً", "بله و خودم حساب می‌کنم")),
    Item("q9", "با ابزارهای این پلتفرم چقدر آشنا هستید؟", KNOWLEDGE,
         ("اولین تجربه‌ام است", "کمی", "متوسط", "زیاد")),
    Item("q10", "افق سرمایه‌گذاری شما چند سال است؟", HORIZON,
         ("کمتر از ۶ ماه", "۶ تا ۱۸ ماه", "۱ تا ۳ سال", "بیش از ۳ سال")),
    Item("q11", "پول این حساب تا چه زمانی به آن نیازی ندارید؟", HORIZON,
         ("همین ماه ممکن است لازم شود", "تا شش ماه", "تا دو سال", "بیش از سه سال")),
    Item("q12", "برای رسیدن به هدف، چقدر حاضرید صبر کنید؟", HORIZON,
         ("فوری", "چند ماه", "چند سال", "یک دهه")),
    Item("q13", "وقتی همه می‌گویند بازاری ترکیده، شما چه می‌کنید؟", SOCIAL,
         ("با جمع خارج می‌شوم", "کمی می‌فروشم", "منتظر می‌مانم", "فرصت خرید می‌بینم"), reverse=True),
    Item("q14", "تصمیم‌هایتان بیشتر از کجا می‌آید؟", SOCIAL,
         ("کانال‌های تلگرام", "دوستان و آشنایان", "تحلیل خودم", "ترکیب تحلیل و داده"), reverse=True),
    Item("q15", "اگر گروهی که دنبال می‌کنید سیگنال مخالف شما بدهد؟", SOCIAL,
         ("فوراً عوض می‌کنم", "تردید می‌کنم", "بررسی می‌کنم", "به قاعده خودم می‌مانم"), reverse=True),
    Item("q16", "در برابر وسوسه معامله بیش از حد چقدر مقاوم‌اید؟", DISCIPLINE,
         ("خیلی کم", "کم", "زیاد", "خیلی زیاد")),
    Item("q17", "احساس شما درباره از دست دادن ۱ میلیون تومان چیست؟", LOSS,
         ("تا هفته‌ها اذیت می‌شوم", "چند روز", "کمی", "طبیعی است"), reverse=True),
    Item("q18", "زیان را بیشتر از سود همان اندازه حس می‌کنید؟", LOSS,
         ("بسیار بیشتر", "بیشتر", "تاحدودی", "تقریباً برابر"), reverse=True),
    Item("q19", "اگر معامله‌ای کوچک ضرر داد، چقدر تمایل دارید فوراً جبران کنید؟", LOSS,
         ("خیلی زیاد", "زیاد", "کم", "هیچ"), reverse=True),
    Item("q20", "وقتی بازار بی‌جهت بالا می‌رود، چه می‌کنید؟", RISK,
         ("می‌ترسم و وارد نمی‌شوم", "کمی وارد می‌شوم", "طبق برنامه وارد می‌شوم", "طبق برنامه، بدون تغییر")),
    Item("q21", "کدام جمله به شما نزدیک‌تر است؟", KNOWLEDGE,
         ("سود تضمینی می‌خواهم", "سود ثابت و کم", "رشد بلندمدت", "رشد بالا و پذیرش نوسان")),
    Item("q22", "برنامه‌نویسی یا کار با اکسل را چقدر می‌دانید؟", KNOWLEDGE,
         ("هیچ", "کمی", "متوسط", "خوب")),
    Item("q23", "وقتی سبد ۳۰٪ افت کند چه حسی دارید؟", LOSS,
         ("شب خوابم نمی‌برد", "نگران می‌شوم", "طبیعی می‌دانم", "فرصت می‌بینم"), reverse=True),
    Item("q24", "چقدر به توصیه اینفلوئنسرها اعتماد دارید؟", SOCIAL,
         ("زیاد", "تاحدی", "کم", "اصلاً"), reverse=True),
)

# ------------------------------------------------------------------ segments
@dataclass(frozen=True)
class Segment:
    key: str
    label: str
    min_score: float
    max_score: float
    risk_asset_cap: float
    max_drawdown_pct: float
    models: Tuple[str, ...]          # ordered: first is the default recommendation


SEGMENTS: Tuple[Segment, ...] = (
    Segment("preservation", "حفظ سرمایه", 0, 25, 0.15, 6, ("capital_guard", "income_core")),
    Segment("cautious", "محتاط", 25, 40, 0.30, 10, ("income_core", "balanced_lite")),
    Segment("balanced", "متعادل", 40, 55, 0.55, 15, ("balanced", "balanced_lite", "growth")),
    Segment("growth", "رشدگرا", 55, 70, 0.75, 25, ("growth", "balanced", "global_equity")),
    Segment("aggressive", "تهاجمی", 70, 101, 0.90, 40, ("global_equity", "growth", "satellite")),
)


def segment_for(score: float) -> Segment:
    for seg in SEGMENTS:
        if seg.min_score <= score < seg.max_score:
            return seg
    return SEGMENTS[-1]


CONSENT_TEXT = (
    "با آگاهی از اینکه این پرسشنامه یک ابزار خودگزارشی برای تناسب‌سنجی است و "
    "توصیه سرمایه‌گذاری یا تشخیص بالینی نیست، و با پذیرش اینکه نتیجه فقط پس از "
    "بازبینی انسانی مبنای پیشنهاد سبد قرار می‌گیرد، پاسخ‌هایم را ثبت می‌کنم."
)
UNIFORM_RESPONSE_FLAG = (
    "الگوی پاسخ‌ها یکنواخت است؛ نتیجه برای بازبینی انسانی نگه داشته شد و مدلی منتشر نشد"
)


@dataclass(frozen=True)
class PsychProfile:
    scores: Dict[str, float]
    overall: float
    segment: str
    segment_label: str
    flags: Tuple[str, ...]
    response_spread: float             # 0..1, normalised dispersion of the raw option indices
    uniform_response: bool             # every item received the same raw option index
    review_required: bool              # no model may be issued until a human reviews the result
    models: Tuple[str, ...] = field(default_factory=tuple)
    item_count: int = 0
    instrument_version: str = INSTRUMENT_VERSION
    consent_version: str = CONSENT_VERSION
    validated: bool = False            # the instrument has not been psychometrically validated yet


def validate_answers(answers: Any, items: Sequence[Item] = ITEMS) -> Dict[str, int]:
    """Return a clean ``item id -> option index`` map or raise a coded ``AssessmentError``.

    The check is deliberately strict: every item is required, extra keys are refused, and
    only real integers inside the option range are accepted. ``True`` is an ``int`` in Python,
    so a bool is rejected explicitly; strings and floats are never coerced.
    """
    if not isinstance(answers, dict):
        raise AssessmentError("پاسخ‌ها باید به شکل شیء «شناسه‌پرسش → شماره گزینه» باشند",
                              INVALID_ANSWER)
    expected = [it.id for it in items]
    expected_set = set(expected)
    unknown = [k for k in answers if k not in expected_set]
    if unknown:
        raise AssessmentError("شناسه پرسش ناشناخته است", UNKNOWN_ITEM,
                              {"unknown": [str(k) for k in unknown]})

    clean: Dict[str, int] = {}
    invalid: List[Dict[str, Any]] = []
    for it in items:
        if it.id not in answers:
            continue
        value = answers[it.id]
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < len(it.options):
            invalid.append({"item": it.id, "value_type": type(value).__name__})
            continue
        clean[it.id] = value
    if invalid:
        first = invalid[0]
        raise AssessmentError(
            f"پاسخ نامعتبر برای {first['item']}: فقط شماره گزینه (عدد صحیح) پذیرفته می‌شود",
            INVALID_ANSWER, {"items": invalid})

    missing = [item_id for item_id in expected if item_id not in clean]
    if missing:
        raise AssessmentError(
            f"ارزیابی ناقص است؛ {len(missing)} پرسش بی‌پاسخ مانده است",
            INCOMPLETE_ASSESSMENT,
            {"missing": missing, "answered": len(clean), "required": len(expected)})
    return clean


def _dimension_score(items: Sequence[Item], answers: Dict[str, int], dim: str) -> Optional[float]:
    vals: List[float] = []
    for it in items:
        if it.dimension != dim or it.id not in answers:
            continue
        idx = answers[it.id]
        if isinstance(idx, bool) or not isinstance(idx, int) or not 0 <= idx < len(it.options):
            raise AssessmentError(f"پاسخ نامعتبر برای {it.id}: {idx!r}", INVALID_ANSWER)
        value = (len(it.options) - 1 - idx) if it.reverse else idx
        vals.append(value / (len(it.options) - 1) * 100.0)
    return sum(vals) / len(vals) if vals else None


def _response_spread(items: Sequence[Item], clean: Dict[str, int]) -> Tuple[float, bool]:
    """Dispersion of raw option positions on a 0..1 scale, independent of item wording.

    A client who picks the same raw option for every item gets 0.0. Because reverse-keyed
    items exist, that pattern produces a *mixed* trait profile rather than a clean one, which is
    exactly why model release is blocked pending review. The value is descriptive only; it is
    not a reliability or consistency score for the instrument.
    """
    positions = [clean[it.id] / (len(it.options) - 1) for it in items]
    raw_indices = [clean[it.id] for it in items]
    spread = min(1.0, statistics.pstdev(positions) / 0.5) if positions else 0.0
    uniform = bool(raw_indices) and len(set(raw_indices)) == 1
    return round(spread, 3), uniform


def assess(answers: Dict[str, int], items: Sequence[Item] = ITEMS, *, consent: bool = False) -> PsychProfile:
    """Score a complete, consented response sheet.

    Raises ``AssessmentError`` (a ``ValueError``) with a stable ``code``:
    ``CONSENT_REQUIRED``, ``INVALID_ANSWER``, ``UNKNOWN_ITEM`` or ``INCOMPLETE_ASSESSMENT``.
    """
    clean = validate_answers(answers, items)
    if consent is not True:
        raise AssessmentError(
            "رضایت آگاهانه برای انجام ارزیابی لازم است", CONSENT_REQUIRED,
            {"consent_version": CONSENT_VERSION})

    scores: Dict[str, float] = {}
    for dim in DIMENSIONS:
        value = _dimension_score(items, clean, dim)
        if value is not None:
            scores[dim] = round(value, 1)

    # overall: risk appetite carries the most weight, but a low discipline or a very high loss
    # aversion pulls the client down, because those are what actually break a plan in a drawdown
    # appetite rises with risk tolerance, horizon and knowledge; it falls with loss aversion and
    # crowd influence, which is why those two enter as (100 - score) and not as the score itself
    w = {RISK: 0.40, LOSS: 0.20, HORIZON: 0.10, SOCIAL: 0.10, KNOWLEDGE: 0.10, DISCIPLINE: 0.10}
    total = 0.0
    for k, v in scores.items():
        if k not in w:
            continue
        total += w[k] * ((100.0 - v) if k in (LOSS, SOCIAL) else v)
    weight_used = sum(w[k] for k in scores if k in w)
    overall = total / weight_used if weight_used else 0.0

    penalties = 0.0
    flags: List[str] = []
    if scores.get(LOSS, 0) >= 70 and scores.get(RISK, 0) >= 60:
        penalties += 6
        flags.append("تحمل اعلامی بالا اما زیان‌گریزی شدید: در اولین افت، برنامه رها می‌شود")
    if scores.get(DISCIPLINE, 100) <= 35:
        penalties += 5
        flags.append("نظم پایین: سبد باید خودکار مدیریت شود، نه دستی")
    if scores.get(SOCIAL, 0) >= 65:
        penalties += 4
        flags.append("تأثیرپذیری بالا از جمع: سیگنال‌های بیرونی باید مسدود یا محدود شوند")
    if scores.get(HORIZON, 100) <= 30 and scores.get(RISK, 0) >= 55:
        penalties += 8
        flags.append("افق کوتاه با ریسک بالا: ناسازگاری زمانی")

    overall = max(0.0, min(100.0, overall - penalties))
    seg = segment_for(overall)

    response_spread, uniform = _response_spread(items, clean)
    review_required = uniform
    if review_required:
        flags.append(UNIFORM_RESPONSE_FLAG)

    return PsychProfile(scores=scores, overall=round(overall, 1), segment=seg.key,
                        segment_label=seg.label, flags=tuple(flags),
                        response_spread=response_spread, uniform_response=uniform,
                        review_required=review_required,
                        models=() if review_required else seg.models,
                        item_count=len(items), instrument_version=INSTRUMENT_VERSION,
                        consent_version=CONSENT_VERSION, validated=False)


def questionnaire_payload() -> List[dict]:
    """JSON-ready items for the web form, with dimension and option labels."""
    return [{"id": it.id, "text": it.text, "dimension": it.dimension,
             "dimension_label": DIMENSION_LABELS[it.dimension],
             "options": [{"index": i, "label": label} for i, label in enumerate(it.options)]}
            for it in ITEMS]


def assess_canonical_with_life(
    answers: Dict[str, int],
    life_answers: Optional[Dict[str, int]] = None,
    *,
    consent: bool = False,
) -> Dict[str, Any]:
    """Run canonical 24-item assessment and optionally combine with 12-item life context."""
    profile = assess(answers, consent=consent)
    result: Dict[str, Any] = {
        "overall": profile.overall,
        "segment": profile.segment.key,
        "dimensions": dict(profile.dimensions),
        "flags": list(profile.flags),
        "review_required": profile.review_required,
        "models": list(profile.models),
        "life": None,
    }
    if life_answers:
        from aurora.advice.psy_life import assess_life, combine
        life_prof = assess_life(life_answers)
        result["life"] = combine(profile, life_prof)
    return result

