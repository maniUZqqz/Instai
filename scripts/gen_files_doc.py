"""ساختِ خودکارِ `docs/FILES-fa.md`: فهرستِ همهٔ فایل‌های مخزن، گروه‌بندی‌شده بر پایهٔ پوشه، هر کدام با توضیحِ یک‌دوخطی.

Generates docs/FILES-fa.md from `git ls-files`. The description of a source file is the first paragraph of the Persian text at the top of the file
(the module docstring of a .py file, the first `/** ... */` block of a .ts/.tsx/.mjs file, the REM header of a .bat file); a file that has no Persian
header gets its line from `EXTRA` below (data, licences, generated files, the English-only headers of the i18n packs ...).

    python scripts/gen_files_doc.py            write docs/FILES-fa.md
    python scripts/gen_files_doc.py --check    exit 1 if the file is out of date or some tracked file has no description (nothing is written)
    python scripts/gen_files_doc.py --missing  list the files that still have no Persian description

Run it again after adding or renaming a file (the list is derived, never edited by hand).
"""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "FILES-fa.md")
PERSIAN = re.compile(r"[؀-ۿ]")
NL = chr(10)

# files / folders that are data, generated or third-party: a fixed Persian line (exact path, or a prefix ending in /)
EXTRA: dict[str, str] = {
    "instai/providers/tts/voices/voices.json": "فهرستِ گوینده‌های آمادهٔ فارسی: نام، جنسیت، پروندهٔ نمونه، منبع و مجوزِ هر کدام. موتورِ گفتار (`providers/tts/moss.py`) و انتخابِ صدای شخصیت از همین می‌خوانند.",
    "instai/providers/tts/voices/": "نمونهٔ کوتاهِ صدای یک گویندهٔ آماده؛ موتورِ گفتار لحن و جنسِ صدا را از آن می‌گیرد. منبع و مجوز در `voices.json` همان پوشه.",
    "tests/samples/director_answers.json": "جواب‌های واقعیِ مدلِ متن به کارگردانِ هنری؛ آزمونِ `tests/test_director.py` با همین‌ها اجرا می‌شود تا به کارتِ گرافیک نیاز نباشد.",
    "instai/agents/move_guides/": "راهنمای تنِ یک حرکتِ ورزشی یا کششی (نقشهٔ زاویهٔ دست و پا)؛ مدلِ عکس حالتِ بدن را از روی آن می‌کشد و `production/pose_match.py` نتیجه را با آن می‌سنجد. فهرست در `agents/moves.py`.",
    "instai/core/templates/instai/login.html": "صفحهٔ ورودِ سایت (نامِ کاربری و رمزِ جنگو ادمین).",
    "instai/core/templates/instai/password_box.html": "خانهٔ رمز با دکمهٔ «نشان دادن»؛ در صفحهٔ ورود و تغییرِ رمز به کار می‌رود.",
    "instai/core/templates/instai/password_change.html": "صفحهٔ عوض کردنِ رمزِ خودِ کاربر.",
    "instai/gpu/lipsync_net/latentsync/": "بخشی از شبکهٔ لب‌خوانیِ LatentSync (Apache-2.0، از مخزنِ سازنده؛ منطقش را عوض نکنید). استفاده: `instai/gpu/lipsync_net`.",
    "deploy/server/instai-domain.sh": "دامنهٔ سایت را روی سرور راه می‌اندازد: گواهیِ https، تنظیمِ nginx و برگشت به حالتِ قبل اگر خطایی پیش آمد.",
    "deploy/server/instai-worker.service": "سرویسِ systemd ِ کارگرِ سایت با سقفِ حافظه و پردازنده.",
    "deploy/server/instai-updating.html": "صفحهٔ «یک دقیقه، در حال به‌روزرسانی هستیم»: وقتی سایت دارد دوباره بالا می‌آید nginx همین را نشان می‌دهد و خودش دوباره باز می‌شود.",
    "README.md": "معرفیِ پروژه و راهنمای راه‌اندازی برای مالک (فارسی).",
    "CLAUDE.md": "قاعده‌های کارِ پروژه (برای توسعه‌دهنده): فارسی‌بودنِ گزارش، آزمون با ارائه‌دهندهٔ جعلی، نسخه، صف و GPU.",
    "VERSION": "نسخهٔ برنامه (یک خط). همهٔ .batها، رابط و کارگر از همین می‌خوانند.",
    "CHANGELOG.json": "تغییراتِ هر نسخه به فارسی و انگلیسی (جدیدترین اول)؛ باید با VERSION هم‌خوان باشد.",
    "pytest.ini": "تنظیمِ pytest: ماژولِ settings، مسیرِ آزمون‌ها و علامت‌های gpu/ui/slow.",
    "requirements.txt": "بسته‌های پایتونِ اجرای برنامه.",
    "requirements-dev.txt": "بسته‌های پایتونِ توسعه (آزمون، Playwright).",
    "requirements-test.txt": "بسته‌های پایتونِ آزمون‌ها.",
    ".gitignore": "فایل‌هایی که git نمی‌بیند (data، models، tools، .env، .venv، ...).",
    ".gitattributes": "پایانِ خطِ فایل‌ها (`.bat` همیشه CRLF، `.sh` همیشه LF).",
    ".env.example": "الگوی `.env` (متغیرهای محیطیِ INSTAI_* با توضیح)؛ START.bat از روی آن `.env` می‌سازد.",
    "START.bat": "تنها فایلی که مالک اجرا می‌کند: محیط را بررسی/ترمیم می‌کند، به‌روزرسانی می‌گیرد، سرور و کارگر را راه می‌اندازد و مرورگر را باز می‌کند.",
    "START-WORKER.bat": "راه‌اندازیِ کارگرِ رایانهٔ دوم (PC B): بار اول آدرسِ رایانهٔ اصلی و کدِ جفت‌سازی را می‌پرسد.",
    "STOP.bat": "پنجره‌های سرور و کارگر را می‌بندد (کارهای در حال اجرا بعداً خودکار به صف برمی‌گردند).",
    "Test-GPU.bat": "می‌گوید Ollama و ComfyUI واقعاً از کارت گرافیک استفاده می‌کنند یا نه (حکمِ انگلیسیِ ASCII).",
    "Download-Models.bat": "دانلودِ مدل‌ها و ابزارها با `scripts/download_models.py` (دوبار کلیک).",
    "Autostart-On.bat": "روشن کردنِ راه‌اندازیِ خودکار با ورود به ویندوز (میان‌بر در پوشهٔ Startup).",
    "Autostart-Off.bat": "خاموش کردنِ راه‌اندازیِ خودکار با ورود به ویندوز.",
    "scripts/START-AUTO.bat": "آنچه میان‌بُرِ Startup اجرا می‌کند: START.bat بدونِ باز کردنِ مرورگر و بدونِ منتظر ماندن.",
    "scripts/run-server.bat": "پنجرهٔ سرور: `python -m instai.serve` و راه‌اندازیِ دوباره پس از هر توقف.",
    "scripts/run-worker.bat": "پنجرهٔ کارگر: `manage.py run_worker` و راه‌اندازیِ دوباره پس از هر توقف.",
    "scripts/install-python.ps1": "نصبِ Python 3.12 فقط برای همین کاربر در `tools/python312` (بدونِ مدیر سیستم).",
    "manifests/curated.json": "کتابخانهٔ مدل‌های برگزیده (تولیدشده با `scripts/gen_curated_manifest.py`؛ دست نزنید).",
    "manifests/guard.json": "مانیفستِ نگهبانِ ویدیو (دستِ سوم، بدنِ خراب، چهرهٔ عوض‌شده) و دوربینِ عمق.",
    "manifests/image.json": "مانیفستِ بسته‌های مدلِ تصویر (مسیرِ مقصد، آدرس‌ها، sha256).",
    "manifests/runtime.json": "مانیفستِ زمان‌اجرا: Python و Node قابل‌حمل با sha256.",
    "manifests/tools.json": "مانیفستِ ابزارها (ffmpeg، Piper، Rhubarb، ...).",
    "manifests/video.json": "مانیفستِ بسته‌های مدلِ ویدئو (Wan و مدل‌های انیمه).",
    "manifests/voice.json": "مانیفستِ بسته‌های صدا (MOSS، ACE-Step، Piper، ...).",
    "frontend/index.html": "صفحهٔ HTMLِ ریشهٔ رابط React (Vite).",
    "frontend/package.json": "وابستگی‌ها و اسکریپت‌های npm رابط (dev، build، typecheck).",
    "frontend/package-lock.json": "قفلِ نسخهٔ وابستگی‌های npm رابط (تولیدشده؛ دست نزنید).",
    "frontend/tsconfig.json": "تنظیمِ TypeScript رابط.",
    "frontend/src/styles.css": "سبکِ کلِ رابط: ویژگی‌های منطقی (RTL اول)، رنگ‌ها در متغیرِ CSS و تمِ تیره با همان نام‌ها.",
    "frontend/src/lab/lab.css": "سبکِ صفحه‌های آزمایشگاه تولید (ویژگی‌های منطقی RTL/LTR).",
    "frontend/src/vite-env.d.ts": "اعلانِ نوع‌های `vite/client` برای TypeScript.",
    "frontend/src/ideaTags.ts": "نامِ فارسیِ برچسب‌های بانکِ ایده (باید با `instai/ideabank/tag_names.py` یکی باشد؛ آزمون می‌سنجد).",
    "frontend/src/api/types.ts": "نوع‌های TypeScriptِ پاسخ‌های API (فقط فیلدهایی که رابط می‌خواند).",
    "frontend/src/api/ideaTypes.ts": "نوع‌های API بانکِ ایده.",
    "frontend/src/api/studioTypes.ts": "نوع‌های API استودیو و کتابخانهٔ سبک.",
    "frontend/src/lab/api.ts": "نوع‌های API آزمایشگاه تولید (رایانه‌ها، صداها، ریگ‌ها).",
    "frontend/src/lab/api2.ts": "نوع‌های API آزمایشگاه (دور ۲): مقایسه، بازگرفت، میکس، خودکارسازی، اعلان‌ها.",
    "frontend/src/lab/i18n.ts": "متن‌های آزمایشگاه تولید (فارسی/انگلیسی) به‌همراه نوعِ کلیدها.",
    "frontend/src/lab/i18n2.ts": "متن‌های آزمایشگاه (دور ۲): مقایسه، بازگرفت، میکس، خودکارسازی، اعلان‌ها.",
    "frontend/src/i18n/fa.ts": "دیکشنریِ فارسیِ رابط (پیش‌فرض): هر متنِ دیدنی یک کلید است؛ en.ts همان‌ها را انگلیسی می‌کند.",
    "frontend/src/i18n/en.ts": "دیکشنریِ انگلیسیِ رابط؛ کلیدِ نبود به فارسی برمی‌گردد (`tests/test_i18n.py` سنجش می‌کند).",
    "frontend/src/i18n/packs/": "بستهٔ متن‌های رابط (فارسی/انگلیسی) برای یک بخش؛ هر مقدار یک خط با گیومهٔ تکی (آزمون خط‌به‌خط می‌خواند).",
    "frontend/public/": "فایل‌های ایستای رابط (فونتِ Vazirmatn و مجوزش).",
    "instai/static/app/": "خروجیِ ساخته‌شدهٔ رابط React (commit می‌شود تا رایانهٔ GPUدار به Node نیاز نداشته باشد)؛ با `scripts/build_ui.py` ساخته می‌شود، دست نزنید.",
    "instai/render/fonts/": "فونتِ Vazirmatn (SIL OFL) برای زیرنویس و متنِ روی تصویر؛ نتیجه روی همهٔ رایانه‌ها یکسان است.",
    "instai/covers/fonts/": "فونت‌های سازندهٔ کاور (Lalezar، Sahel) و مجوزشان.",
    "instai/providers/comfy/templates/": "الگوهای گرافِ API ی ComfyUI با نامِ `<گردش‌کار>@<نسخه>.json` (تولیدشده با `scripts/gen_comfy_templates.py`).",
    "remotion/package.json": "وابستگی‌ها و اسکریپت‌های npm پروژهٔ Remotion.",
    "remotion/package-lock.json": "قفلِ نسخهٔ وابستگی‌های Remotion (تولیدشده؛ دست نزنید).",
    "remotion/tsconfig.json": "تنظیمِ TypeScript پروژهٔ Remotion.",
    "remotion/public/": "فایل‌های ایستای Remotion (فونتِ Vazirmatn و مجوزش).",
    "remotion/src/components/ICONS-LICENSE.txt": "مجوزِ آیکون‌های کتابخانهٔ مؤلفه‌ها.",
    "remotion/src/components/adapter.json": "نگاشتِ کلیدهای سازگاری با NMarketing برای مؤلفه‌ها (داده).",
    "remotion/src/components/icons.generated.json": "مسیرِ SVG آیکون‌ها (تولیدشده؛ دست نزنید).",
    "docs/BENCHMARKS.md": "عددهای سنجیده‌شده روی رایانهٔ واقعی (بنچمارک)؛ هیچ عددی ساختگی نیست.",
    "docs/BRIEF.md": "شرحِ کاملِ محصول و مهندسی از مالک (پیش از هر کار بخوانید).",
    "docs/CAPTIONS.md": "کپشنِ کلمه‌به‌کلمه (۰٫۲۱): پریست‌ها، پیش‌نمایشِ واقعی و ناحیهٔ امن.",
    "docs/CHOICE_STORIES.md": "داستان‌های انتخابی: گرافِ پست‌ها، رندر و بستهٔ انتشار.",
    "docs/COEXISTENCE.md": "همزیستیِ InstAI با عاملِ NMarketing روی یک رایانه: درگاه‌ها، یک Ollama و یک ComfyUI، حافظهٔ کارت.",
    "docs/CONSISTENCY.md": "ثباتِ شخصیت: قفلِ هویت و استراتژی‌ها.",
    "docs/COVERS.md": "سازندهٔ کاور (۰٫۱۷).",
    "docs/DECISIONS.md": "تصمیم‌های مهندسی (یک‌خطی، هر کدام با دلیل).",
    "docs/DELIVERY.md": "تحویل (۰٫۱۶): بلندی صدا، کنترلِ صدا، ۹ شبکه و بسته.",
    "docs/IDEA_BANK.md": "بانکِ ایده (۰٫۷).",
    "docs/MINISERIES.md": "حالتِ کانالِ مینی‌سریال.",
    "docs/MOTION.md": "موشن‌گرافیک و موتورِ برنامهٔ صحنه.",
    "docs/PLATFORM_AUDIT_fa.md": "بازرسیِ پلتفرم (فارسی).",
    "docs/PLATFORM_PROGRESS_fa.md": "پیشرفتِ کارِ پلتفرم (فارسی).",
    "docs/STUDIO_PIPELINE.md": "خطِ استودیو: اتاقِ توسعه، پیش‌تولید و «نردبانِ» مرحله‌ها.",
    "docs/STYLE_LIBRARY.md": "کتابخانهٔ سبک و تم.",
    "docs/ARCHITECTURE-fa.md": "معماریِ کامل برای توسعه‌دهنده: نمودار، جریان‌ها، تنظیمات، استقرار و «اگر X را عوض کنید ⇐ این فایل‌ها».",
    "docs/DOCS-PROGRESS.md": "پیشرفتِ مستندسازیِ کد، اثباتِ «فقط کامنت» و راهِ نگه‌داشتنِ مستندات.",
    "docs/selftests/": "شرحِ بررسی‌های خودآزمونِ رایانه (هر فایل یک گروهِ بررسی با معیارِ قبولی).",
    "deploy/server/instai-ghosts.sh": "پاک‌سازیِ دستیِ «بازدیدکنندهٔ شبح» nm_insight (۰٫۲۵٫۴): بدونِ آرگومان فقط گزارش؛ --apply اول نسخهٔ sqlite3-backup در /root/backups می‌گیرد و می‌سنجد، بعد با کاربرِ instai حذف می‌کند.",
    "deploy/server/instai-server.sh": "نصب و به‌روزرسانیِ InstAI روی سرورِ لینوکسیِ مشترک (حالتِ سبک): کاربر، محیط مجازی، systemd، nginx با رمز، فایلِ رمزها؛ یک اسکریپتِ تکرارپذیر (install/update/start/stop/status).",
    "deploy/server/instai-web.service": "واحدِ systemd سرورِ وب (حالتِ سبک) با سقفِ حافظه و پردازنده و کاربرِ جدا.",
    "deploy/server/instai-insight-minutely.service": "کارِ systemd: هشدارها و یادآوری‌های nm_insight (هر دو تا مالک روشن نکند خاموش‌اند).",
    "deploy/server/instai-insight-minutely.timer": "تایمرِ systemd: اجرای کارِ هشدار/یادآوری هر ۵ دقیقه.",
    "deploy/server/instai-insight-nightly.service": "کارِ systemd: تحلیلِ رفتارِ شبانه و پاک‌سازیِ دادهٔ قدیمیِ nm_insight.",
    "deploy/server/instai-insight-nightly.timer": "تایمرِ systemd: هر شب ساعت ۰۳:۲۰.",
    "deploy/server/instai-insight-geoip.service": "کارِ systemd: به‌روزرسانیِ پایگاهِ شهر/کشورِ آی‌پی (DB-IP، حدود ۱۲۰ مگابایت).",
    "deploy/server/instai-insight-geoip.timer": "تایمرِ systemd: ماهی یک بار.",
    "deploy/server/nginx-instai.conf": "الگوی vhostِ nginx برای InstAI: https روی پورتِ جدا با ورودِ رمزدار؛ فقط همین یک بلوک اضافه می‌شود.",
    "deploy/server/instai.env.example": "الگوی `/etc/instai/instai.env` (متغیرهای محیطیِ سرور؛ راز در آن نیست، اسکریپتِ نصب کلیدِ تازه می‌سازد).",
    "docs/MODELS.md": "جدولِ مدل‌ها و مجوزها (تولیدشده از `instai/core/licences.py` با `scripts/gen_docs.py`؛ دست نزنید).",
}

