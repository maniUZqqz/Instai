# deploy/server — استقرارِ InstAI روی سرور (حالتِ سبک)

این پوشه همه‌چیزِ لازم برای بالا آوردنِ InstAI روی یک سرورِ لینوکسیِ کوچکِ مشترک (بدونِ کارت گرافیک) را دارد. توضیحِ کاملِ فارسی (چه کاری می‌کند، چه چیزی هست و نیست، رمزها، به‌روزرسانی، عیب‌یابی): [`docs/SERVER-LIGHT-fa.md`](../../docs/SERVER-LIGHT-fa.md).

## فایل‌ها

| فایل | کار |
|---|---|
| `instai-server.sh` | نصب/به‌روزرسانی/شروع/توقف/وضعیت؛ هر مرحله پیش از انجام می‌بیند چه چیزی از قبل هست (بی‌خطر برای اجرای دوباره) |
| `instai-domain.sh` | InstAI را روی دامنه یا زیردامنه با گواهیِ واقعیِ https می‌نشاند (`instai-domain.sh instai.example.ir`)؛ همان ورود، نشانیِ قبلی هم کار می‌کند؛ خطا ⇒ همه‌چیز برمی‌گردد؛ `--rollback` دامنه را برمی‌دارد؛ `--refresh` فایلِ nginx همان دامنه را بعد از به‌روزرسانی دوباره می‌نویسد (خودِ `update` صدایش می‌زند) |
| `instai-web.service` | سرورِ وب با سقفِ ۴۰۰ مگابایت حافظه، ۵۰٪ پردازنده، `Nice=10` و کاربرِ جدا |
| `instai-worker.service` | (۰٫۴۰) کارگرِ «سایتِ وصل‌شده»: فقط وقتی `/etc/instai/remote.env` هست اجرا می‌شود (`instai-server.sh connect`)؛ کارهای سنگین را به سیستمِ پردازش می‌دهد و فقط چیدنِ نهاییِ فیلم را این‌جا انجام می‌دهد؛ سقفِ ۸۵۰ مگابایت |
| `instai-insight-*.service/.timer` | کارهای زمان‌بندی‌شدهٔ nm_insight: هشدار/یادآوری (هر ۵ دقیقه؛ پیش‌فرض خاموش)، تحلیل و پاک‌سازیِ شبانه (۰۳:۲۰)، و (فقط روی سروری که فایلِ GeoIP مشترک ندارد) به‌روزرسانیِ ماهانهٔ پایگاهِ شهر/کشور؛ وقتی `/var/lib/nm-insight-geoip/dbip-city-lite.mmdb` هست یک تایمرِ سرور-سراسری (`nm-insight-geoip.timer`) آن را برای همهٔ پروژه‌ها تازه می‌کند و این دو واحد برداشته می‌شوند |
| `nginx-instai.conf` | الگوی یک vhost روی پورتِ ۸۷۷۰ با https (فقط یک بلوکِ تازه؛ vhostهای دیگر دست نمی‌خورند)؛ `http://` به https برمی‌گردد؛ ورود کارِ خودِ برنامه است (`/login/`) |
| `instai-updating.html` | صفحهٔ «یک دقیقه، در حال به‌روزرسانی هستیم»؛ وقتی سایت دارد دوباره بالا می‌آید nginx آن را به‌جای خطای انگلیسیِ خودش نشان می‌دهد. `instai-server.sh` آن را در `/etc/instai-web/updating/` می‌گذارد |
| `instai-ghosts.sh` | (۰٫۲۵٫۴، دستیِ یک‌باره) پاک‌سازیِ «بازدیدکنندهٔ شبحِ» nm_insight: بدونِ آرگومان فقط گزارش؛ `--apply` اول نسخهٔ sqlite3-backup در `/root/backups/instai_lofix-<تاریخ>/` و سنجشِ آن، بعد حذفِ شبح‌ها با کاربرِ `instai` |
| `instai.env.example` | الگوی `/etc/instai/instai.env`؛ رازی در آن نیست |

## نصبِ اول (با کاربرِ root)

```bash
INSTAI_SRC=/مسیر/کلونِ-git  INSTAI_PUBLIC_HOST=آدرسِ-سرور  bash deploy/server/instai-server.sh install
```

پیش‌نیاز: بستهٔ `nm_insight` (فایلِ wheel؛ مسیرِ پیش‌فرض: تازه‌ترین `/opt/nm-insight/dist/nm_insight-*-py3-none-any.whl` (باید ≥ ۱٫۱٫۱ باشد)، با `NM_INSIGHT_WHEEL` عوض می‌شود)، کمتر از ۱٫۵ گیگابایت جای خالی روی `/opt` نباشد، Python 3 با `venv`، nginxِ aaPanel، و (اختیاری) Redis روی `127.0.0.1:6379`.
رمزهای اولِ دو کاربر (`instai` و `owner`) در پایان در `/root/instai-credentials.txt` (فقط root) نوشته می‌شود؛ هیچ رمزی در git نمی‌رود.

## به‌روزرسانی و توقف

```bash
INSTAI_SRC=/مسیر/کلونِ-git bash deploy/server/instai-server.sh update     # آخرین commit را مستقر می‌کند، migrate می‌زند و ری‌استارت می‌کند
bash deploy/server/instai-server.sh stop                                  # وب و تایمرها خاموش (داده و فایل‌ها می‌مانند)
bash deploy/server/instai-server.sh status
bash deploy/server/instai-server.sh connect --code                         # وصل شدن به سیستمِ پردازش و گرفتنِ کدِ جفت‌سازی (docs/SERVER-LIGHT-fa.md، بخشِ ۲ـب)
bash deploy/server/instai-server.sh disconnect
```
