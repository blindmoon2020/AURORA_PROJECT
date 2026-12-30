# حکمرانی صلاحیت‌سنجی — دروازه سیاست، رضایت، شواهد و بازبینی انسانی

> **وضعیت:** کتابخانه دامنه‌ای خالص (stdlib) + ذخیره‌ساز پایدار SQLite با زنجیرهٔ hash-linked، تریگرهای append-only، بازیابی idempotent و تشخیص دست‌کاری/کوتاه‌سازی با checkpoint؛ متصل‌شده به جریان آنبوردینگ از طریق `POST /api/suitability/precheck`. هنوز امضای دیجیتال، timestamp معتبر، لنگر بیرونی خودکار، احراز هویت واقعی بازبین یا رابط کاربری اختصاصی ندارد و برای داده واقعی مشتری مجاز نیست.
> **منشأ الگو:** `NEXORA` (کامیت `3669c79a84afb556e61e5a98fdb3897785e64f8f`، مستند `docs/P3_SUITABILITY_GOVERNANCE_AND_EVIDENCE_DESIGN.md` و بسته `src/nexora/suitability/`). NEXORA مجوزنامه ندارد؛ بنابراین فقط **الگو** بازپیاده‌سازی شده و هیچ کدی کپی نشده است. جزئیات در `docs/DONOR_PROVENANCE.md`.

## چه مشکلی را حل می‌کند

در جریان پایلوت ۹۰روزه، خروجی روان‌سنجی (P0-09) فقط می‌گوید پرونده «کامل» است یا «نیازمند بازبینی انسانی». اما برای اینکه یک پرونده به تخصیص پیشنهادی برسد، سه پرسش دیگر هم باید پاسخ داشته باشد: با کدام نسخه سیاست؟ با رضایت معتبر چه کسی و برای چه هدفی؟ و بر پایه شواهد تازه و تأییدشده؟ این ماژول همان دروازه را به‌صورت fail-closed پیاده می‌کند:

```
پرونده روان‌سنجی (P0-09)
        │
        ▼
[1] سیاست: نسخه دقیق، فعال، در دامنه حوزه قضایی/هدف، با تأیید مستقل
        │  (نبود ⇒ POLICY_BLOCKED)
        ▼
[2] رضایت: فعال، بدون ابطال، مقید به مستأجر/شخص/هدف/نسخه سیاست
        │  (نبود/ابطال ⇒ CONSENT_BLOCKED)
        ▼
[3] شواهد: همه انواع الزامی، تأییدشده، به‌روز، غیرآینده، در دامنه
        │  (نقص ⇒ EVIDENCE_BLOCKED)
        ▼
[4] تعارض: مقایسه دقیق ادعاهای تأییدشده؛ هیچ میانگین/انتخاب خودکار
        │  (تعارض ⇒ CONFLICT_REVIEW)
        ▼
[5] پرونده بازبینی انسانی (OPEN)  ←  HUMAN_REVIEW
        │
        ▼
تصمیم بازبین مستقل (APPROVED / REJECTED) → تجدیدنظر → بازبینی مجدد با ممنوعیت بازبین قبلی
```

نکته کلیدی: **عبور از دروازه هرگز «تأیید صلاحیت» یا «مجوز تخصیص» نیست.** خروجی فقط یک پرونده بازبینی انسانی باز می‌کند و پرچم‌های `investment_recommendation`، `allocation_authorized` و `execution_authorized` همیشه `false` هستند و در سازنده کلاس هم بررسی می‌شوند (نمی‌توان بعداً `True` کرد).

## API