# Persian lines for source files whose own header is English only (written once; the header in the file itself is the English original)
EXTRA_SRC: dict[str, str] = {
    "remotion/render.mjs": "رندرِ خط‌فرمانِ یک ترکیب Remotion به ویدئو یا تصویر (کارِ `remotion.render` آن را با `job.json` اجرا می‌کند؛ رویدادها خط‌هایی با پیشوندِ `INSTAI_REMOTION `).",
    "remotion/src/catalog.ts": "فهرستِ ترکیب‌ها: هم رندر (Root.tsx) و هم پیش‌نمایشِ صفحه از همین می‌خوانند تا هرگز ناسازگار نشوند.",
    "remotion/src/components/anim.ts": "انیمیشنِ ورود/خروج/گذار/دوربین به‌صورتِ CSS برای مؤلفه‌ها (برگرفته از NMarketing).",
    "remotion/src/components/comp-data.tsx": "کتابخانهٔ مؤلفه‌ها، بخشِ ۱: قطعه‌های دادهٔ نموداری (نمودارِ میله‌ای/خطی، دونات، شمارنده‌ها، قبل/بعد، شمارشِ معکوس).",
    "remotion/src/components/comp-text.tsx": "کتابخانهٔ مؤلفه‌ها، بخشِ ۲: قطعه‌های متن و چیدمان (عنوانِ متحرک، نوارِ نام، چک‌لیست، مراحل، کپشن، استیکر، کارتِ پایان).",
    "remotion/src/components/ctx.tsx": "زمینه‌ای که هر مؤلفه می‌خواند: رنگ‌ها، حرکت، متن، ناحیهٔ امن و توکن‌های خودِ صحنه (از کیتِ سبک ساخته می‌شود).",
    "remotion/src/components/defs.ts": "کتابخانهٔ مؤلفه‌ها آن‌گونه که صفحهٔ InstAI می‌بیند (نام دو زبانه، فیلدها، نمونه، مدتِ معمول)؛ باید با `instai/motion_plan/components.py` یکی باشد.",
    "remotion/src/components/fit.tsx": "برازشِ خودکارِ متن با اندازه‌گیریِ فونتِ واقعی (شکستنِ خط و کوچک‌کردن تا جا شود).",
    "remotion/src/components/parts.tsx": "اجزای مشترکِ کتابخانه: صحنهٔ ناحیهٔ امن، عنصرِ ورودی، خط، نشان، آیکون و ...",
    "remotion/src/components/presets.ts": "کتابخانهٔ پریستِ آسانی و فنر: مدل فقط نامِ پریست را انتخاب می‌کند.",
    "remotion/src/components/qa.tsx": "پروبِ QA: در رندرِ QA هندسهٔ هر عنصر را گزارش می‌دهد تا بازرسیِ سرور اندازه بگیرد.",
    "remotion/src/components/registry.ts": "ثبتِ مؤلفه‌ها: شناسهٔ صحنه ⇐ کامپوننتِ React (آزمون با `components.py` مقایسه می‌کند).",
    "remotion/src/components/ScenePlan.tsx": "ترکیبی که یک «برنامهٔ صحنه» (JSON) را پخش می‌کند؛ زیرِ همه یک پس‌زمینهٔ سبک می‌ماند.",
    "remotion/src/components/scenes.tsx": "قالب‌های پایهٔ صحنه: کارتِ قسمت، فهرستِ نکته‌ها، نقل‌قول، عددِ بزرگ، نشانِ سریال.",
    "remotion/src/components/text.tsx": "اجزای متن (T، Card، سایه، ارقام) برگرفته از NMarketing.",
    "remotion/src/components/timeline.ts": "خطِ زمانیِ برنامه: فریمِ هر صحنه، هم‌پوشانیِ گذارها و مجموع.",
    "remotion/src/components/types.ts": "نوع‌های موتورِ برنامهٔ صحنه (مؤلفه، صحنه، رویه، نشانه ...).",
    "remotion/src/components/util.ts": "کمک‌های رنگ، رقم و عدد برای مؤلفه‌ها.",
    "remotion/src/compositions/Explainer.tsx": "ترکیبِ «ویدئوی توضیحیِ مرحله‌به‌مرحله»: موضوع، کارتِ هر مرحله، نوارِ پیشرفت و پایان.",
    "remotion/src/compositions/KineticText.tsx": "ترکیبِ «متن متحرک»: متن چند کلمه‌چند کلمه با تأکید.",
    "remotion/src/compositions/LowerThird.tsx": "ترکیبِ «نوارِ معرفی»: نام و سمتِ یک نفر.",
    "remotion/src/compositions/TitleCard.tsx": "ترکیبِ «تیتر»: کیکر، عنوان، خط و زیرعنوان با حرکتِ سبک.",
    "remotion/src/kit/motion.ts": "شخصیتِ حرکتیِ هر سبکِ انیمیشنِ InstAI (ده رویکرد) که همهٔ ترکیب‌ها از آن استفاده می‌کنند.",
    "remotion/src/kit/theme.ts": "«کیتِ سبک»: آنچه ترکیب‌ها از یک سبک و تم می‌دانند (پالت، تایپوگرافی، حرکت) و ابزارهای رنگِ خوانا.",
}

