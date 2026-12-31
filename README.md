<div align="center">

# 🌍 ProxyAggregator

### کانفیگ‌های سالم و تست‌شده، هر ۳۰ دقیقه

[![Update configs](https://github.com/GozargahAzadi/ProxyAggregator/actions/workflows/update.yml/badge.svg)](https://github.com/GozargahAzadi/ProxyAggregator/actions/workflows/update.yml)
[![Tests](https://github.com/GozargahAzadi/ProxyAggregator/actions/workflows/tests.yml/badge.svg)](https://github.com/GozargahAzadi/ProxyAggregator/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-orange.svg)](LICENSE)

![healthy](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FGozargahAzadi%2FProxyAggregator%2Fmain%2Findex.json&query=%24.healthy&label=healthy%20configs&color=brightgreen)
![tested](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FGozargahAzadi%2FProxyAggregator%2Fmain%2Fhealth.json&query=%24.tested&label=tested%20last%20run&color=blue)
![passed](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FGozargahAzadi%2FProxyAggregator%2Fmain%2Fhealth.json&query=%24.passed&label=passed&color=orange)
![last commit](https://img.shields.io/github/last-commit/GozargahAzadi/ProxyAggregator)

**[📥 لینک سابسکریپشن اصلی](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/sub.txt)** ·
[⭐ بهترین‌ها](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/best.txt) ·
[📊 آمار زنده](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/health.json)

</div>

---

## این مخزن چیه؟

تجمیع‌کننده خودکار کانفیگ‌های عمومی پروکسی؛ بدون سرور و دیتابیس، فقط روی
GitHub Actions. هر ۳۰ دقیقه از حدود **۲۶ منبع عمومی** کانفیگ جمع می‌شه،
تکراری‌ها حذف می‌شن و فقط کانفیگ‌هایی منتشر می‌شن که **تست سلامت واقعی**
رو پاس کرده باشن؛ یعنی ترافیک واقعاً از داخل پروکسی رد شده (با Xray-core)،
نه فقط چک فرمت. کانفیگ تست‌نشده هیچ‌وقت به‌عنوان «سالم» منتشر نمی‌شه.

رتبه‌بندی بر اساس **نزدیکی کشور سرور به ایران**ه؛ هرچه سرور نزدیک‌تر،
معمولاً کیفیت برای کاربر ایرانی بهتر. ریمارک هر کانفیگ هم لوکیشنش رو
نشون می‌ده، مثلاً: `GozargahAzadi 🇩🇪 DE` یا `GozargahAzadi 🇹🇷 TR`

> **English summary:** Automated aggregator of publicly released proxy
> configs. Every 30 minutes GitHub Actions collects configs from ~26
> public sources, deduplicates them, ranks them mainly by proximity of
> the server country to Iran, and publishes **only configs that passed a
> real through-proxy health test** (batch Xray-core). Each config's
> remark carries its server location, e.g. `GozargahAzadi 🇩🇪 DE`.
> Outputs are categorized by protocol and by country.

## 📥 لینک‌های سابسکریپشن

لینک اصلی رو توی کلاینتت (Hiddify، v2rayNG، Nekoray، Streisand و…)
به‌عنوان Subscription اضافه کن:

```
https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/sub.txt
```

| فایل | محتوا |
|---|---|
| [`sub.txt`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/sub.txt) | سابسکریپشن اصلی؛ حدود ۳۰۰ کانفیگ برتر سالم (base64، سازگار با Hiddify) |
| [`best.txt`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/best.txt) | ۱۰۰ کانفیگ برتر، متن ساده |
| [`all.txt`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/all.txt) / [`all_base64.txt`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/all_base64.txt) | همه کانفیگ‌های سالم این دور |
| `protocols/<protocol>.txt` | جدا بر اساس پروتکل: [`vless`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/protocols/vless.txt)، [`vmess`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/protocols/vmess.txt)، [`trojan`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/protocols/trojan.txt)، [`shadowsocks`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/protocols/shadowsocks.txt)، [`socks`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/protocols/socks.txt)، [`reality`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/protocols/reality.txt) (هرکدام نسخه `_base64` هم دارد) |
| `countries/<CC>.txt` | جدا بر اساس کشور سرور، مثل [`TR`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/countries/TR.txt) ترکیه، [`AE`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/countries/AE.txt) امارات، [`DE`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/countries/DE.txt) آلمان، [`NL`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/countries/NL.txt) هلند (هرکدام نسخه `_base64` هم دارد) |
| [`verified/configs_base64.txt`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/verified/configs_base64.txt) | همه کانفیگ‌های سالم (verified) |
| [`fast/configs_base64.txt`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/fast/configs_base64.txt) | ⚡ سریع‌ها: سالم + تأخیر اندازه‌گیری‌شده زیر ۸۰۰ms |
| [`secure/configs_base64.txt`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/secure/configs_base64.txt) | 🔐 امن‌ها: سالم + TLS/Reality بدون خاموش‌کردن بررسی گواهی |
| [`clash.yaml`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/clash.yaml) | پروفایل کامل Clash / mihomo با گروه url-test |
| [`singbox.json`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/singbox.json) | کانفیگ کامل sing-box با گروه urltest |
| [`index.json`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/index.json) | آمار: تعداد سالم‌ها، tierها، پروتکل‌ها، کشورها و لینک همه فایل‌ها |
| [`health.json`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/health.json) | گزارش هر اجرا: سلامت منابع، تعداد تست‌شده/پاس‌شده، خطاها |

**📱 روی گوشی؟** QR سابسکریپشن اصلی رو با کلاینتت اسکن کن (خود لینک رو
رمز می‌کنه، پس همیشه تازه‌ترین لیست رو می‌گیری):

<img src="assets/qr-sub.svg" width="160" alt="QR subscription"> <img src="assets/qr-best.svg" width="160" alt="QR best">

**🪞 میرور jsDelivr** — فقط اگه `raw.githubusercontent.com` برات بسته‌ست،
پیشوند لینک رو عوض کن (ممکنه تا چند ساعت عقب‌تر باشه):

```
https://cdn.jsdelivr.net/gh/GozargahAzadi/ProxyAggregator@main/sub.txt
```

**📊 داشبورد زنده:** [`docs/index.html`](docs/index.html) آمار رو مستقیم از
`health.json` و `index.json` می‌خونه (با فعال‌کردن GitHub Pages روی
پوشه `docs` آنلاین می‌شه).

مسیرهای قدیمی (`all/configs.txt`، `top100.txt` و `protocols/*.txt`) هم
حفظ شده‌اند تا لینک‌های قبلی نشکنند. لیست کامل کشورها توی
[`index.json`](https://raw.githubusercontent.com/GozargahAzadi/ProxyAggregator/main/index.json)
هست و با هر اجرا به‌روز می‌شه.

## ⚙️ چطور کار می‌کند؟

1. **جمع‌آوری** — منابع در فایل [`sources.txt`](sources.txt) با وزن اعتماد
   تعریف شده‌اند؛ اولویت با فیدهای تست‌شده/رتبه‌بندی‌شده بالادستی و
   جمع‌کننده‌های تلگرامی است. فقط کانفیگ‌هایی که صاحبشان عمومی منتشر
   کرده‌اند؛ منبع مرده شناسایی و جایگزین می‌شود، نه اینکه بی‌صدا خالی
   برگردد.
2. **پاک‌سازی و حذف تکراری** — پارس همه پروتکل‌ها (VLESS، VMess، Trojan،
   Shadowsocks، Hysteria2، TUIC، SOCKS)، اعتبارسنجی ساختاری و
   فینگرپرینت بر اساس پارامترهای واقعی اتصال، نه ریمارک.
3. **رتبه‌بندی** — نزدیکی کشور سرور به ایران مهم‌ترین عامل است (۴۵٪)؛
   بعد وزن منبع، دیده‌شدن در چند منبع، تازگی و امنیت (Reality/TLS).
   کشور از روی IP سرور با کش تعیین می‌شود. چون تست روی رانر گیت‌هاب
   (آمریکا) انجام می‌شود، latency اندازه‌گیری‌شده وزن کمی دارد.
4. **تست سلامت واقعی و سبک** — در هر اجرا حداکثر حدود ۵۵۰ نامزد برتر،
   به‌علاوه سالم‌های قبلی برای تست مجدد، به‌صورت دسته‌ای با یک پروسه
   Xray برای هر دسته ۴۰تایی تست می‌شوند؛ یک دور، تایم‌اوت کوتاه.
   **فقط پاس‌شده‌ها منتشر می‌شوند** و نتیجه تست منتشرشده حداکثر ۶ ساعت
   قدیمی است. ریمارک هر کانفیگ با لوکیشنش بازنویسی می‌شود:
   `GozargahAzadi 🇩🇪 DE`
5. **هرگز خالی نمی‌شود** — استخر کانفیگ‌ها در `state.json` نگه داشته
   می‌شود؛ اگر یک اجرا fail شود یا سالم‌ها خیلی کم شوند، خروجی سالم
   قبلی دست‌نخورده می‌ماند و خطا در `health.json` ثبت می‌شود. خروجی
   خالی یا تست‌نشده هیچ‌وقت جای خروجی سالم رو نمی‌گیره.

بودجه Actions: اجرا هر ۳۰ دقیقه و هر اجرا حدود ۱ تا ۲ دقیقه؛ تست‌های
واحد فقط هنگام تغییر کد اجرا می‌شوند و کامیت خروجی فقط وقتی محتوا عوض
شده باشد زده می‌شود، تا سهمیه ماهانه گیت‌هاب تموم نشه.

## ⚠️ محدودیت‌ها (صادقانه)

- **Hysteria2 و TUIC منتشر نمی‌شوند:** چون با Xray قابل تست واقعی
  نیستند و قانون این مخزن این است که کانفیگ تست‌نشده منتشر نشود.
  تعدادشان در `health.json` (`untestable_excluded`) گزارش می‌شود.
- کشور سرور از روی IP تعیین می‌شود؛ برای کانفیگ‌های پشت CDN ممکن است
  کشور لبه CDN باشد، نه سرور واقعی.
- «سالم» یعنی «از رانر گیت‌هاب کار کرد»؛ ممکن است از داخل ایران یا
  اپراتور شما کار نکند.
- کانفیگ‌های عمومی را **ناامن فرض کنید**: اپراتور سرور می‌تواند
  متادیتای اتصال شما را ببیند و کانفیگ هر لحظه ممکن است قطع شود.
  برای کار حساس (بانک، حساب‌های مهم) استفاده نکنید.
- منابع و کانفیگ‌ها متعلق به منتشرکنندگان عمومی آن‌ها هستند؛ این مخزن
  فقط تجمیع و تست می‌کند.

## 🛠️ توسعه

```bash
python3 -m unittest discover -s tests -v   # تست‌ها (فقط stdlib)
python3 -m aggregator.main --out . --sources sources.txt --xray .cache/xray
```

کد اصلی فقط با کتابخانه استاندارد پایتون ۳٫۱۲ نوشته شده؛ باینری
Xray-core در ورک‌فلو با نسخه پین‌شده و بررسی SHA256 دانلود و کش می‌شود.
برای اضافه/حذف منبع، [`sources.txt`](sources.txt) را ویرایش کنید.

## 📄 مجوز

MIT — فایل [LICENSE](LICENSE).

<div align="center">

ساخته‌شده برای اینترنت آزاد 🌍 **GozargahAzadi**

</div>