```python
from aurora.institutional import suitability_governance as sg

result = sg.evaluate_suitability(
    assessment_id="as-1", tenant="t1", subject="s1", purpose="pilot_onboarding",
    policy_id="pol-1", policy_version="1.0", jurisdiction="IR",
    revisions=(policy_revision,), consent=consent_grant,
    evidence=(evidence_item, ...), assertions=(sg.Assertion(evidence_item, "risk_capacity", "medium"),),
    at=now, case_id="case-1", opened_by="advisor-1", actor="api-gateway",
    max_age=timedelta(days=90),
)
result.outcome        # Outcome.HUMAN_REVIEW | CONFLICT_REVIEW | ..._BLOCKED
result.review_case    # فقط برای دو حالت بازبینی؛ در غیر این صورت None
result.ledger         # زنجیره hash-linked با یک رویداد برای این ارزیابی

case = sg.record_verdict(result.review_case, reviewer_id="reviewer-1",
                         reviewer_role="compliance_officer", verdict=sg.VerdictKind.APPROVE,
                         rationale="...", at=now2)
appealed = sg.file_appeal(case, appeal_id="ap-1", appellant_id="subject", rationale="...", at=now3)
fresh = sg.open_rereview(appealed, case_id="case-2", opened_by="advisor-2", at=now4)
```

| مؤلفه | نقش |
|---|---|
| `PolicyRevision`, `PolicySignoff`, `pick_policy` | نسخه دقیق سیاست + بازه اعتبار + دامنه + تأیید مستقل (مالک تنها کافی نیست). سند با SHA-256 متن بررسی می‌شود. |
| `ConsentGrant`, `consent_active`, `withdraw_consent` | رضایت مقید به مستأجر/شخص/هدف/سیاست/نسخه؛ ابطال snapshot جدید می‌سازد. |
| `EvidenceItem`, `inspect_evidence` | تأیید هویت تأییدکننده، کهنگی (`max_age`)، آینده‌داری، انقضا، دامنه و حوزه قضایی. همه دلایل ردّ گزارش می‌شوند. |
| `Assertion`, `find_conflicts` | تعارض فقط با برابری دقیق مقادیر نرمال‌شده؛ خروجی `CLEAR` / `CONFLICT` / `INVALID_EVIDENCE` / `UNASSESSED`. |
| `evaluate_suitability` | ارکستراتور دروازه‌ها + ثبت رویداد در دفتر کل. |
| `ReviewCase`, `record_verdict`, `file_appeal`, `open_rereview` | جدایی وظایف: سازنده/ویرایشگر شواهد/بازبین ممنوع‌شده نمی‌توانند رأی دهند؛ رأی اول حفظ می‌شود؛ بازبینی مجدد بازبین قبلی را ممنوع می‌کند. |
| `LedgerEvent`, `append_ledger_event`, `ledger_event_digest`, `verify_ledger` | زنجیره hash-linked مقید به مستأجر با شناسه یکتا، زمان نزولی‌نبودن و تشخیص دست‌کاری. `ledger_event_digest` همان مواد متعارف را برای بازمحاسبهٔ ردیف‌های ذخیره‌شده در اختیار ذخیره‌ساز پایدار می‌گذارد. |
| `DurableSuitabilityLedger` (`suitability_store.py`) | ذخیره‌ساز پایدار append-only روی SQLite: زنجیرهٔ مستقل برای هر `(tenant, aggregate)`، تریگرهای `BEFORE UPDATE/DELETE`، افزودن اتمیک با `BEGIN IMMEDIATE`، بازیابی idempotent، تشخیص دست‌کاری و `LedgerCheckpoint` برای لنگر بیرونی. |

## دفتر کل پایدار — `aurora/institutional/suitability_store.py`

کلاس `DurableSuitabilityLedger(path)` یک فایل SQLite می‌سازد و نگه می‌دارد (pure stdlib؛ بدون وابستگی جدید):