# توضیحِ فایل‌های ساخته‌شدهٔ UI (`instai/static/app/**`): نامِ فایل‌های `assets/` شاملِ هشِ محتواست و در هر ساخت عوض می‌شود، پس با الگو (regex) می‌آید
APP_BUILD: list[tuple[str, str]] = [
    (r"^instai/static/app/\.build-hash$", "هشِ SHA-256 منبعِ رابط (`frontend/` و `remotion/src`) در لحظهٔ آخرین ساخت؛ `scripts/build_ui.py` با آن می‌فهمد منبع عوض شده یا نه و `tests/test_platform_version.py` تازه‌بودنش را می‌سنجد."),
    (r"^instai/static/app/index\.html$", "صفحهٔ HTMLِ ساخته‌شدهٔ رابط: به بستهٔ جاوااسکریپت و CSS لینک می‌دهد؛ سرور آن را برای هر آدرسِ صفحه‌های رابط برمی‌گرداند."),
    (r"^instai/static/app/assets/RemotionPage-.*\.js$", "تکهٔ جاوااسکریپتِ صفحهٔ پیش‌نمایشِ Remotion که فقط با رفتن به همان صفحه بار می‌شود (جدا از بستهٔ اصلی)؛ نامش هشِ محتوا دارد."),
    (r"^instai/static/app/assets/index-.*\.js$", "بستهٔ اصلیِ جاوااسکریپتِ رابط (کدِ همهٔ صفحه‌ها، ساخته‌شده از `frontend/src`)؛ نامش هشِ محتوا دارد و در هر ساخت عوض می‌شود."),
    (r"^instai/static/app/assets/index-.*\.css$", "سبکِ ساخته‌شدهٔ رابط (از `frontend/src/styles.css` و `frontend/src/lab/lab.css`)؛ نامش هشِ محتوا دارد."),
    (r"^instai/static/app/fonts/Vazirmatn-Regular\.woff2$", "فونتِ فارسیِ Vazirmatn، وزنِ معمولی (مجوزِ SIL OFL)."),
    (r"^instai/static/app/fonts/Vazirmatn-Bold\.woff2$", "فونتِ فارسیِ Vazirmatn، وزنِ ضخیم (مجوزِ SIL OFL)."),
    (r"^instai/static/app/fonts/OFL\.txt$", "متنِ مجوزِ SIL Open Font License فونتِ Vazirmatn."),
]

