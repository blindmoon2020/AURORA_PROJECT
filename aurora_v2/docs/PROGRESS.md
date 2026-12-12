# پیشرفت AURORA — ۲۳ از ۲۳ قلم مهندسی؛ دو ورودی بیرونی باز

| ✅ | دسته‌های از پیش تعریف‌شده روانشناسی | 5 | `aurora/advice/psychometrics.py` |
| ✅ | پرسش‌های روانشناسی (پایه + زندگی) | 36 | `aurora/advice/psy_life_items.py` |
| ✅ | مدل‌های سبد سرمایه‌گذاری | 7 | `aurora/advice/models.py` |
| ✅ | ارزهای ورودی سرمایه | 9 | `aurora/advice/models.py` |
| ✅ | زبان‌های رابط کاربری | 11 | `aurora/web/i18n.py` |
| ✅ | دوره‌های پایش سبد | 6 | `aurora/advice/review.py` |
| ✅ | سطوح احراز هویت | 4 | `aurora/saas/kyc.py` |
| ✅ | پلتفرم‌های مرجع بررسی‌شده | 41 | `aurora/governance/benchmark.py` |
| ✅ | پایش انحراف (هفتگی + زنده) | 2 | `aurora/monitoring/weekly.py` |
| ✅ | مسیرهای اپ موبایل (PWA) | 5 | `aurora/web/mobile.py` |
| ✅ | نشست پایدار در پایگاه داده | 1 | `aurora/saas/auth_store.py` |
| ✅ | ژورنال معاملات با نمودار | 1 | `aurora/web/journal_page.py` |
| ✅ | دارایی و نیاز نقدینگی مشتری | 1 | `aurora/advice/balance_sheet.py` |
| ✅ | مسیر کارگزار و تطبیق | 3 | `aurora/execution/broker.py` |
| ✅ | زیرساخت دروازه V2 و دفتر کاغذی هش‌زنجیره‌ای | ۳ شرط، ۰ اندازه‌گیری‌شده | `aurora/governance/v2_gate.py` |
| ✅ | پل صورت‌حساب کارگزار به دفتر و سند بسته‌شدن V2 | CSV شش‌ستونی، تطبیق، بدون ورود دوباره | `aurora/execution/statement.py` · `docs/V2_CLOSURE.md` |
| ✅ | بسته‌شدن V1 به‌عنوان تصمیم | ۱۱ مطالعه · ۳ تأیید تک‌مطالعه · ۰ پس از شارژ | `scripts/v1_closure.py` · `docs/V1_CLOSURE.md` |
| ✅ | آلفای کرونباخ پرسشنامه (W09) | ۱۰ بُعد، حداقل ۳۰ پاسخ‌دهنده | `aurora/advice/reliability.py` |
| ✅ | سطح ریسک ۱ تا ۷ و سند پروفایل ریسک | ۷ سطح، ۵ سگمنت، ۷ مدل | `aurora/advice/psychometrics.py` · `docs/RISK_PROFILE.md` |
| ✅ | دسترس‌پذیری WCAG AA (W10) | ۷ قاعده روی ۶ صفحه | `aurora/web/a11y.py` |
| ✅ | سخت‌سازی امنیتی صفحه‌ها و API | CSP فقط same-origin، POST فقط JSON، HSTS، COOP/CORP | `aurora/web/app.py` · `aurora/web/assets.py` |
| ✅ | دفتر رخداد احراز هویت و گزارش هشدار | ۹ رخداد ثبت‌شده، ۶ قاعده هشدار | `aurora/saas/auth_store.py` · `scripts/security_report.py` |
| ✅ | هشدار رخداد امنیتی و uptime بیرونی (W14/W15) | ۶ قاعده + کاوشگر | `aurora/monitoring/security_events.py` |

## دو ورودی بیرونی باز (کارِ مهندسی نیست)

- **دروازه V2** — ابزار کامل است، ولی هیچ صورت‌حساب واقعی کارگزار وارد نشده؛ سه شرط
  «اندازه‌گیری‌نشده» است، نه «گذشته» (`docs/V2_CLOSURE.md`). ورودی لازم: یک CSV شش‌ستونی از
  بروکر دمو، و تکرار آن تا ۹۰ روز یا ۲۰۰ فیل.
- **آلفای کرونباخ** — محاسبه و گزارش کامل است، ولی هنوز ۳۰ پاسخ‌دهنده واقعی در
  `journal/psy_responses.jsonl` نیست؛ عددی منتشر نمی‌شود.

## تصمیم بسته V1

V1 دیگر مانع باز نیست؛ **به‌عنوان تصمیم بسته شد**: سه مطالعه هر هفت شرط را گذراندند، ولی هیچ‌کدام
پس از شارژ برنامه‌ای بالای آستانه نماند، پس سرمایه واقعی صفر می‌ماند. بازکردن دوباره فقط با
فرضیه‌ای تازه و پیش‌ثبت تازه ممکن است، نه با بهینه‌سازی مجدد همان فرضیه (`docs/V1_CLOSURE.md`).