- **واحد زنجیره:** هر `(tenant, assessment_id)` زنجیرهٔ مستقل خود را از `GENESIS` شروع می‌کند؛ ردیف‌ها با کلید `(tenant, aggregate, seq)` ذخیره می‌شوند. زنجیرهٔ یک ارزیابی می‌تواند با رویدادهای پیگیری بازبینی (`suitability.review.*`) رشد کند؛ ترتیب بین ارزیابی‌های مختلف ادعا نمی‌شود.
- **Append-only در سطح پایگاه‌داده:** تریگرهای `suitability_ledger_no_update` و `suitability_ledger_no_delete` هر `UPDATE`/`DELETE` را با `RAISE(ABORT,'append_only_ledger')` رد می‌کنند. وجود هر دو تریگر در هر خواندن و نوشتن بازبینی می‌شود؛ پایگاهی که تریگرهایش حذف شده باشند «خراب» اعلام می‌شود و نوشتن/خواندن معتبر از آن انجام نمی‌شود.
- **افزودن اتمیک:** `persist(assessment)` داخل `BEGIN IMMEDIATE` زنجیرهٔ ذخیره‌شده را بازبینی می‌کند، می‌خواهد زنجیرهٔ مهروموم‌شدهٔ ارزیابی دقیقاً همان پیشوند ذخیره‌شده باشد و فقط دنبالهٔ جدید را در همان تراکنش درج می‌کند. هر خطا کل تراکنش را rollback می‌کند. `persist` دوباره برای همان ارزیابی idempotent است؛ شناسهٔ ارزیابی با محتوای متفاوت یا دنبالهٔ واگرا ⇒ `LedgerConflict`.
- **تشخیص دست‌کاری:** `verify(tenant=None, aggregate=None)` همهٔ ردیف‌ها را با همان مواد متعارف `ledger_event_digest` بازمحاسبه می‌کند: تغییر فیلد، لینک قبلی شکسته، شکاف در `seq`، رکورد تکراری یا تریگر گم‌شده گزارش می‌شود.
- **Checkpoint و کوتاه‌سازی:** `checkpoint(tenant, aggregate)` و `anchor(...)` سر زنجیره را برای نگه‌داری بیرون از پایگاه‌داده برمی‌گردانند. `verify_checkpoint(cp)` کوتاه‌شدن دنباله یا بازنویسی کامل زنجیره با hashهای خودسازگار را که `verify` به‌تنهایی نمی‌بیند آشکار می‌کند.
- **محدودیت صریح:** هر کسی که فایل پایگاه‌داده را در اختیار داشته باشد می‌تواند با حذف تریگرها کل زنجیره را بازنویسی یا کوتاه کند؛ `verify` و checkpoint ثابت‌شده این را *آشکار* می‌کنند، نه اینکه از آن جلوگیری کنند. امضای دیجیتال، timestamp معتبر و لنگر بیرونی خودکار هنوز وجود ندارد. هیچ رمزنگاری at-rest یا مدیریت کلید نیست؛ فقط متادیتای مبهم و digest ذخیره شود، نه داده شخصی/مالی خام.

```python
from aurora.institutional.suitability_store import DurableSuitabilityLedger, LedgerConflict

store = DurableSuitabilityLedger("aurora_suitability_ledger.sqlite3")
cp = store.persist(result)                 # زنجیرهٔ مهروموم‌شده را اتمیک ذخیره می‌کند
store.verify("t1", result.assessment_id)   # (True, None) یا (False, reason)
store.events("t1", result.assessment_id)   # فقط زنجیرهٔ همان مستأجر و ارزیابی
pinned = store.checkpoint("t1", result.assessment_id)  # بیرون از پایگاه‌داده نگه دارید
store.verify_checkpoint(pinned)            # تشخیص کوتاه‌سازی/بازنویسی
```

### اتصال HTTP و سرور