# one-line description for a directory (shown under its heading)
FOLDER_NOTE: dict[str, str] = {
    "": "فایل‌های ریشه: ورودیِ اجرا (.bat)، تنظیم، سندها.",
    "instai": "برنامهٔ Django: تنظیمات، مسیریابی، سرورِ محلی، دروازهٔ LAN و نسخه.",
    "instai/static/app": "خروجیِ ساخته‌شدهٔ رابط React (commit می‌شود تا رایانهٔ GPUدار به Node نیاز نداشته باشد)؛ دست نزنید.",
    "instai/core": "زیرساخت: خطای یکسان، تنظیماتِ رابط، کشفِ سخت‌افزار و مدل‌ها، بنچمارک، لاگ، حالتِ سبکِ سرور و اتصال به کنترل بازدید.",
    "instai/jobs": "صفِ کارِ بادوام، کارگر، handlerها و پشتیبانیِ رایانهٔ دوم.",
    "instai/gpu": "داورِ GPU، مسیردهیِ کار به این رایانه/رایانهٔ دوم، اجراکننده‌ها، همزیستی و Ollama.",
    "instai/providers": "آداپتورها: متن (Ollama، OpenAI‌سازگار، جعلی)، ComfyUI و صدا.",
    "instai/agents": "نقش‌های عاملِ LLM با خروجیِ JSON اعتبارسنجی‌شده.",
    "instai/pages": "صفحهٔ محتوایی، پروفایل‌ها، فرمت‌ها و شخصیت‌ها.",
    "instai/styles": "کتابخانهٔ سبک و تم.",
    "instai/ideabank": "بانکِ ایده (داخلی + مالک).",
    "instai/story": "سریال، قسمت، فیلم‌نامه، استوری‌بورد و ماشینِ وضعیتِ قسمت.",
    "instai/studio": "اتاقِ توسعه، پیش‌تولید و نردبانِ مرحله‌ها.",
    "instai/identity": "هویتِ شخصیت و ثبات.",
    "instai/choice": "داستان‌های انتخابی.",
    "instai/channel": "حالتِ کانالِ مینی‌سریال.",
    "instai/production": "خطِ تولیدِ قسمت، شات‌های قهرمان، میکس، ریگ، خودکارسازی.",
    "instai/render": "ساختِ فایل: مونتاژ، دوربین، کپشن، عروسک، آدمک چوبی، کیفیت.",
    "instai/covers": "سازندهٔ کاور.",
    "instai/motion_plan": "موتورِ برنامهٔ صحنه برای موشن‌گرافیک.",
    "instai/remotion": "ویدئو با کد: کیت، زنجیرهٔ ابزار و API.",
    "instai/publishing": "مرکزِ انتشار و بستهٔ تحویل.",
    "instai/assets": "ثبتِ فایل‌ها با منشأ.",
    "instai/ops": "نسخه، به‌روزرسانی، صف و گزارش، دانلودها، خودآزمون.",
    "instai/remote": "عاملِ رایانهٔ دوم.",
    "instai/voice_servers": "سرورهای صدای محلی.",
    "frontend": "منبعِ رابط React/TypeScript/Vite.",
    "remotion": "پروژهٔ Remotion (ویدئو با کد).",
    "scripts": "اسکریپت‌های راه‌اندازی و نگهداری و ابزارهای مستندسازی.",
    "manifests": "مانیفستِ بسته‌های مدل و ابزار.",
    "tests": "آزمون‌های pytest (بدونِ GPU).",
    "tests_ui": "آزمون‌های مرورگریِ Playwright.",
    "deploy/server": "استقرارِ InstAI روی سرورِ لینوکسیِ کوچک (حالتِ سبک): اسکریپتِ نصب، واحدهای systemd، vhostِ nginx.",
    "tests/server_mode": "آزمون‌های «حالتِ سرور» (سبک + کنترل بازدید)؛ فقط با دو کلیدِ INSTAI_LIGHT_MODE و INSTAI_INSIGHT جمع می‌شوند.",
    "docs": "سندها.",
}

