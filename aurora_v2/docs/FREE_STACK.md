# پشته رایگان با کیفیت بالا · ویرایش ۱.۰

هر ردیف یا در حال استفاده است یا مسیر ثبت‌نام دارد. هیچ‌کدام کارت بانکی لازم ندارد مگر جایی که
صریح نوشته شده باشد. کلیدها فقط از فرم امن وارد می‌شوند، هرگز در گفتگو.

## ۱. میزبانی و استقرار

| سرویس | چه می‌دهد | رایگان | لینک |
| --- | --- | --- | --- |
| Render | وب‌سرویس Docker، HTTPS خودکار، دامنه اختصاصی | بله؛ خواب ۱۵ دقیقه‌ای | https://render.com |
| Fly.io | ماشین کوچک + volume پایدار | اعتبار آزمایشی؛ سپس حدود ۲ دلار ماهانه | https://fly.io |
| Cloudflare | DNS رایگان، TLS، WAF، Turnstile (کپچا) | بله | https://dash.cloudflare.com/sign-up |
| GitHub Actions | CI، اجرای شبانه پژوهش، اسکن امنیتی | ۲۰۰۰ دقیقه ماهانه برای مخزن خصوصی | https://github.com/settings/billing |

## ۲. داده زنده و بنیادی (بدون کلید)

| منبع | پوشش | محدودیت | لینک |
| --- | --- | --- | --- |
| Yahoo Finance Chart API | سهام، ETF، رمزارز، ارز، شاخص | غیررسمی؛ ممکن است محدود شود | https://query1.finance.yahoo.com/v8/finance/chart/SPY |
| Stooq | سهام آمریکا و اروپا، CSV | تأخیر روزانه | https://stooq.com |
| FRED | ماکرو آمریکا و جهان | کلید رایگان | https://fred.stlouisfed.org/docs/api/api_key.html |
| EIA | انرژی و نفت | کلید رایگان | https://www.eia.gov/opendata/register.php |
| TSETMC | بورس تهران | دسترسی از IP ایران بهتر است | https://tsetmc.com |
| Codal | صورت‌های مالی بورس تهران | بدون کلید | https://codal.ir |
| Frankfurter | نرخ ارز ECB | بدون کلید | https://frankfurter.dev |
| Alpha Vantage | سهام، ارز، بنیادی | ۲۵ درخواست در روز | https://www.alphavantage.co/support/#api-key |
| Finnhub | سهام، اخبار، بنیادی | ۶۰ درخواست در دقیقه | https://finnhub.io/register |
| Twelve Data | سهام و کریپتو | ۸۰۰ درخواست روز | https://twelvedata.com/pricing |

## ۳. پایگاه داده، صف و پایش

| سرویس | چه می‌دهد | رایگان | لینک |
| --- | --- | --- | --- |
| Neon | PostgreSQL serverless | ۰.۵ گیگابایت | https://neon.tech |
| Supabase | Postgres + Auth + Storage | ۵۰۰ مگابایت | https://supabase.com |
| Upstash | Redis و Kafka serverless | ۱۰ هزار فرمان روز | https://upstash.com |
| UptimeRobot | پایش آدرس و هشدار | ۵۰ مانیتور، هر ۵ دقیقه | https://uptimerobot.com |
| Sentry | ردیابی خطا | ۵ هزار خطا در ماه | https://sentry.io/signup |

## ۴. امنیت و کیفیت کد

| ابزار | چه می‌دهد | لینک |
| --- | --- | --- |
| OWASP ZAP | اسکن آسیب‌پذیری وب | https://www.zaproxy.org/download/ |
| Trivy | اسکن ایمیج و وابستگی | https://trivy.dev |
| gitleaks | جلوگیری از لو رفتن کلید | https://gitleaks.io |
| Dependabot | به‌روزرسانی خودکار وابستگی | https://github.com/dependabot |
| Mozilla Observatory | نمره هدرهای امنیتی سایت | https://developer.mozilla.org/observatory |
| Have I Been Pwned | بررسی رمز لو رفته | https://haveibeenpwned.com/API/Key |

## ۵. هوش مصنوعی، طراحی و دسترس‌پذیری

| سرویس | چه می‌دهد | رایگان | لینک |
| --- | --- | --- | --- |
| Google AI Studio (Gemini) | مدل زبانی با سهمیه روزانه | بله | https://aistudio.google.com/apikey |
| Groq | استنتاج سریع مدل‌های باز | سهمیه رایگان | https://console.groq.com |
| OpenRouter | دسترسی به چند مدل با یک کلید | مدل‌های رایگان دارد | https://openrouter.ai |
| Hugging Face | مدل و دیتاست | بله | https://huggingface.co |
| Vazirmatn | فونت فارسی با کیفیت | آزاد | https://github.com/rastikerdar/vazirmatn |
| Google Fonts | فونت چندزبانه | بله | https://fonts.google.com |
| Lighthouse | نمره کارایی و SEO | داخلی کروم | https://developer.chrome.com/docs/lighthouse/overview |
| axe DevTools | تست دسترس‌پذیری | افزونه رایگان | https://www.deque.com/axe/devtools/ |
| Figma | طراحی رابط | پلن رایگان | https://figma.com |

## ۶. موبایل

| ابزار | چه می‌دهد | لینک |
| --- | --- | --- |
| Capacitor | بسته‌بندی وب به اپ | https://capacitorjs.com |
| Android Studio | ساخت APK | https://developer.android.com/studio |
| PWABuilder | ساخت بسته نصب از PWA | https://www.pwabuilder.com |

**قاعده:** هر سرویس تازه فقط وقتی اضافه می‌شود که یک ضعف مشخص را ببندد؛ افزودن ابزار بدون
مصرف، پیچیدگی است نه پیشرفت.