- اگر `DurableSuitabilityLedger` به `onboarding_api.suitability_precheck(..., store=store)` یا `app.handle(..., suitability_store=store)` داده شود، `POST /api/suitability/precheck` پیش از اجرای دروازه زنجیرهٔ ذخیره‌شدهٔ همان `(tenant, assessment_id)` را بازبینی می‌کند (پایگاه خراب ⇒ پاسخ 503 و هیچ نتیجه‌ای صادر نمی‌شود)، ارزیابی تازه را می‌سازد، اتمیک ذخیره می‌کند و در بلوک `ledger` پاسخ `durable: true`، `tenant`، `aggregate` و `events` را برمی‌گرداند. ارسال دوبارهٔ دقیقاً همان درخواست idempotent است؛ استفادهٔ دوباره از `assessment_id` با محتوای متفاوت ⇒ 409.
- `aurora/web/server.py` هنگام ساخت سرور به‌طور پیش‌فرض یک دفتر پایدار در کنار پایگاه‌دادهٔ اصلی می‌سازد (یا مسیر `--suitability-ledger` / متغیر محیطی `AURORA_SUITABILITY_LEDGER`) و آن را به مسیرهای HTTP تزریق می‌کند.
- بدون دادن `store` (مثلاً فراخوانی مستقیم کتابخانه در تست‌های قبلی)، رفتار دقیقاً همان پیش‌بررسی در حافظه است.

## اتصال به جریان آنبوردینگ — `POST /api/suitability/precheck`

مسیر جدید در `aurora/web/app.py` ثبت شده، در `aurora/web/openapi.py` مستند است و منطق آن در `aurora/web/onboarding_api.py` (تابع `suitability_precheck`) و `aurora/web/suitability_precheck.py` (مرز JSON و نگاشت به ماژول حکمرانی) قرار دارد:

1. پاسخ‌های روان‌سنجی با همان قواعد سخت‌گیرانه P0-09 (`psychometrics.assess`) و رضایت آگاهانه امتیازدهی می‌شوند.
2. بسته `suitability` (سیاست‌ها، رضایت حکمرانی، شواهد، ادعاها، دامنه و زمان‌ها) با تجزیهٔ سخت‌گیرانه به dataclassهای `suitability_governance` تبدیل می‌شود؛ نوع اشتباه، فیلد غایب، زمان بدون منطقه زمانی، شناسه شواهد تکراری یا ارجاع ادعا به شواهد ناموجود ⇒ خطای 400 (و خطای روان‌سنجی ⇒ 422 با کد).
3. دروازه اجرا می‌شود و نتیجه به شکل JSON برمی‌گردد:

```json
{
  "validated": false,
  "outcome": "pending_human_review | conflict_requires_review | blocked_*",
  "blocked": false,
  "human_review_required": true,
  "next_step": "route_to_human_review | resolve_blockers",
  "reasons": ["automated_gates_passed_human_review_required"],
  "gate_reasons": ["automated_gates_passed_human_review_required"],
  "policy": {"id": "pol-1", "version": "1.0"},
  "evidence_ids": ["ev-1"],
  "review_case": {"case_id": "case-1", "stage": "open", "opened_by": "advisor-1", "opened_at": "..."},
  "ledger": {"verified": true, "events": 1, "head_digest": "<sha256>"},
  "psychometric": {"validated": false, "assessment_status": "RELEASED | REVIEW_REQUIRED",
                    "review_required": false, "uniform_response": false, "models": []},
  "authority": {"investment_recommendation": false, "allocation_authorized": false,
                "execution_authorized": false},
  "disclaimer": "..."
}
```

نکات اتصال:
- پرچم `review_required` روان‌سنجی (پاسخ یکنواخت) هرگز دروازه را دور نمی‌زند؛ فقط به‌عنوان `psychometric_pattern_requires_human_review` به `reasons` اضافه می‌شود و `gate_reasons` دست‌نخورده می‌ماند.
- `gate_reasons` و `ledger.head_digest` از همان ارزیابی مهروموم‌شده می‌آیند؛ `authority` همیشه از پرچم‌های `SuitabilityAssessment` کپی می‌شود و ورودی کاربر نمی‌تواند آن را تغییر دهد.
- اگر `document_sha256` سیاست فرستاده نشود از `document_text` محاسبه می‌شود؛ اگر فرستاده شود باید دقیقاً منطبق باشد.
- این مسیر **فقط پیش‌بررسی** است؛ `proposal` فعلی را مجبور به عبور از دروازه نکرده‌ایم تا جریان آموزشی موجود نشکند. اجرای اجباری دروازه روی `proposal`/تخصیص، پس از تصویب سیاست واقعی و پایدارسازی دفتر کل، گام بعدی است.