TOP_ORDER = ["", "instai", "scripts", "frontend", "remotion", "manifests", "docs", "deploy", "tests", "tests_ui"]


def tracked() -> list[str]:
    """همهٔ فایل‌های ردیابی‌شده (نسبی، با اسلشِ رو به جلو).

    All tracked files (relative, forward slashes)."""
    out = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf-8").split(chr(0))
    return [f for f in out if f]


def first_paragraph(text: str) -> str:
    """بندِ اولِ یک متن در یک خط، بریده در حدودِ ۲۴۰ نویسه (در پایانِ جمله اگر شد).

    The first paragraph of a text, on one line, cut at about 240 characters (at a sentence end if possible)."""
    para = re.split(r"\n\s*\n", text.strip(), maxsplit=1)[0]
    one = re.sub(r"\s+", " ", para).strip()
    if len(one) <= 240:
        return one
    cut = one[:240]
    k = max(cut.rfind(". "), cut.rfind("؛ "), cut.rfind("؟ "))
    return (cut[: k + 1] if k > 120 else cut.rsplit(" ", 1)[0] + " …")


def py_header(path: str) -> str:
    """docstringِ ماژولِ یک فایلِ پایتون (بندِ اولِ فارسی)، یا «».

    The module docstring of a Python file (Persian first paragraph), or ''."""
    try:
        tree = ast.parse(open(os.path.join(ROOT, path), encoding="utf-8").read())
    except (SyntaxError, UnicodeDecodeError, OSError):
        return ""
    doc = ast.get_docstring(tree) or ""
    if not PERSIAN.search(doc):
        # a frozen module keeps its English docstring and carries the Persian text in # comments right below it
        src = open(os.path.join(ROOT, path), encoding="utf-8").read().split(NL)
        comment = " ".join(l.lstrip("# ").strip() for l in src[:60] if l.startswith("#") and PERSIAN.search(l))
        return first_paragraph(comment) if comment else ""
    return first_paragraph(doc)


