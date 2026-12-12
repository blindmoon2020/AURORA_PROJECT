# پیشرفت AURORA — 18 از 19 (94.7٪)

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
| ✅ | آلفای کرونباخ پرسشنامه (W09) | ۱۰ بُعد، حداقل ۳۰ پاسخ‌دهنده | `aurora/advice/reliability.py` |
| ✅ | دسترس‌پذیری WCAG AA (W10) | ۷ قاعده روی ۶ صفحه | `aurora/web/a11y.py` |
| ✅ | هشدار رخداد امنیتی و uptime بیرونی (W14/W15) | ۶ قاعده + کاوشگر | `aurora/monitoring/security_events.py` |
| ⛔ | لبه اثبات‌شده برای سرمایه واقعی (دروازه V1) | ۳ از ۱۱ مطالعه · ۰ پس از شارژ برنامه‌ای | `aurora/governance/model_card.py` |

## موانع باز

- **لبه اثبات‌شده برای سرمایه واقعی (دروازه V1)** — سه مطالعه با پیش‌ثبت قفل‌شده و بدون جست‌وجو
  هر هفت شرط را گذراندند (`tsmom_weekly_39`، `xsec_momentum_12_1`، `dual_momentum_39`)، ولی
  وقتی همان برنامه با همه آزمایش‌هایش شارژ می‌شود هیچ‌کدام بالای آستانه نمی‌مانند
  (`docs/V1_PROGRAMME.md`). تا وقتی این عدد اصلاح نشود، سرمایه واقعی صفر می‌ماند.
- **دروازه V2** — زیرساخت و آزمون‌ها کامل است، ولی هیچ نشست کاغذی واقعی ثبت نشده؛ سه شرط
  «اندازه‌گیری‌نشده» است، نه «گذشته» (`docs/V2_GATE.md`).
- **آلفای کرونباخ** — محاسبه و گزارش کامل است، ولی هنوز ۳۰ پاسخ‌دهنده واقعی در
  `journal/psy_responses.jsonl` نیست؛ عددی منتشر نمی‌شود.
