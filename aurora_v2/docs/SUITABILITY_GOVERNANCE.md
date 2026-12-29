# حکمرانی صلاحیت‌سنجی — دروازه سیاست، رضایت، شواهد و بازبینی انسانی

> **وضعیت:** کتابخانه دامنه‌ای خالص (stdlib، حافظه‌ای) + تست واحد. هنوز به API، پایگاه‌داده یا پورتال وصل نشده و برای داده واقعی مشتری مجاز نیست.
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
| `LedgerEvent`, `append_ledger_event`, `verify_ledger` | زنجیره hash-linked مقید به مستأجر با شناسه یکتا، زمان نزولی‌نبودن و تشخیص دست‌کاری. |

## مرزها و آنچه ادعا نمی‌شود

- **ذخیره‌سازی:** دفتر کل در حافظه است؛ نه امضای دیجیتال، نه timestamp معتبر، نه لنگر بیرونی. ذخیره‌سازی پایدار append-only و لنگر بیرونی بخشی از P0-04/P1-01 است.
- **احراز هویت:** شناسه بازبین/نقش/امضای سیاست متادیتای توصیفی است؛ این ماژول بازبین را احراز هویت نمی‌کند.
- **داده واقعی:** فقط با داده مصنوعی تست شده؛ ورود داده واقعی مشتری تا امضای حقوقی/رضایت و تکمیل P0-04/P0-05 مجاز نیست.
- **اعتبار روان‌سنجی:** خروجی این ماژول هیچ ادعایی درباره اعتبار ابزار روان‌سنجی (P1-08) نمی‌کند.
- **تخصیص:** این ماژول تخصیص نمی‌سازد و جای دروازه ریسک (`aurora/institutional/risk/`) را نمی‌گیرد؛ آن دروازه همچنان می‌تواند وتو کند.
- **یکپارچه‌سازی بعدی:** اتصال به API/persistence و اتصال خروجی `review_required` روان‌سنجی (P0-09) به این دروازه در گام بعدی و پس از تصمیم مالک انجام می‌شود.

## تست‌ها

`tests/test_suitability_governance.py` — ۶۳ تست واحد روی Python 3.15 (ویندوز) و انتظار سبز روی 3.10–3.12 در CI. پوشش: دفتر کل (۹)، سیاست (۱۲)، رضایت (۶)، شواهد (۹)، تعارض (۵)، ارزیابی (۱۲)، بازبینی/تجدیدنظر (۱۰).

اجرای محلی:

```bash
cd aurora_v2
py -3 -m unittest tests.test_suitability_governance -v
```