def ts_header(path: str) -> str:
    """اولین بلوکِ فارسیِ `/** ... */` (یا خط‌های `//`) سرِ یک فایلِ TS/JS، یا «».

    The first Persian `/** ... */` block (or `//` lines) at the top of a TS/JS file, or ''."""
    text = open(os.path.join(ROOT, path), encoding="utf-8").read()
    m = re.match(r"\s*(?:#![^\n]*\n)?\s*/\*\*(.*?)\*/", text, re.S)
    if m:
        body = NL.join(re.sub(r"^\s*\* ?", "", l) for l in m.group(1).split(NL))
        if PERSIAN.search(body):
            return first_paragraph(body)
    return ""


def bat_header(path: str) -> str:
    """سرایندِ REMِ فایلِ .bat (انگلیسی) فارسی نیست؛ با `EXTRA` اداره می‌شود و «» برمی‌گرداند.

    The REM header of a .bat file (English) is not Persian: handled by EXTRA; returns ''."""
    return ""


def md_title(path: str) -> str:
    """اولین تیترِ `# ` یک فایلِ Markdown.

    The first `# ` heading of a Markdown file."""
    for line in open(os.path.join(ROOT, path), encoding="utf-8").read().split(NL)[:15]:
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def describe(path: str) -> str:
    """توضیحِ فارسیِ یک فایل («» اگر ندارد).

    The Persian description of one file ('' if it has none)."""
    for pat, txt in APP_BUILD:
        if re.match(pat, path):
            return txt
    if path in EXTRA:
        return EXTRA[path]
    for pre, txt in EXTRA.items():
        if pre.endswith("/") and path.startswith(pre):
            return txt
    ext = os.path.splitext(path)[1].lower()
    if ext == ".py":
        d = py_header(path)
        if d:
            return d
    if ext in (".ts", ".tsx", ".mjs", ".js"):
        d = ts_header(path) or EXTRA_SRC.get(path, "")
        if d:
            return d
    if path in EXTRA_SRC:
        return EXTRA_SRC[path]
    if ext == ".md":
        t = md_title(path)
        return ("سند: " + t) if t else ""
    if ext in (".ttf", ".woff2"):
        return "فونت (Vazirmatn و مانند آن) با مجوزِ SIL OFL."
    if ext in (".txt",) and "LICENSE" in path.upper() or path.endswith("OFL.txt"):
        return "متنِ مجوزِ فونت/آیکون."
    return ""


