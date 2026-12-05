# پیشرفتِ مستندسازیِ کد (InstAI)

هدف: توسعه‌دهنده‌ای که ابزارِ هوش مصنوعی ندارد بتواند کد را بفهمد و تغییر دهد. شاخهٔ کار: `feat/docsinstai`. **هیچ رفتاری عوض نشده است** و هر فایل با `scripts/check_comments_only.py` ثابت شده فقط کامنت/docstring دارد.

## چه چیزی نوشته شد

| بخش | وضعیت |
|---|---|
| `docs/ARCHITECTURE-fa.md` | انجام شد: معماری، نمودار، جریانِ درخواست و داده، کارهای پس‌زمینه، استقرار، تنظیمات، «اگر X را عوض کنید ⇐ این فایل‌ها» |
| `docs/FILES-fa.md` | انجام شد و خودکار ساخته می‌شود (`python scripts/gen_files_doc.py`؛ `--check` تازه بودنش را می‌سنجد) |
| `README-fa.md` در هر برنامه/پوشهٔ بزرگ | انجام شد (۳۰ پوشه) |
| پایتون: سرِ هر فایل (docstring ماژول) | ۱۰۰٪ (همهٔ فایل‌های `instai/`، `scripts/`، `tests/`، `tests_ui/`) |
| پایتون: docstring هر کلاس/تابع/متد | ۱۰۰٪ به‌جز کلاسِ `Migration` در migrationها (برای migration سرِ فایلِ یک‌خطی کافی است) |
| TypeScript/JS رابط و Remotion: کامنتِ سرِ هر فایل | همهٔ فایل‌های `frontend/src` و `remotion/src` (به‌جز بسته‌های متنِ i18n و فایل‌های نوعِ API که از قبل سرِ فایلِ توضیحی داشتند) |
| TypeScript/JS: کامنتِ توابع و کامپوننت‌ها | **همهٔ توابع** (سطحِ بالا و تودرتو) کامنتِ فارسی دارند (`node scripts/docs_ts.mjs skeleton ...` هیچ تابعِ بی‌کامنتی نشان نمی‌دهد)؛ فقط اعلان‌های «نوع/interface» (که سرِ فایلشان را توضیح می‌دهد) و ثابت‌های دادهٔ ساده (`const TTL = ...`) تک‌به‌تک کامنت ندارند |
| `.bat` / `.ps1` | `.bat`های ریشه و `.ps1` از قبل `REM`/`#` داشتند؛ برای `scripts/run-server.bat` و `run-worker.bat` سرِ فایلِ ASCII افزوده شد (کنسولِ ویندوز فارسی را خراب می‌کند؛ توضیحِ فارسی در `FILES-fa.md`) |

## اثباتِ «فقط کامنت»

- `python scripts/check_comments_only.py --base <rev>`: پایتون با `ast.dump` پس از حذفِ docstringها؛ TS/JS با خروجیِ `esbuild --minify`؛ `.bat` با حذفِ خط‌های `REM` (و فقط ASCII)؛ `.css` و `.ps1` با حذفِ کامنت. فایلِ ناموفق با `--revert` برمی‌گردد.
- نتیجهٔ اجرا روی کلِ تغییر نسبت به `origin/main`: همهٔ فایل‌های کد قبول؛ تنها فایل‌های تازه سندها، `README-fa.md`ها، ابزارهای مستندسازی و آزمونِ آن‌هایند.
- دو ماژول `__doc__` شان را در زمانِ اجرا می‌خوانند (`scripts/gen_cover_fonts.py`، `instai/motion_plan/selftest.py`): docstringِ آن‌ها دست‌نخورده ماند و توضیحِ فارسی با `#` زیرِ آن آمد.
- آزمون‌های خودِ ابزارها: `tests/test_docs_tools.py`.

## ابزارها (در `scripts/`)

| ابزار | کار |
|---|---|
| `docs_tool.py` | `missing` (بی‌مستندها)، `skeleton` (نمای فشرده برای نوشتن)، `keys`، `apply MAP` (درجِ متن‌ها از فایلِ نقشه؛ سرِ ماژولِ دارای docstring را بالای متنِ قدیمی می‌گذارد) |
| `docs_ts.mjs` | همان برای TypeScript/JS با کامپایلرِ TypeScript (`keys`، `skeleton`، `summary`، `apply`) |
| `check_comments_only.py` | اثباتِ فقط‌کامنت (بالا) |
| `gen_files_doc.py` | ساختِ `docs/FILES-fa.md` از «سرِ فایل»ها |

> ابزارها در `scripts/` هستند نه `tools/`: پوشهٔ `tools/` در ریشه مالِ رایانهٔ مالک است (Node قابل‌حمل) و به‌روزرسانیِ خودکار آن را دست نمی‌زند (`self_update.PROTECTED`).

## دورِ سوم (۱۴۰۵/۰۹/۱۴، شاخهٔ `feat/leftovers`، نسخهٔ ۰٫۲۵٫۲)

- بازبینی با `check_comments_only.py`: یک «کامنتِ `//`» که داخلِ JSX (میانِ فرزندانِ `<div>`) نشسته بود (`Workspace.tsx`) به‌جای کامنت **متنِ دیدنیِ صفحه** می‌شد؛ با `{/* … */}` اصلاح شد و هشِ ساختِ UI (`instai/static/app/.build-hash`) به‌روز شد. ابزار این نوع خطا را می‌گیرد (خروجیِ minify فرق می‌کند)؛ اکنون جز فایل‌هایی که عمداً رفتارشان عوض شده (`banner.js`، `settings.py`، `core/insight.py` و آزمون‌ها) همه «فقط کامنت» ثابت می‌شوند.
- `docs/FILES-fa.md` دوباره ساخته شد (فایلِ حذف‌شدهٔ `keepalive-fix.js` برداشته شد؛ `tests/server_mode/banner_harness.js` سرِ فایلِ `/** */` گرفت تا در فهرست بیاید)، `README-fa.md` ریشه افزوده شد.

## نگه‌داشتنِ مستندات

- فایلِ تازه: docstring/کامنتِ فارسیِ سرِ فایل و برای هر تابع؛ سپس `python scripts/gen_files_doc.py`.
- `python scripts/docs_tool.py missing` فهرستِ ناقص‌ها را می‌دهد.
- `docs/FILES-fa.md` را دستی ویرایش نکنید؛ برای فایلِ داده/تولیدشده جدولِ `EXTRA` در `scripts/gen_files_doc.py` را عوض کنید.
- ساختِ UI: `frontend/` و `remotion/src` در هشِ `instai/static/app/.build-hash` هستند؛ بعد از عوض شدنِ این‌ها (حتی فقط کامنت) هش باید به‌روز شود (`tests/test_platform_version.py`)؛ برای تغییرِ فقط‌کامنت ساختِ دوباره لازم نیست و هش را می‌شود از `scripts/build_ui.source_hash()` نوشت.
