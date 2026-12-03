# AURORA mobile shell (Capacitor)

ویرایش ۱.۰ · ۳ دسامبر ۲۰۲۶

این پوشه همان کلاینت وب ممیزی‌شده را در یک پوسته بومی بسته‌بندی می‌کند. هیچ کد مرورگری
دوباره نوشته نشده است: `scripts/build_mobile.sh` فایل‌های `site/` را بدون تغییر به
`www/` کپی می‌کند، بنابراین آنچه در گوشی اجرا می‌شود بایت‌به‌بایت همان چیزی است که تست شده.

## ساخت اپ اندروید

```bash
cd mobile/capacitor
npm install
npx cap add android
./../../scripts/build_mobile.sh
npx cap sync android
npx cap open android      # Android Studio → Build APK/AAB
```

## ساخت اپ iOS (روی مک با Xcode)

```bash
cd mobile/capacitor
npm install
npx cap add ios
npx cap sync ios
npx cap open ios          # Xcode → Signing & Capabilities → Archive
```

## چرا اینجا APK ساخته نشد

ساخت APK به Android SDK و ساخت IPA به Xcode و حساب توسعه‌دهنده اپل نیاز دارد؛ هیچ‌کدام
در این محیط نیستند. آنچه اینجا تحویل داده شده، پیکربندی کامل و قابل‌تأیید است، نه باینری.

## نکته امنیتی

`allowMixedContent: false` و `androidScheme: https` عمدی‌اند: اپ هرگز محتوای HTTP را در
کنار HTTPS بار نمی‌کند. اگر روزی `server.url` برای اشاره به میزبان اضافه شود، باید HTTPS
باشد و همان CSP سمت سرور اعمال شود؛ در غیر این صورت اپ به نسخه قدیمی سبد اعتماد می‌کند.