def folder_of(path: str) -> str:
    """پوشه‌ای که یک فایل زیرش فهرست می‌شود.

    The folder a file is listed under: two levels deep for instai/..., else its own directory (the root for top-level files)."""
    parts = path.split("/")
    if len(parts) == 1:
        return ""
    if path.startswith("instai/static/app/"):
        return "instai/static/app"
    if parts[0] == "instai" and len(parts) > 2:
        return "/".join(parts[:2])
    if parts[0] in ("frontend", "remotion") and len(parts) > 2:
        return "/".join(parts[:3]) if parts[1] in ("src", "public") and len(parts) > 3 else "/".join(parts[:2])
    return "/".join(parts[:-1]) if parts[0] in ("docs", "manifests", "scripts", "tests", "tests_ui", "deploy") and len(parts) > 2 else parts[0]


def build() -> tuple[str, list[str]]:
    """متنِ FILES-fa.md و فهرستِ فایل‌های بدونِ توضیح.

    The text of FILES-fa.md and the list of files that have no description."""
    files = [f for f in tracked() if f != "docs/FILES-fa.md"]
    groups: dict[str, list[str]] = {}
    for f in sorted(files):
        groups.setdefault(folder_of(f), []).append(f)
    missing: list[str] = []
    lines = [
        "# فهرستِ فایل‌های InstAI",
        "",
        "این فایل خودکار ساخته می‌شود (`python scripts/gen_files_doc.py`)؛ دستی ویرایشش نکنید. توضیحِ هر فایل از «سرِ فایل» (docstring/کامنتِ فارسی) می‌آید و برای داده و فایل‌های تولیدشده از جدولِ `EXTRA` ِ همان اسکریپت.",
        "معماری و جریان‌ها: [`ARCHITECTURE-fa.md`](ARCHITECTURE-fa.md). پیشرفتِ مستندسازی: [`DOCS-PROGRESS.md`](DOCS-PROGRESS.md).",
        "",
        "خروجیِ ساخته‌شدهٔ رابط (`instai/static/app/**`) هم در فهرست آمده است؛ آن‌ها تولیدشده‌اند و دست نمی‌خورند (نامِ فایل‌های `assets/` در هر ساخت عوض می‌شود: بعد از ساختِ تازه دوباره `python scripts/gen_files_doc.py` را بزنید).",
        "",
    ]
    def order(k: str) -> tuple:
        """کلیدِ مرتب‌سازیِ مسیرِ یک فایل در سند: اول ترتیبِ پوشه‌های بالاترین سطح (`TOP_ORDER`؛ ناشناخته‌ها آخر)، بعد خودِ مسیر."""
        top = k.split("/")[0]
        return (TOP_ORDER.index(top) if top in TOP_ORDER else 99, k)
    for folder in sorted(groups, key=order):
        title = folder or "ریشهٔ مخزن"
        lines += ["", f"## `{title}/`" if folder else f"## {title}", ""]
        note = FOLDER_NOTE.get(folder)
        if note:
            lines += [f"_{note}_", ""]
        for f in groups[folder]:
            d = describe(f)
            if not d:
                missing.append(f)
                d = "(بدونِ توضیح)"
            lines.append(f"- `{f}` — {d}")
    return NL.join(lines) + NL, missing


def main() -> int:
    """FILES-fa.md را می‌نویسد یا بررسی می‌کند.

    Write or check docs/FILES-fa.md."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    text, missing = build()
    if "--missing" in sys.argv:
        print(NL.join(missing) or "every file has a description")
        return 1 if missing else 0
    if "--check" in sys.argv:
        old = open(OUT, encoding="utf-8").read() if os.path.isfile(OUT) else ""
        bad = old != text or missing
        print("FILES-fa.md is out of date" if old != text else "FILES-fa.md is up to date", f"; {len(missing)} files without a description" if missing else "")
        return 1 if bad else 0
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"wrote {OUT}: {text.count(NL)} lines, {len(missing)} files without a description")
    return 0


if __name__ == "__main__":
    sys.exit(main())