## مرزها و آنچه ادعا نمی‌شود

- **ذخیره‌سازی:** کتابخانهٔ دامنه‌ای هنوز می‌تواند در حافظه اجرا شود، اما ذخیره‌ساز پایدار append-only (SQLite) اکنون موجود و در سرور HTTP به‌طور پیش‌فرض فعال است. هنوز امضای دیجیتال، timestamp معتبر و لنگر بیرونی خودکار وجود ندارد؛ لنگر بیرونی دوره‌ای همچنان بخشی از P0-04/P1-01 است.
- **احراز هویت:** شناسه بازبین/نقش/امضای سیاست متادیتای توصیفی است؛ این ماژول بازبین را احراز هویت نمی‌کند. مسیر HTTP با نشست کاربر احراز هویت‌شده محافظت می‌شود، اما هویت بازبین حکمرانی را تأیید نمی‌کند.
- **داده واقعی:** فقط با داده مصنوعی تست شده؛ ورود داده واقعی مشتری تا امضای حقوقی/رضایت و تکمیل P0-04/P0-05 مجاز نیست.
- **اعتبار روان‌سنجی:** خروجی این ماژول هیچ ادعایی درباره اعتبار ابزار روان‌سنجی (P1-08) نمی‌کند.
- **تخصیص:** این ماژول تخصیص نمی‌سازد و جای دروازه ریسک (`aurora/institutional/risk/`) را نمی‌گیرد؛ آن دروازه همچنان می‌تواند وتو کند. خروجی موفق فقط پرونده بازبینی انسانی باز می‌کند.
- **اجرای اجباری روی `proposal`:** هنوز انجام نشده؛ `proposal` فعلی با همان رفتار P0-09 کار می‌کند و پیش‌بررسی حکمرانی یک مسیر جداگانه است.

## تست‌ها

- `tests/test_suitability_governance.py` — ۶۳ تست واحد (دفتر کل ۹، سیاست ۱۲، رضایت ۶، شواهد ۹، تعارض ۵، ارزیابی ۱۲، بازبینی/تجدیدنظر ۱۰).
- `tests/test_suitability_onboarding.py` — ۲۷ تست واحد برای پل آنبوردینگ (مسیر موفق، پاسخ یکنواخت، بلوک‌های سیاست/رضایت/شواهد/کهنگی، تعارض، اعتبارسنجی مرز JSON، مسیر HTTP و OpenAPI).
- `tests/test_suitability_durable_ledger.py` — ۴۱ تست واحد برای ذخیره‌ساز پایدار: پایداری پس از بازگشایی، idempotency، رشد زنجیره با رویداد بازبینی، استقلال زنجیرهٔ مستأجر/ارزیابی، رد دنبالهٔ واگرا/کوتاه‌تر، تریگرهای `UPDATE`/`DELETE`، تشخیص حذف تریگر، تغییر فیلد/لینک/شکاف، کوتاه‌سازی و بازنویسی کامل در برابر checkpoint، هم‌روندی، اتصال HTTP (200/409/503/400) و ساخت سرور.
- اجرای محلی روی Python 3.15 (ویندوز): `tests.test_suitability_durable_ledger` به‌تنهایی ۴۱ تست OK؛ مجموعهٔ حکمرانی/آنبوردینگ/روان‌سنجی در CI بررسی می‌شود.

اجرای محلی:

```bash
cd aurora_v2
py -3 -m unittest tests.test_suitability_durable_ledger tests.test_suitability_governance tests.test_suitability_onboarding tests.test_psychometrics_hardening -v
```
