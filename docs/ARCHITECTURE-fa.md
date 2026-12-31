# معماری InstAI (راهنمای توسعه‌دهنده)

این سند برای کسی است که می‌خواهد بدونِ هیچ ابزارِ هوش مصنوعی روی InstAI کار کند. نام‌های فنی (پوشه، تابع، متغیر) به انگلیسی مانده‌اند.
فهرستِ تک‌تکِ فایل‌ها در [`FILES-fa.md`](FILES-fa.md) است؛ هر برنامه/پوشهٔ بزرگ هم یک `README-fa.md` کوتاه دارد؛ و در خودِ هر فایل بالای فایل و بالای هر تابع توضیحِ فارسی هست.
پیشرفتِ مستندسازی: [`DOCS-PROGRESS.md`](DOCS-PROGRESS.md).

## ۱. InstAI چیست

یک برنامهٔ **محلی و تک‌کاربره** برای ساختِ **سریال‌های ویدئوییِ انیمیشنی برای یک صفحهٔ محتوایی** (اول اینستاگرام): استراتژی، سریال، قسمت، فیلم‌نامه و استوری‌بورد را با LLM می‌نویسد،
قسمت‌های ۹:۱۶ را می‌سازد (تصویر + حرکتِ دوربینِ ۲٫۵بعدی + روایتِ فارسی + زیرنویسِ فارسی؛ ویدئوی Wan، عروسکِ دوبعدی و همگام‌سازیِ لب)، همه‌چیز را برای تأییدِ مالک نشان می‌دهد و در پایان
یک بستهٔ تحویل برای **بارگذاریِ دستی** می‌دهد. چیزی خودکار منتشر نمی‌شود (`publishing/adapters.can_auto_publish`). روی رایانهٔ GPUدارِ مالک اجرا می‌شود (تنها استثنا: «حالتِ سبکِ سرور» برای دیدنِ داده‌ها و آمارِ بازدید روی یک سرورِ کوچکِ بدونِ GPU؛ بخشِ ۱۰ـب).
محصولی جداست از NMarketing (مخزن Qasem): هیچ‌وقت آن را import یا تغییر نمی‌دهیم؛ کدِ برگرفته با یک خط `Adapted from Qasem: <path>` علامت خورده است.

اصل‌های ثابت: (۱) همه‌چیز با ارائه‌دهندهٔ جعلی (fake) و بدونِ GPU قابلِ آزمون است؛ (۲) هر متنِ رابط هم فارسی و هم انگلیسی دارد؛ (۳) انتظار شکست نیست (کار به صف برمی‌گردد)؛
(۴) فایلِ کاربر هرگز پاک نمی‌شود، کنار گذاشته می‌شود؛ (۵) هیچ کلیدی در کد یا لاگ نیست (`.env`).

## ۲. تصویرِ کلی

```
 مرورگر (React/Vite، frontend/ ⇒ ساخته‌شده در instai/static/app)
      │  fetch /api/...  (JSON)           فایل‌های ساخته‌شده: /media/...
      ▼
 ┌───────────────────────────── سرورِ Django + DRF (waitress، python -m instai.serve) ─────────────────────────────┐
 │ instai/urls.py ─▶ instai/api.py ─▶ هر برنامه: api.py  (نمایش‌ها = فقط اعتبارسنجی)                                │
 │        │                                   │                                                                     │
 │        ▼                                   ▼                                                                     │
 │   services.py (تنها جای نوشتن در دیتابیس)  agents/ (نقش‌های LLM با خروجیِ JSON اعتبارسنجی‌شده)                    │
 └────────┬────────────────────────────────────┬───────────────────────────────────────────────────────────────────┘
          ▼                                    ▼ enqueue(kind, payload)
   data/db.sqlite3 (WAL)  ◀───────────  صفِ کارِ بادوام: Job (instai/jobs/queue.py)
          ▲                                    │ claim (برداشتنِ اتمیک) + اجاره + ضربان
          │                                    ▼
          │                        کارگر (python manage.py run_worker) ── WorkerRunner: خط‌های cpu/net و یک خطِ gpu
          │                                    │  handlerِ نوعِ کار (instai/jobs/handlers/*)
          │                                    ▼
          │                  GPU: gpu/arbiter (یک کارِ سنگین در لحظه) ─ gpu/compute.run_task ──┬─▶ همین رایانه: ComfyUI، Ollama، صدا، ffmpeg
          └───────────────────────────────────────────────────────────────────────────────────┴─▶ رایانهٔ دوم PC B (remote/agent.py ⇄ /api/worker/*)
```

سه پردازشِ جدا روی رایانهٔ مالک: **سرور** (API و رابط)، **کارگر** (کارهای سنگین) و سرویس‌های بیرونی (Ollama، ComfyUI، سرورهای صدا) که یا مالک روشن کرده یا InstAI در لحظهٔ نیاز روشن می‌کند.
`START.bat` سرور و کارگر را هر دو بالا می‌آورد (هر کدام اگر بمیرد خودش دوباره بالا می‌آید: `scripts/run-server.bat`، `scripts/run-worker.bat`).

## ۳. پوشه‌های سطحِ بالا

| پوشه / فایل | چیست |
|---|---|
| `instai/` | کدِ Django (برنامه‌ها، پایین‌تر) |
| `frontend/` | منبعِ React + TypeScript + Vite؛ خروجیِ ساخت در `instai/static/app` (در git هست تا رایانهٔ GPUدار به Node نیاز نداشته باشد) |
| `remotion/` | پروژهٔ «ویدئو با کد» (ترکیب‌ها و کتابخانهٔ مؤلفه‌های صحنه)؛ بخشی از آن در پیش‌نمایشِ زندهٔ فرانت هم کامپایل می‌شود |
| `scripts/` | اسکریپت‌های راه‌اندازی و نگهداری (نصب، به‌روزرسانی خودکار، دانلودِ مدل، ساخت UI، ابزارهای مستندسازی) و `.bat`های کمکی |
| `manifests/` | فهرستِ بسته‌های مدل و ابزار (`curated.json` تولیدشده است: `scripts/gen_curated_manifest.py`) |
| `tests/` | آزمون‌های pytest (ارائه‌دهندهٔ جعلی، بدونِ GPU) |
| `tests_ui/` | آزمون‌های Playwright روی صفحه‌های اصلی |
| `deploy/server/` | استقرارِ «حالتِ سبکِ سرور» روی یک سرورِ لینوکسیِ مشترک: اسکریپتِ نصب، واحدهای systemd، vhostِ nginx، الگوی env (بخش ۱۰ـب) |
| `docs/` | سندها: `BRIEF.md` (کارفرما)، `DECISIONS.md` (تصمیم‌ها)، `STUDIO_PIPELINE.md`، `MODELS.md` (تولیدشده از `core/licences.py`) و همین مستندات |
| `START.bat`، `START-WORKER.bat`، `STOP.bat`، `Test-GPU.bat`، `Download-Models.bat`، `Autostart-On/Off.bat` | تنها فایل‌هایی که مالک اجرا می‌کند (دوبار کلیک) |
| `VERSION`، `CHANGELOG.json` | نسخه (یک خط) و تغییراتِ هر نسخه به فارسی و انگلیسی |
| `data/` (در git نیست) | دیتابیس، رسانه، لاگ، گزارش‌ها: بخش ۹ |

### برنامه‌های Django (`instai/`)

| برنامه | نقش |
|---|---|
| `core` | زیرساخت: خطای یکسان، تنظیمات رابط، کشفِ سخت‌افزار/مدل‌ها، بنچمارک، لاگ بی‌راز؛ `lightmode.py` (حالتِ سبکِ سرور) و `insight.py` (اتصال به «کنترل بازدید و بازخورد مارکتینگ») |
| `jobs` | صفِ کارِ بادوام، کارگر، handlerها، رایانهٔ دوم (جفت‌سازی و API کارگر)، توضیحِ فارسیِ هر کار |
| `gpu` | داورِ GPU، مسیردهیِ کار به این رایانه/رایانهٔ دوم، اجراکننده‌ها، همزیستی با NMarketing، تنظیمِ Ollama |
| `providers` | آداپتورها: Ollama، OpenAI‌سازگار، جعلی؛ ComfyUI (client، launcher، workflows)؛ صدا (TTS، افکت، موسیقی) |
| `agents` | نقش‌های LLM (استراتژیست، فیلم‌نامه‌نویس، استوری‌بوردر، ...) با `call_json` که JSON را اعتبارسنجی/تعمیر/تکرار می‌کند؛ انتخابِ مدلِ متن برای هر صفحه |
| `pages` | صفحهٔ محتوایی (`ContentPage`)، پروفایل‌ها، قالب‌ها (`formats`)، شخصیت‌ها |
| `styles` | کتابخانهٔ سبک و تم (ساخته‌شده‌ها در کد + کاربر در دیتابیس)، نمونه‌تصویر |
| `ideabank` | بانکِ ایده (داخلی + مالک)، جست‌وجو، «از این ایده پروژه شروع کن» |
| `story` | سریال، قسمت، فیلم‌نامه، استوری‌بورد، نماها، ماشینِ وضعیتِ قسمت (`states.py`)، برآوردِ هزینه، پیوستگی |
| `studio` | «اتاقِ توسعه» و پیش‌تولید: قالب‌ها، تخته‌ها، پژوهش، بایبل، برگه‌های طراحی، انیماتیک، «نردبان» مرحله‌ها (ladder) و دروازه‌های تأیید |
| `identity` | هویتِ شخصیت (ثابت ماندن در همهٔ تصویرها): قفل، استراتژی‌های ثبات، شخصیت‌های چوبی، بررسیِ ثبات |
| `choice` | داستان‌های انتخابی (گراف شاخه‌ای، رندرِ پست‌ها، بستهٔ انتشار) |
| `channel` | حالتِ «کانالِ مینی‌سریال» (فصل، بازیگرانِ ثابت، قلاب و کلیف‌هنگر، زمان‌بندیِ ارسال) |
| `voicetone` | لحن و احساسِ صدا (۰٫۲۶؛ ۰٫۲۷: ۱۵ حالت، لحن‌های آمادهٔ هم‌نام با NMarketing): فهرستِ حالت‌ها، ادغامِ لایه‌ها (کانال ⇐ شخصیت ⇐ خطِ فیلم‌نامه ⇐ نما)، تقسیمِ کار میانِ موتورِ گفتار و پس‌پردازش، ساختنِ یک خط با لحن، API؛ پکیجِ ساده (بدونِ مدل) |
| `chanid` | هویتِ کانال (۰٫۲۶؛ ۰٫۳۰: تطبیقِ واژهٔ کامل با پسوندِ صرفی، اصلاحِ «بازنویسیِ کپشن به سمتِ ستون‌ها»، اعتبارسنجیِ سبک): دادهٔ نسخه‌دار، متنِ پرامپتِ همهٔ تولیدکننده‌ها، جادوگر از دادهٔ موجود، محافظِ انحراف با اصلاحِ یک‌کلیکی، نمرهٔ ثبات، فهرستِ صادقانهٔ الگوریتم |
| `production` | خطِ تولیدِ قسمت (`pipeline.py`): کیفریم، گفتار، کلیپ، مونتاژ؛ قهرمان‌شات‌ها، LoRA، بازگرفت، میکس صدا، ریگ، خودکارسازی و بودجه |
| `render` | ساختِ فایل: مونتاژ با ffmpeg، دوربینِ ۲٫۵بعدی، زیرنویس/کپشن (ASS/SRT)، عروسکِ دوبعدی (`puppet/`)، کیت چوبی (`stick/`)، کنترلِ کیفیت، بلندیِ صدا، تحویل برای ۹ شبکه |
| `covers` | سازندهٔ کاور (موتورِ Pillow در `engine/`، پس‌زمینهٔ هوشمند با ComfyUI، ایده‌پردازی) |
| `motion_plan` | موتورِ «برنامهٔ صحنه» برای نماهای موشن‌گرافیک (کتابخانهٔ مؤلفه + JSON + بازرسیِ قاعده + نقدِ بصری)؛ رندر با Remotion |
| `remotion` | صفحهٔ «ویدئو با کد»: کیتِ سبک، وضعیتِ زنجیرهٔ ابزار (Node/npm/مرورگر)، API |
| `publishing` | مرکزِ انتشار: کپشن، هشتگ، بستهٔ تحویل، اعلان‌ها، آداپتورها (دستی پیش‌فرض) |
| `assets` | ثبتِ فایل‌ها با فراداده و منشأ، ذخیره‌سازیِ امن |
| `ops` | نسخه، به‌روزرسانی، صف و گزارشِ رایانه‌ها، دانلودهای زمان‌بندی‌شده، خودآزمونِ همین رایانه |
| `remote` | عاملِ رایانهٔ دوم (PC B): `python -m instai.remote.agent` |
| `voice_servers` | سرورهای کوچکِ صدای محلی (MOSS-TTS، MOSS-SFX، ACE-Step) که `providers/audio/services.py` در لحظهٔ نیاز راه می‌اندازد |

فایل‌های تکی در `instai/`: `settings.py`، `urls.py`/`api.py` (مسیریابی)، `wsgi.py`، `serve.py`، `lan.py` (دروازهٔ شبکهٔ محلی: فقط `/api/worker/*`)، `version.py`، `envfile.py`، `research*.py` (جست‌وجوی منبع و سریالِ واقعی).

## ۴. جریانِ یک درخواست

1. مرورگر `fetch('/api/...')` می‌زند (`frontend/src/api/client.ts`). آدرس‌های غیرِ `/api` و `/media` همیشه `index.html` را می‌دهند تا مسیرهای React بعد از reload هم کار کنند (`core.views.spa`).
2. `instai/urls.py` ⇒ `instai/api.py` ⇒ `api.py` ی همان برنامه. نمایش‌ها (`@api_view`) فقط ورودی را اعتبارسنجی می‌کنند.
3. نوشتن در دیتابیس **فقط** در `services.py` ی برنامه (قاعدهٔ پروژه: عامل‌ها دیکشنریِ اعتبارسنجی‌شده برمی‌گردانند؛ هرگز مستقیم ردیف نمی‌نویسند).
4. کارِ سنگین یا طولانی «کار» (`Job`) می‌شود: `queue.enqueue(kind, payload, ...)` و پاسخِ ۲۰۲ با `{"job": ...}` (`jobs.api.job_response`)؛ رابط وضعیتِ کار را می‌پرسد (`hooks.useJobPoll`).
5. خطا همیشه به یک شکل است: `{"error": {"code", "message", "details"}}` با پیامِ فارسی/انگلیسی (`core/errors.py`).

## ۵. صفِ کار و کارگر

- **ساختن:** `jobs/queue.enqueue` ردیفِ `Job` می‌سازد (نوع مثل `story.script`، `resource` = cpu/gpu/net، `payload` JSON، اولویت، `idempotency_key` برای جلوگیری از تکرار).
- **برداشتن:** `queue.claim` با یک `UPDATE` شرطی (SQLite قفلِ ردیفی ندارد) کارِ آماده را برمی‌دارد و اجاره (`lease`) می‌دهد؛ کارگر مرتب ضربان می‌زند (`heartbeat`).
- **اجرا:** `jobs/worker.execute` handlerِ ثبت‌شده برای آن نوع را (در `jobs/handlers/*.py` با `@handler(kind, resource=..., timeout=...)`) با یک `JobContext` اجرا می‌کند: `ctx.progress`، `ctx.log`، `ctx.check()` (لغو/مهلت)، `ctx.live(...)` (آنچه الان می‌شود).
- **انتظار شکست نیست:** اگر سرویسی نیست (`ProviderError(wait=...)` یا کدهای `worker_offline`، `ollama_down`، `comfy_down`، `gpu_busy`، ...) کار با دلیلِ فارسی به صف برمی‌گردد، تلاشی از آن کم نمی‌شود و خودش ادامه می‌یابد (`queue.defer`). کارگری که وسطِ کار بمیرد هم کارش را از دست نمی‌دهد (`reap_expired`).
- **تیک‌های نگهداری** (هر چند ثانیه در کارگر، `worker.tick_steps`): بازگرداندنِ کارهای مرده، خودکارسازیِ تولید (`production/automation.tick`)، سلامتِ کارگرها، نگهداریِ گزارش، آزاد کردنِ VRAM، نمونه‌تصویرِ سبک‌ها، ترمیمِ قسمتِ گیرکرده، بررسیِ نسخهٔ تازه.
- **نوعِ کارِ تازه:** (۱) handler در `jobs/handlers/` (یا ماژولی که `registry.load_handlers` بار می‌کند)، (۲) عنوانِ فارسی/انگلیسی در `jobs/describe.KIND_TEXT`، (۳) اگر GPU می‌خواهد از `gpu/compute.run_task` رد شود.

### GPU و رایانهٔ دوم
- `gpu/arbiter.ARBITER`: در هر لحظه یک کارِ سنگین؛ هنگامِ عوض شدنِ ساکن (LLM/ComfyUI/صدا) مدلِ قبلی از VRAM بیرون می‌رود؛ اگر برنامهٔ دیگری کارت را گرفته کار منتظر می‌ماند.
- `gpu/compute.run_task(kind, payload, ...)`: نامزدها (این رایانه و کارگرهای آنلاین) را بر پایهٔ توان، VRAM، مشغول بودن و سرعتِ اندازه‌گیری‌شده می‌سنجد؛ محلی ⇒ `gpu/executors` ؛ راه‌دور ⇒ یک `RemoteTask`.
- رایانهٔ دوم `START-WORKER.bat` را می‌زند ⇒ `remote/agent.py` با کدِ جفت‌سازی وصل می‌شود، توان‌هایش را گزارش می‌دهد، کار می‌گیرد، ورودی/خروجی را با HTTP می‌گیرد/می‌فرستد. تنها بخشی از سرور که از LAN دیده می‌شود `/api/worker/*` است (`lan.py`، `jobs/worker_api.py`).

## ۶. از ایده تا تحویل (جریانِ داده)

```
ایده (ideabank) ─▶ صفحه (pages.ContentPage + پروفایل‌ها) ─▶ سریال (story.Series)
   ─▶ اتاقِ توسعه (studio: قالب ⇒ گام‌ها ⇒ بایبل ⇒ تأیید)         [کارهای studio.*، story.strategy/plan]
   ─▶ قسمت (story.Episode) ─▶ پیش‌تولید (studio.preprod): فیلم‌نامه ⇒ استوری‌بورد ⇒ انیماتیک ⇒ برگه‌های طراحی ⇒ انتخابِ صدا ⇒ «دروازهٔ تأیید»
   ─▶ تولید (production.pipeline): prod.keyframes ⇒ prod.tts ⇒ prod.clips ⇒ prod.assemble ⇒ کنترلِ کیفیت (render/qc، audioqc)
   ─▶ بازبینی و تأیید ─▶ انتشار (publishing): publish.export ⇒ بستهٔ تحویل برای هر شبکه (آپلودِ دستی)
```
- **ماشینِ وضعیتِ قسمت** (`story/states.py`): `draft → planned → scripting → script_review → storyboarding → asset_generation → animation → assembly → quality_review → ready_for_approval → approved → scheduled → published` (+ `failed`/`cancelled`)؛ هر بار یک گام جلو، و بازگشت به حالتِ ویرایش مجاز است.
- **ایدمپوتنت و قابلِ ادامه:** حالتِ تولید از روی دارایی‌ها استخراج می‌شود نه از حافظه: هر دارایی هشِ ورودی‌هایی را که ساختندش دارد؛ ویرایشِ یک نما فقط همان نما را دوباره می‌سازد (`production/pipeline.py`).
- **سطحِ خودکار بودنِ صفحه** (دستی/نیمه‌خودکار/خودکار) تعیین می‌کند کدام تأییدها انسانی است (`studio/gates.py`، `production/automation.py`)؛ بودجهٔ هفتگی و پنجرهٔ رندر («فقط شب‌ها») هم همان‌جاست.
- **فنِ تولیدِ هر نما** (`technique`): `still_kenburns`، `parallax_25d`، `puppet_2d`، `motion_graphics`، `wan_i2v`، `wan_flf`، `talking_video`، `three_d`؛ فنی که نشود ساخت بی‌صدا به تصویرِ ثابت با حرکت دوربین تنزل نمی‌کند: مالک آن را می‌بیند (`production/fallbacks.py`).
- **هویتِ شخصیت** (`identity`): شخصیتِ «چوبی» با کد کشیده می‌شود (همیشه یکسان، بدونِ GPU)؛ شخصیتِ تصویریِ واقع‌گرا با استراتژی‌های ثبات (چندمرجعی، LoRA، ...) و بررسیِ ثبات (`identity/check.py`).
- **متن و LLM:** هر صفحه برای هر گروهِ وظیفه (ایده، پژوهش، بایبل، فیلم‌نامه، ترجمه، استراتژی) مدلِ خودش را دارد (`agents/llm.py`)؛ `agents/runner.call_json` خروجی را استخراج، تعمیر، با schema اعتبارسنجی و در صورتِ لزوم با فهرستِ خطا دوباره می‌فرستد. بدونِ مدل، «اسکلتِ قطعی» (`agents/storyboard_builder.py`، `choice/graph.py`، `channel/planner.py`، `motion_plan/fallback.py`) کار را پیش می‌برد.

## ۷. فرانت‌اند (`frontend/`)

- React + TypeScript + Vite؛ مسیریابی در `src/App.tsx`، پوستهٔ صفحه `components/Shell.tsx`، فراخوانیِ API در `api/client.ts` (و نوع‌ها در `api/*Types.ts`)، هوک‌ها در `hooks.ts` (`useQuery`، `useAction`، `useJobPoll`، `useJobRunner`).
- پوشه‌ها: `pages/` (داشبورد، ویزارد، قسمت، سریال، تنظیمات، مدل‌ها...)، `components/`، `pipeline/` (کانال، داستان انتخابی، هویت، نردبان)، `lab/` («آزمایشگاه تولید» `/lab`: خودکارسازی، مقایسه، صدا، کارگرها... با i18n و CSS جدا)، `ops/` (صف، گزارش، دانلودها، نسخه)، `covers/`، `remotion/`.
- **i18n:** هر متن در `src/i18n/fa.ts` و `en.ts` و `packs/*.ts` هر دو زبان دارد (`tests/test_i18n.py` اجبار می‌کند). متن‌های سمتِ سرور به‌صورت جفتِ `*_fa`/`*_en` می‌آیند و رابط یکی را برمی‌دارد. در RTL هیچ‌چیز سخت‌کد نشود.
- **ساختن:** `cd frontend && npm install && npm run build` (یا `python scripts/build_ui.py --force`) ⇒ `instai/static/app` (commit می‌شود). `START.bat` اگر Node باشد و منبع عوض شده باشد خودش می‌سازد؛ وگرنه از ساختِ commitشده استفاده می‌کند. `instai/static/app/.build-hash` هشِ منبع‌ها (فایل‌های ts/tsx/css/json در `frontend/` و `remotion/src`) است و `tests/test_platform_version.py` تطابقش را می‌سنجد. شاخه‌های ویژگی خروجیِ ساخت را commit نمی‌کنند؛ سرپرست یک‌بار در پایان می‌سازد.
- **پیش‌نمایشِ Remotion** در همین صفحه بدونِ نصبِ چیزی کار می‌کند؛ ساختِ ویدئو با Node و مرورگرِ رایانه است (`remotion/`، `instai/remotion/`، کارِ `remotion.render`).

## ۸. Remotion (`remotion/`)

`src/compositions/*` (TitleCard، KineticText، Explainer، LowerThird)، `src/components/*` (کتابخانهٔ مؤلفه‌های «صحنه»: scenes، comp-text، comp-data، ScenePlan، qa، ...)، `src/kit/*` (تم، حرکت، Stage و Look: همان سبکِ InstAI)، `render.mjs` (رندرِ خط فرمان؛ رویدادها خط‌هایی‌اند که با `INSTAI_REMOTION ` شروع می‌شوند).
فهرستِ مؤلفه‌ها باید در سه جا یکی باشد: `remotion/src/components/defs.ts`، `instai/motion_plan/components.py` و `instai/remotion/toolchain.SCENE_COMPOSITIONS` (`tests/test_motion_plan.py` مقایسه می‌کند). واژگانِ حرکتِ سبک‌ها (`styles/schema.py`) باید در `remotion/src/kit/motion.ts` هم باشد.

## ۹. داده‌ها و پیکربندی

پوشهٔ `data/` (یا `INSTAI_DATA_DIR`؛ در git نیست و هرگز در به‌روزرسانی دست نمی‌خورد): `db.sqlite3` (SQLite در حالتِ WAL)، `media/` (همهٔ فایل‌های ساخته‌شده؛ `/media/...`)، `logs/` (`instai.log` به‌صورت JSON با پنهان‌سازیِ رازها، `update.log`، `remotion-setup.log`)، `tasks/` (پوشهٔ موقتِ کارهای GPU)، `benchmarks/`، `selftest/pc.json`، `discovery.json` (کشِ کشفِ مدل‌ها)، `update-status.json`، `update/` (پشتیبانِ فایل‌های پیش از به‌روزرسانی، ۳ تای آخر). رایانهٔ دوم `data-worker/` دارد و دیتابیس ندارد.
پوشه‌های `models/` و `tools/` (Piper، Rhubarb، node قابل‌حمل، ffmpeg) و `.venv` هم از به‌روزرسانی محافظت می‌شوند (`scripts/self_update.PROTECTED`).

- **تنظیمات:** مقدارِ مؤثر = تنظیمِ رابط (جدولِ `AppSetting`، `core/settings_store.py`) ⇐ متغیرِ محیطی/`.env` (`core/envfile.py`) ⇐ پیش‌فرض. کلیدها (مثلاً `INSTAI_OPENAI_API_KEY`) فقط در `.env`. الگو: `.env.example`.
- **متغیرهای مهم:** `INSTAI_LIGHT_MODE` و `INSTAI_INSIGHT` (فقط روی سرور؛ بخش ۱۰ـب)، `INSTAI_HOST`/`INSTAI_PORT` (پیش‌فرض 127.0.0.1:8765)، `INSTAI_DATA_DIR`، `INSTAI_MODELS_DIR`، `INSTAI_TOOLS_DIR`، `INSTAI_LLM_PROVIDER` (fake/ollama/openai)، `INSTAI_OLLAMA_URL`، `INSTAI_COMFYUI_URL`، `INSTAI_TTS_ENGINE`، `INSTAI_NO_UPDATE`/`INSTAI_AUTO_UPDATE`، `INSTAI_REMOTION_AUTO`، `INSTAI_AUTOSTART`، `INSTAI_NO_BROWSER`، `INSTAI_WORKER_MODE`، `INSTAI_SCAN_DEFAULTS` (آزمون: دیسکِ واقعی خوانده نشود).
- **کشف، نه پرسش:** مسیرِ ComfyUI، Ollama، Piper و موتورهای صدا را خودِ InstAI پیدا می‌کند (`core/discovery.py`، `core/model_status.py`)؛ هرگز مسیر سخت‌کد نکنید: `core/runtime.py` (`comfyui_dir()`، `find_tool("piper")`، ...).
- **نسخه:** `VERSION` و `CHANGELOG.json` را با هم عوض کنید (آزمون `test_platform_version` وارسی می‌کند)؛ نشانِ نسخه در `components/VersionBadge.tsx`.

## ۱۰. راه‌اندازی، به‌روزرسانی و استقرار

InstAI **سرورِ اصلی ندارد**؛ روی رایانهٔ مالک است (فقط «حالتِ سبکِ سرور» برای دیدنِ داده و آمارِ بازدید روی یک سرورِ کوچک: بخشِ ۱۰ـب).
- `START.bat`: Python 3.10–3.13 را پیدا/نصب می‌کند ⇒ `.venv` ⇒ `scripts/self_update.py` (آخرین `main` را از GitHub می‌گیرد؛ با `git` اگر پوشه کلون است وگرنه با ZIP؛ فایلِ کاربر رونویسی نمی‌شود، پشتیبان در `data/update/`) ⇒ `scripts/bootstrap.py` (بسته‌ها، `.env`، ffmpeg، ساختِ UI، دیتابیس، checklist) ⇒ `scripts/setup_remotion.py --background` ⇒ `scripts/autostart.py --ensure` ⇒ سرور و کارگر ⇒ باز کردنِ مرورگر.
  کدِ خروجیِ ۱۰ از `self_update` یعنی خودِ START.bat عوض شده و باید از نو اجرا شود (آن خط عمداً یک خط است).
- `START-WORKER.bat`: رایانهٔ دوم؛ بار اول آدرسِ رایانهٔ اصلی و کدِ جفت‌سازی را می‌پرسد.
- `STOP.bat` پنجره‌ها را با عنوانشان می‌بندد. هر `.bat` نسخه را از `VERSION` می‌خواند و بالای پنجره می‌نویسد. متنِ کنسولِ `.bat`ها فقط انگلیسی/ASCII است (کنسولِ ویندوز فارسی را خراب می‌کند).
- **انتشارِ تغییرِ شما:** روی شاخهٔ ویژگی کار کنید، آزمون‌ها سبز، `VERSION` و `CHANGELOG.json` به‌روز، commit و push؛ ادغام در `main` ⇒ رایانهٔ مالک با اولین `START.bat` آن را می‌گیرد. مخزنِ GitHub باید **عمومی** بماند (به‌روزرسانی بدونِ ورود).

## ۱۰ـب. حالتِ سبکِ سرور و «کنترل بازدید و بازخورد مارکتینگ» (۰٫۲۵)

راهنمای کاملِ فارسی: [`SERVER-LIGHT-fa.md`](SERVER-LIGHT-fa.md). خلاصه برای توسعه‌دهنده:

- **دو کلیدِ محیطی، هر دو به‌طورِ پیش‌فرض خاموش** (رایانهٔ مالک دقیقاً مثلِ قبل است؛ `tests/test_server_mode_off.py` ثابت می‌کند): `INSTAI_LIGHT_MODE=1` (فقط وب، بدونِ کارگر/GPU) و `INSTAI_INSIGHT=1` (مدیریتِ Django + بستهٔ `nm_insight`؛ روی سرور خودکار با حالتِ سبک روشن می‌شود). هر دو در `instai/settings.py` (`LIGHT_MODE`، `INSIGHT_ENABLED`) خوانده می‌شوند و برنامه‌ها، middlewareها، قالب‌ها، `NM_INSIGHT` و زبانِ فارسیِ مدیریت را فقط همان‌جا اضافه می‌کنند.
- **حالتِ سبک** (`core/lightmode.py`): دو دروازه کافی است: `jobs/queue.enqueue` و `providers/registry.get_text_provider` هر دو `lightmode.refuse()` را صدا می‌زنند و خطای `gpu_pc_only` (۵۰۳، «این بخش روی کامپیوترِ گرافیکی اجرا می‌شود») می‌دهند. `GET /api/system/mode` وضعیت را می‌گوید؛ `instai/static/light/banner.js` نوارِ پایینِ صفحه و پیامِ گذرا را نشان می‌دهد.
- **تزریقِ اسکریپت به جای تغییرِ React:** `core/views.spa` خروجیِ `core/insight.inject_scripts` را می‌دهد (نوار و `/insight/t.js` پیش از `</body>`)؛ با هر دو کلیدِ خاموش بایت‌ها همان فایلِ ساخته‌شده است. به `frontend/src` و ساختِ UI دست نمی‌خورد.
- **رویدادهای کارهای اصلی:** `core/insight.FLOW_RULES` (روش + الگوی آدرس ⇒ نوعِ رویدادِ nm_insight + نام) و `FlowEventsMiddleware`. رویدادِ تازه = یک ردیف + یک ردیف در آزمونِ `tests/server_mode/test_insight_flow.py`. قیفِ آماده با `manage.py instai_insight_setup` ساخته می‌شود.
- **استقرار:** `deploy/server/instai-server.sh install|update|start|stop|status`: کاربرِ `instai`، `/opt/instai-app` (فقط‌خواندنی)، `/opt/instai-venv`، `/var/lib/instai` (داده)، `/etc/instai` (env، گواهی، رمزِ nginx)، `instai-web.service` (سقفِ ۴۰۰ مگابایت و ۵۰٪ پردازنده) و سه تایمرِ `instai-insight-*`، یک vhostِ nginx روی پورتِ ۸۷۷۰ با رمز و https.
- **آزمون:** `tests/server_mode/` فقط با هر دو کلید و بستهٔ `nm_insight` جمع می‌شود؛ `tests/test_server_mode_launcher.py` آن را در یک pytestِ فرزند اجرا می‌کند (بدونِ بسته رد می‌شود).

### ۱۰ـج. بازنگریِ ۰٫۲۵٫۲ (باقی‌ماندهٔ دور ۵)

- **«بالا نیامده» چرا؟** سرویس سالم بود؛ مشکل دو چیزِ nginx بود: `http://` روی پورتِ https خطای ۴۰۰ می‌داد، و کادرِ ورود با نامِ کاربریِ نادرست رد می‌شد و صفحهٔ انگلیسیِ ۴۰۱ نشان می‌داد. ⇐ `deploy/server/nginx-instai.conf` (`error_page 497` به https، `@instai_login` صفحهٔ ۴۰۱ فارسی).
- **نوارِ حالتِ سبک** (`instai/static/light/banner.js`): فقط دو جملهٔ شناخته‌شدهٔ رابط (`RULES`) عوض می‌شوند، نه هر متنی که «START.bat» دارد؛ آزمون‌ها: `tests/server_mode/test_light_mode.py` + `banner_harness.js` (Node با DOM ساختگی).
- **بازدیدِ اول (۰٫۲۵٫۴، nm_insight ۱٫۱٫۵):** ردیاب شناسه را پیش از اولین درخواست خودش می‌سازد و دو درخواستِ همزمانِ بارِ اول دیگر «بازدیدکنندهٔ شبح» نمی‌سازند. ردیف‌های شبحِ قدیمی را `deploy/server/instai-ghosts.sh` (آزمایشی؛ `--apply` با پشتیبانِ sqlite3-backup) پاک می‌کند.
- **اسکنرهای آسیب‌پذیری (insightup، nm_insight ۱٫۲٫۴):** درخواستِ ‎/.env‎، ‎/.git/config‎، ‎/wp-login.php‎ … با UA ِ مرورگرِ جعلی ربات شمرده می‌شود (قاعده در خودِ بسته، `scanners.py`؛ InstAI کدی برایش ندارد)؛ تاریخچه با `nm_insight_reclassify_scanners --apply`. آزمون: `tests/server_mode/test_insight_scanners.py` (بی ۱٫۲٫۴ رد می‌شود).
- **ردیاب:** `keepalive-fix.js` برداشته شد (nm_insight ≥ ۱٫۱٫۱ خودش بدنهٔ بزرگ را بدونِ keepalive می‌فرستد). `instai/core/insight.script_tags` فقط نوار (در حالتِ سبک) و `t.js` را می‌چسباند.
- **GeoIP مشترک:** `NM_INSIGHT["GEOIP_PATH"]` فهرست است: `INSTAI_GEOIP_PATH` ← `/var/lib/nm-insight-geoip/dbip-city-lite.mmdb` ← پوشهٔ خودِ برنامه؛ یک تایمرِ سرور-سراسری آن را تازه می‌کند و `instai-server.sh` تایمرِ قدیمیِ InstAI را وقتی فایلِ مشترک هست برمی‌دارد.
- **مستندات:** همهٔ توابعِ داخلیِ TypeScript و کلاس‌های `Migration` کامنت گرفتند؛ ۲۲ کامنتِ نامحورِ نادرستِ TSX درست شد؛ `README-fa.md` (ریشه) و این بخش افزوده شدند.

## ۱۰ـد. لحن و احساسِ صدا، و هویتِ کانال (۰٫۲۶)

**لحن و احساسِ صدا** (`instai/voicetone`، `render/prosody.py`). هر گفتار یک لحن دارد: `{emotion، intensity، speed، pitch، volume_db}`. لایه‌ها از کم‌اولویت به پراولویت: **کانال** (`audio.tone` در پروفایلِ صدا) ⇐ **شخصیت** (`VoiceCast.tone`) ⇐ **خطِ فیلم‌نامه** (کلمهٔ `emotion` بلوک؛ فقط اگر `audio.tone_from_script` روشن باشد، تا صدای کانال‌های موجود ناگهان عوض نشود) ⇐ **نما** (`Shot.tone`) ⇐ نمونهٔ دستی (فقط پیش‌شنوش). `plan.build_plan` شدت را در اثرِ کاملِ حالت ضرب می‌کند؛ `plan.split_for_engine` می‌گوید هر موتور چه چیزی را **خودش** انجام می‌دهد (از ۰٫۳۰ سرعت برای هیچ موتوری بومی نیست و همیشه پس‌پردازش می‌شود؛ Piper: تنوع؛ Edge: زیروبمی و بلندی؛ MOSS: فقط دمای نمونه‌برداری و نمونهٔ مرجع) و چه چیزی را `render/prosody.py` پس از ساخت (سرعت/زیروبمی با rubberband یا راهِ پشتیبانِ asetrate، بلندی، تعادلِ زیروبم، تراکم، کشیدنِ مکث‌ها با numpy). **MOSS-TTS-Realtime حالتِ احساسیِ نام‌دار ندارد**: لحنِ گفتار را از نمونهٔ مرجع می‌گیرد؛ پس برای هر احساس می‌شود یک نمونهٔ مرجع (`VoiceReference.emotion` + `base`) گذاشت و `speak.speak_line` نمونهٔ هم‌احساس (یا احساسِ نزدیکِ `Emotion.refs`) را به‌جای مرجعِ خنثی می‌دهد و اثرِ پس‌پردازش را نصف می‌کند (جز MOSS که از ۰٫۳۰ اثرِ کامل می‌گیرد: اجرای واقعی نشان داد اثرِ نمونه روی MOSS کم و ناپایدار است). از ۰٫۳۰ پس از مرحلهٔ زیروبمی/سرعت و فشرده‌ساز «بررسیِ روشنی» (`prosody._bright_check`) روشنی را به اثرِ EQ ِ تنها برمی‌گرداند و MOSS ضریبِ روشنی ۱٫۴ و سرعت ۱٫۵ دارد (`plan.BRIGHT_GAIN`/`TEMPO_GAIN`؛ جدول در `docs/BENCHMARKS.md`). هر چه واقعاً اعمال شد در `provenance["tone"]` دارایی و در جوابِ پیش‌شنوش می‌آید (هیچ ادعای بی‌پشتوانه‌ای نیست). `narration_hash` برای لحنِ پیش‌فرض چیزی نمی‌افزاید (روایت‌های قدیمی کهنه نمی‌شوند). اجراکنندهٔ `voice.tts` (رایانهٔ GPU) فیلدِ `tone` را به موتور می‌دهد و اگر کدِ آن رایانه قدیمی باشد نادیده می‌گیرد؛ پس‌پردازش همیشه در رایانهٔ سفارش‌دهنده انجام می‌شود.

**هویتِ کانال** (`instai/chanid`). برای هر صفحه یک هویتِ نسخه‌دار (`ChannelIdentity` + `IdentityVersion`؛ هر تغییرِ واقعی یک نسخه، بازگردانی = نسخهٔ تازه). `brief.attach(meta, page)` متنِ هویت را در `meta["identity_brief"]` می‌گذارد و `agents/runner.call_json` همان را به پرامپتِ سیستمیِ **هر** نقش اضافه می‌کند (متای صفحه/سریال/قسمت، اتاقِ توسعه، نردبان، طراحی، داستانِ انتخابی، کانال و ایده‌های کاور آن را دارند). `analysis.facts` واقعیت‌های هر قسمت را می‌سنجد؛ `guard.check` از آن‌ها «یافتهٔ» فارسی می‌سازد (قاعدهٔ «هرگز نکن»، موضوعِ بیرون از زمینه، ستون، سبک، شخصیت، لحن، زبان، طول، CTA، هشتگ) با «اصلاحِ یک‌کلیکی» (`guard.FIXES`) یا «استثنا». دروازه در `story/services._guard`: در «آماده برای تأیید» و «تأیید» نتیجه ثبت می‌شود و **فقط «تأیید» و فقط با سخت‌گیریِ `block`** اگر یافتهٔ جدی مانده باشد رد می‌شود (رندر و آماده‌شدن هرگز). ردیفِ `channel_identity` در گزارشِ کیفیت می‌آید. `score.consistency` شش بُعد را وزن می‌دهد (زمینه ۲۵، ستون‌ها ۲۰، سبک ۱۵، لحن ۱۰، ریتم ۱۵، قاعده‌ها ۱۵) و بُعدِ بی‌داده «نامعلوم» است؛ `algo.checklist` فهرستِ صادقانهٔ الگوریتم است: هر مورد پایه‌اش را («گفتهٔ علنیِ پلتفرم‌ها» یا «تجربهٔ رایج») می‌گوید، فقط اجرای کانال را می‌سنجد و وعدهٔ دیده‌شدن نمی‌دهد. بدونِ هویتِ غیرِ خالی همه‌چیز مثلِ قبل است (محافظ، ردیفِ کیفیت و متنِ پرامپت چیزی اضافه نمی‌کنند).

**۰٫۳۲ (voicech2-fix).** خروجیِ MOSS پیش از لحن ترازِ روشنی می‌شود (`voicetone/moss_level.py`، از `speak.speak_line`)؛ سرعتِ لحن برای MOSS دیگر ضریب ندارد؛ تطبیقِ واژه در `chanid/texts.py` واژه‌های مستقلِ هم‌شکل را نمی‌گیرد؛ `topic_out`ِ فقط‌کپشن اصلاحِ یک‌کلیکی دارد.

**اصلاحاتِ بازبینیِ ۰٫۲۶ (۰٫۲۷).**
- **قاعدهٔ بلندِ «هرگز نکن»**: `chanid/schema.never_check` برای هر قاعده روشِ سنجش را می‌سازد (`check` و `auto_words` در خودِ داده؛ همیشه از نو حساب می‌شود): «words» = هرکدام از واژه‌های جست‌وجو؛ «sentence» = قاعدهٔ بلندِ بی‌واژه با ۱ تا ۴ واژهٔ کلیدی (بی‌واژه‌های «هرگز / نکن / ادعا ...» = `RULE_STOP`) وقتی شکسته است که **همهٔ** آن واژه‌ها در **یک جمله** بیایند (`analysis.never_hit`؛ هشتگ‌ها جمله نیستند؛ اصلاحِ کپشن فقط همان جمله را برمی‌دارد)؛ «none» = واژه‌های کلیدیِ زیاد ⇐ سنجیده نمی‌شود و این **گفته می‌شود**: `schema.unchecked_rules` در گزارشِ قسمت (`unchecked_rules` + جملهٔ خلاصه)، در بُعدِ «قاعده‌ها»ی نمرهٔ ثبات، در «کمبود»های جادوگر و زیرِ همان قاعده در فرم.
- **پیام‌های فارسی**: `guard._style_fa` / `_emotion_fa` / `_lang_fa`؛ هیچ کلیدِ خام یا نامِ انگلیسیِ سبک، لحن یا زبان در جملهٔ فارسی نمی‌آید.
- **هم‌گامیِ دوطرفهٔ لحن**: `service.save` پروفایلِ صدا را فقط وقتی می‌نویسد که بخشِ «صدا»ی هویت (`VOICE_KEYS`) واقعاً عوض شده باشد؛ `service.follow_audio` سوی دیگر است (از `voicetone/api.page_tone`، `pages/api.page_profile` و `apply_template` برای پروفایلِ صدا صدا زده می‌شود؛ نسخهٔ تازه با `actor="settings"`؛ حالتِ تازه به «مجازها» افزوده می‌شود). انتخابگرِ «تنظیمات ← صدا» با `identity_sync` هشدار می‌دهد.
- **«خودکار» روی سرورِ سبک**: `voicetone/api.tone_plan` موتور را روی سرور حدس نمی‌زند؛ `plan.describe_auto` برای MOSS و Piper جدا می‌گوید چه چیزی را خودشان انجام می‌دهند (`alternatives`). موتورِ آزمایشی دیگر به‌جای «خودکار» توصیف نمی‌شود.
- **سرعتِ قدیمیِ `VoiceCast.speed`**: هنگامِ گفتن اعمال می‌شود ولی در سهمِ لحنِ هش نمی‌آید (`resolve.for_shot(..., legacy_speed=False)` در `pipeline.narration_hash`؛ همان سرعت از پیش در «صدا»ی هش بود)، پس روایتِ ساخته‌شده کهنه و دوباره ساخته نمی‌شود.
- **انیماتیک**: `studio/animatic.py` هر خط را با `speak.speak_line(..., speak=_direct_speak)` و همان لحنِ روایتِ نهایی می‌خواند؛ لحنِ غیرپیش‌فرض در `preprod.animatic_hash` است (لحنِ پیش‌فرض هش را عوض نمی‌کند).
- **استوری‌بورد**: انتخابگرِ لحنِ هر نما `characterId` گوینده را می‌فرستد (ارث، توضیحِ موتور و نمونه مثلِ ساختِ واقعی).
- **هم‌نامی با NMarketing**: `catalog.PRESETS` همان ۹ لحنِ ترکیبیِ NMarketing (کلید و نامِ فارسی) و `INTENSITY_STEPS` همان «کم / متوسط / زیاد»؛ حالتِ «قصه‌گو» (`storyteller`) افزوده شد؛ `canonical` کلیدهای NMarketing را می‌شناسد. کدی از NMarketing وارد نمی‌شود.
- **آزمونِ موتورِ واقعی**: بررسیِ خودکارِ `voice_tone` در `studio/selftest.py` (گروهِ GPU، آماده وقتی `get_tts()` موتورِ MOSS یا Piper بدهد): پنج نمونه از همان مسیرِ روایت، اندازهٔ طول و بلندی، فایل‌ها در `data/selftest/voice-tone/`. این همان جایی است که صدای واقعی روی رایانهٔ پردازش شنیده و سنجیده می‌شود.

## ۱۱. آزمون‌ها

`.venv\Scripts\python -m pytest -q` (علامت‌ها: `gpu` فقط روی رایانهٔ GPUدار، `ui` مرورگر Playwright، `slow` رندرِ واقعیِ ffmpeg). `conftest.py` همه‌چیز را جعلی و دیتابیس را موقت می‌کند. آزمون‌های UI: `tests_ui/`. هر سرویسِ تازه: آزمونِ واحد + آزمونِ سرتاسریِ بدونِ GPU. آزمون‌ها بعضی از فایل‌های TypeScript را با regex می‌خوانند (`ideaTags.ts`، `library.ts`، `pipeline/kit.tsx`، `remotion/src/components/*.tsx`)؛ در این فایل‌ها کامنتی که شبیهِ تعریفِ داده باشد ننویسید.

## ۱۲. اگر خواستید X را عوض کنید ⇐ این فایل‌ها

| می‌خواهم ... | بروید سراغ |
|---|---|
| یک **API تازه** اضافه کنم | `instai/<app>/api.py` (نمایش + `urlpatterns`) و اگر برنامهٔ تازه است یک خط در `instai/api.py` و `INSTALLED_APPS` در `settings.py`؛ منطقِ نوشتن در `services.py`؛ نوعِ پاسخ در `frontend/src/api/types.ts` |
| یک **جدولِ دیتابیس** تازه یا ستونِ تازه | `instai/<app>/models.py` ⇒ `python manage.py makemigrations` (فایلِ migration را commit کنید) |
| یک **نوعِ کارِ پس‌زمینه** تازه | `instai/jobs/handlers/<نام>.py` (`@handler`)، عنوان در `jobs/describe.KIND_TEXT` (هر دو زبان)، صدا زدن با `jobs.queue.enqueue` |
| یک **تنظیمِ رابط** تازه | کلید و پیش‌فرض در `core/settings_store.py` (`PUBLIC_KEYS`/`DEFAULTS`)، اعتبارسنجی در `core/api.py:settings_view`، فرم در `frontend/src/pages/Settings.tsx` |
| **متنِ رابط** را عوض کنم | `frontend/src/i18n/fa.ts` + `en.ts` (یا `packs/*.ts`) هر دو زبان؛ `lab/` کلیدهای خودش را دارد (`lab/i18n*.ts`) |
| یک **صفحهٔ تازه** در رابط | کامپوننت در `frontend/src/pages/` (یا `pipeline/`، `ops/`)، مسیر در `App.tsx`، پیوند در `components/Shell.tsx`، سپس ساختِ UI |
| یک **مدلِ متنیِ تازه** / ارائه‌دهنده | `providers/` (پیاده‌سازیِ `TextProvider`)، ثبت در `providers/registry.py`، گزینه در `core/api.ENUMS` |
| یک **نقشِ عاملِ LLM** تازه | `agents/roles.py` (یا `studio_roles.py`/`pipeline_roles.py`)، schema در `agents/*schemas.py`، خروجیِ جعلی در `providers/fake.py`/`agents/*_fake.py` |
| یک **گردش‌کارِ ComfyUI** تازه | ردیف در `providers/comfy/workflows.py` + الگوی JSON در `providers/comfy/templates/`، مدل‌های لازم در `manifests/*.json`، مجوز در `core/licences.py` (سپس `python scripts/gen_docs.py`) |
| یک **موتورِ گفتار/صدا** تازه | `providers/tts/__init__.py` (کلاسِ `TTSProvider`) یا `providers/audio/`، سرور در `voice_servers/` اگر لازم است |
| یک **سبکِ هنری** یا **تم** تازه | `styles/styles_more.py` / `builtin_styles.py` / `builtin_themes.py` (بدونِ نامِ استودیو/هنرمند)؛ اگر واژگانِ حرکت عوض شد `remotion/src/kit/motion.ts` هم |
| یک **فنِ تولیدِ نما** تازه | `pages/formats.py`، `production/pipeline.py` (گام)، `production/fallbacks.py` (تنزلِ آشکار) |
| یک **قالبِ محتوا** (format) تازه | `pages/formats.py` (پیش‌فرض‌های ویزارد، فن‌ها، سیاستِ محتوا) |
| **زیرنویس/کپشن** | `render/captions.py` (پریست‌ها)، `render/subtitles.py`، `production/captions.py` |
| **کیفیتِ صدا / بلندی** | `render/loudness.py`، `render/audioqc.py`، `production/deliveryqc.py` |
| **حالتِ صدای تازه** (مثلاً «خسته») | یک `Emotion` در `voicetone/catalog.py` (+ واژه‌های هم‌معنی)، متن‌های رابط در `frontend/src/i18n/packs/voicetone.ts` (لازم نیست چیزِ دیگری عوض شود) |
| **لحنِ آمادهٔ تازه** (هم‌نام با NMarketing) | یک `Preset` در `voicetone/catalog.PRESETS` (کلید و نامِ فارسیِ همان لحن در NMarketing + حالت و شدتِ این‌جا) و آزمونِ `test_ready_tones_and_intensity_steps_share_nmarketing_names` |
| **روشِ سنجشِ قاعدهٔ «هرگز نکن»** | `chanid/schema.never_check` / `RULE_STOP` / `MAX_SENTENCE_TERMS`، سنجش در `chanid/analysis.never_hit` |
| **این موتور چه چیزی از لحن را خودش انجام بدهد** | `voicetone/plan.ENGINE_SUPPORT` و `plan.split_for_engine`/`engine_params`، پذیرشِ `tone=` در همان موتور در `providers/tts/__init__.py` (`accepts_tone`) |
| **پس‌پردازشِ آهنگِ گفتار** | `render/prosody.py` (`build_filters`، `drop_missing`، `ffmpeg_filters`، `process`، `analyze`)؛ فیلتری که ffmpegِ این رایانه ندارد تنها کنار می‌رود و دلیلش در `skipped` می‌آید (0.28.0) |
| **بخشِ تازه در هویتِ کانال** | `chanid/schema.py` (DEFAULTS + normalize)، متنِ پرامپت در `chanid/brief.py`، یافتهٔ محافظ در `guard.build_findings`، فرم در `frontend/src/pages/workspace/IdentityTab.tsx` |
| **اصلاحِ یک‌کلیکیِ تازه** | تابع در `chanid/guard.py` + ردیف در `FIXES`؛ یافته‌ای که آن را پیشنهاد می‌دهد در `build_findings` |
| **مورد/وزنِ تازه در نمرهٔ ثبات یا فهرستِ الگوریتم** | `chanid/score.py` (`WEIGHTS`، بُعدها)، `chanid/algo.py` (هر مورد با «پایه» و بدونِ وعده) |
| **کاور** (اندازه، چیدمان، رنگ) | `covers/engine/formats.py`، `styles.py`، `palette.py`، `render.py`؛ ایده: `covers/ideation.py` |
| **موشن‌گرافیک** (مؤلفهٔ تازه) | `remotion/src/components/` + `defs.ts` + `instai/motion_plan/components.py` (و آزمونِ تطابق) |
| **انتشار / بستهٔ تحویل** | `publishing/` و `render/delivery.py` (اندازهٔ ۹ شبکه) |
| **زمان‌بندیِ دانلودها** | `jobs/schedule.py`، `ops/downloads.py` |
| **به‌روزرسانیِ خودکار** | `scripts/self_update.py` و `ops/update.py`؛ پوشهٔ تازه‌ای که مالِ رایانهٔ مالک است باید به `PROTECTED` برود |
| **گزارشِ رایانه‌ها** | `ops/report.py`، `ops/queue_view.py` |
| **راه‌اندازی / .bat** | `START.bat`، `scripts/bootstrap.py`، `scripts/run-*.bat` (متنِ کنسول ASCII) |
| **رویدادِ تازه برای کنترل بازدید** (مثلاً «کاور ساخته شد») | یک ردیف در `instai/core/insight.py` ← `FLOW_RULES` و یک ردیف در `tests/server_mode/test_insight_flow.py` |
| **چه چیزی در حالتِ سبک رد شود** | `instai/core/lightmode.py` (`refuse()`)؛ دروازه‌ها: `jobs/queue.enqueue`، `providers/registry.get_text_provider` |
| **استقرار/به‌روزرسانیِ سرور** | `deploy/server/instai-server.sh`، واحدهای systemd و `nginx-instai.conf` کنارش؛ راهنما: `docs/SERVER-LIGHT-fa.md` |
| **پیامِ خطای فارسی** | `core/errors.MESSAGES_FA/EN`، و برای خطای ارائه‌دهنده `ProviderError(fa=...)` |
| **توضیحِ فارسیِ خطای کار** | `ops/report.EXPLAIN_RULES` (فارسی + انگلیسی) |

## ۱۳. قاعده‌های کار (خلاصهٔ `CLAUDE.md`)

متنِ رابط و گزارش به مالک فارسیِ ساده است؛ کد و commit انگلیسی. چیزی که مالک باید اجرا کند یک `.bat` یا یک دکمه است. پایتون ۳٫۱۰ تا ۳٫۱۳ (بدونِ `datetime.UTC`، `tomllib`، `StrEnum`، `Self`). هیچ کلید/مدل/دادهٔ کاربر در git نباشد.
هر کارِ GPUدار از `gpu/compute.run_task` برود؛ هر نوعِ کارِ تازه عنوانِ دو زبانه بگیرد؛ هر خطای API با متنِ انگلیسیِ خاص `message_en` بدهد. تصمیم‌های مهندسی در `docs/DECISIONS.md` یک‌خطی با دلیل ثبت می‌شود.

## ۱۴. مستندسازیِ کد (و اثباتِ «فقط کامنت»)

- هر فایلِ کد بالا یک توضیحِ فارسی (چه می‌کند، اجزای اصلی، چه کسی صدایش می‌زند) و هر کلاس/تابع/متد یک docstring (پایتون) یا کامنتِ `/** */` (TypeScript) دارد. `.bat`ها کامنتِ `REM` انگلیسیِ ASCII دارند (کنسولِ ویندوز فارسی را خراب می‌کند)؛ توضیحِ فارسیِ آن‌ها در `FILES-fa.md` است.
- فهرستِ ناقص‌ها: `python scripts/docs_tool.py missing`؛ نمای فشرده برای نوشتنِ مستند: `python scripts/docs_tool.py skeleton <مسیر>`؛ درجِ متن‌ها از فایلِ نقشه: `python scripts/docs_tool.py apply <map>`؛ برای TypeScript `node scripts/docs_ts.mjs keys|skeleton|apply`.
- **اثبات:** `python scripts/check_comments_only.py --base <rev>` هر فایلِ تغییرکرده را با نسخهٔ پایه می‌سنجد: پایتون با `ast.dump` پس از حذفِ docstringها، TS/JS با خروجیِ `esbuild --minify`، `.bat` با حذفِ خط‌های `REM`. فایلِ ناموفق با `--revert` برگردانده می‌شود. اگر روزی فقط کامنت عوض کردید همین را اجرا کنید.
- دو ماژول `__doc__` شان را در زمانِ اجرا می‌خوانند (`scripts/gen_cover_fonts.py`، `instai/motion_plan/selftest.py`): docstringِ آن‌ها را عوض نکنید، توضیحِ تازه با `#` زیرِ آن می‌رود.

## حرکتِ طبیعیِ عروسک از کتابخانهٔ NMarketing

حرکت‌های دستیِ عروسک (`render/puppet/motions.py`) چند کی‌فریمِ دستی‌اند و غیرطبیعی دیده می‌شدند. NMarketing یک «کتابخانهٔ حرکت و مدل» دارد (موشن‌کپچرِ CMU و 100STYLE، Quaternius CC0، دست‌کلیدیِ NM؛ مجوز و ذکرِ منبعِ هر کلیپ همراهش) که هر کلیپ را به شکلِ ژست‌های دوبعدیِ عروسک می‌دهد (`GET /api/v1/motionlib/clips/<slug>/pose2d/` با `X-Api-Key`).

- `render/puppet/motionlib.py` کلیپ را می‌گیرد، روی دیسک کَش می‌کند (`<data>/motionlib/`) و با نامِ `lib:<slug>` در `motions.MOTIONS` ثبت می‌کند؛ قالبِ حرکت همان است، پس Timeline و رندرر تغییری نکردند.
- `production/puppet.plan_motion` برای حرکتِ پایه، حرف زدن و ژست‌ها `motion_for()` را صدا می‌زند: جایگزینِ طبیعی اگر در دسترس باشد، وگرنه همان حرکتِ داخلی (رندر هرگز به شبکه وابسته نیست).
- روشن کردن: `NM_MOTIONLIB_URL` و `NM_MOTIONLIB_KEY` در محیط (نمونه: `deploy/server/instai.env.example`). کدی از NMarketing وارد نمی‌شود؛ فقط قراردادِ HTTP.
- مجوز: `motionlib.attributions()` مجوز و ذکرِ منبعِ حرکت‌های به‌کاررفته را برای تیتراژ می‌دهد.

## هم‌ارزهای نسخهٔ ۴٫۴۹ ِ NMarketing (۰٫۳۵)

هر اصلاحی که در یکی از دو محصول به کارِ دیگری می‌آید در هر دو هست. در این نسخه:

- **حرکتِ بدنی** (`instai/agents/moves.py`؛ مصرف: `roles._checked_moves`، `_say_moves`، `_show_what_is_said`): قسمتِ «سه حرکتِ کششی» جمله‌ها را از فهرستِ درست می‌گیرد، نه از حدسِ مدل، و
  نمای هر جمله همان حرکت را نشان می‌دهد: کی‌فریم از راهنمای تنِ همان حرکت (`instai/agents/move_guides/*.jpg`) با FLUX img2img و شدتِ ۰٫۶ ساخته می‌شود (`production/hero.move_guide_inputs`)، چون مدلِ عکس
  کشش را از روی واژه درست نمی‌کشد. راهنماها با `up3d-engine/tools/move_guides/make.py` ِ مخزنِ NM ساخته می‌شوند. نمای خبر هم رشتهٔ همان خبر است (`ideabank/news.picture_of`). همتای NM: `services/ai/prompts/moves.py`.
- **حرفِ بیگانه** (`publishing/fatext.native_letters` در `runner.extract_json`): حرفِ روسی یا چینی که مدل وسطِ متنِ فارسی می‌نویسد درست می‌شود. همتای NM: `services/ai/ollama.strip_reasoning`.
- **قولِ عنوان** (`instai/agents/promise.py` ⇐ `promised_points`؛ مصرف: `agents/roles.py` در نقشِ فیلم‌نامه‌نویس، فیلدِ `points` در `agents/schemas.py`): اگر عنوان «سه عادت» قول بدهد، هر سه
  باید با نام بیایند. جوابی که نیاورده فقط یک بار برمی‌گردد. همتای NM: `services/ai/promise.py`.
- **پوششِ آدم‌ها** (`instai/styles/modest.py`؛ مصرف: `production/pipeline.py` و `identity/jobs.py`): آدمِ داخلِ تصویر همیشه لباسِ کامل دارد. خاموش‌کردن برای فروشِ خارجی: `INSTAI_MODEST_PEOPLE=0`.
  خودِ کی‌فریمِ ساخته‌شده هم دیده می‌شود (`instai/styles/modest_check.py`): نمای ورزشکار، باشگاه، استخر یا خانم اگر بی‌لباس درآمد یک بارِ دیگر ساخته می‌شود و بهتری می‌ماند. مدلِ بینا نبود ⇒ عکس نگه داشته می‌شود.
  همتای NM: `services/ai/modest.py` و `services/ai/modest_check.py`.
- **نمای خالی** (`instai/styles/empty_place.py`؛ مصرف: `pipeline.shot_style`): نمایی که در متنش آدم، حیوان یا هیولا نیست، تکه‌های «ژست و ضربه»ی سبک را نمی‌گیرد و جمله‌ای می‌گوید
  جا خالی است؛ وگرنه مدل در خیابانِ خالی هم غریبه می‌کشد. همتای NM: `apps/looks/compose.SUBJECT_FRAGMENT`.
- **سقفِ حجمِ موشن** (`remotion/render.mjs` ⇐ `bitrateCap`): به اندازهٔ قاب حساب می‌شود؛ `max_kbps` آن را عوض می‌کند و ۰ یعنی بی‌سقف. همتای NM: `motion/tools/render.mjs`.
- **ارسالِ فایل در پس‌زمینه** (`instai/remote/agent.py` ⇐ `_send_later`، `SEND_LATER_MB`، `SEND_SLOTS`): وقتی فایلِ رایانهٔ دوم بزرگ است، ارسالش کارت را نگه نمی‌دارد.
  برای همین `jobs/workers.py` هنگامِ پایانِ یک کار فقط `current_task`ِ همان کار را پاک می‌کند. همتای NM: `processing/agent.py` ⇐ `mark_delivering`.

آزمون‌ها: `tests/test_parity_nm_449.py`. (وارد کردنِ `instai.remote.agent` حالتِ «رایانهٔ بی‌دیتابیس» را روشن می‌کند؛ آزمون باید همان لحظه پسش بگیرد.)

## خطِ ضعیفِ رایانهٔ دوم و ابزاری که چند لحظه جواب نمی‌دهد (۰٫۴۳)

- **خروجی تکه‌تکه می‌رسد:** `instai/remote/agent.py` ⇐ `Pace` و `Agent._send_file`. خطِ سالم فایلِ کوچک را مثلِ قبل یک‌جا می‌فرستد. بعد از هر قطعی تکه یک‌چهارم می‌شود (تا ۶۴ کیلوبایت)، کارگر از سایت می‌پرسد چقدر رسیده (`GET …/outputs/<نام>`) و از همان‌جا ادامه می‌دهد (`PUT …?offset=N&total=T`). سایت: `jobs/worker_api._output_piece`؛ چکیدهٔ کلِ فایل در پایان سنجیده می‌شود. سایتِ قدیمی به GET «۴۰۵» می‌دهد و فایل یک‌جا می‌رود.
- **ورودی هم از همان بایت ادامه پیدا می‌کند** (`Range` در `task_input` و `download_inputs`). تا وقتی چیزی می‌رسد مهلت از نو شمرده می‌شود.
- **روی خطِ ضعیف فایلِ کوچک هم در پس‌زمینه می‌رود** تا کارتِ گرافیک بی‌کار نماند.
- **نتیجهٔ آماده دور ریخته نمی‌شود:** کارگر در `hello` می‌گوید چقدر نتیجه را نگه می‌دارد (`PATIENCE`، چهل دقیقه). اگر دستگاهِ دیگری آن کار را بلد نباشد، سایت همان‌قدر صبر می‌کند (`jobs/workers.extra_wait`).
- **کلیپ منتظر می‌ماند:** `pipeline.step_clips` پیش از «این نما عکسِ ثابت شود» می‌پرسد رایانه‌ای که بلد است فقط الان نیست یا اصلاً نداریم (`compute.wait_for_absent`)؛ در حالتِ اول کار به صفِ انتظار می‌رود.
- **ابزاری که لحظه‌ای نیست:** `/api/tags` ِ Ollama وقتی کارت سرگرم است گاهی دیر جواب می‌دهد. `gpu/capabilities.text_models` آخرین جوابِ خوب را ۱۵ دقیقه نگه می‌دارد، `jobs/workers.just_had` می‌داند چه ابزاری تازه رفته، و `gpu/compute.blinking` کار را به‌جای رد کردن منتظر نگه می‌دارد.

- **عکس روی خطِ کند کوچک می‌رود (۰٫۴۴):** `instai/remote/packing.py`. خطی که کمتر از ۱۲۰ کیلوبایت در ثانیه می‌برد یا قطع می‌شود (`Pace.slow`) عکسِ رنگی را با WebP ِ کیفیتِ ۹۶ می‌برد (یک‌پنجمِ PNG) و `worker_api._output_piece` همان لحظه PNG ذخیره‌اش می‌کند. نقاب و نقشهٔ عمق فشرده نمی‌شود. سایتِ قدیمی که `packs` نمی‌گوید خودِ PNG را می‌گیرد.
- **فایلی که کارگر دارد دوباره دانلود نمی‌شود (۰٫۴۴):** `packing.Known` نتیجه‌ها و ورودی‌ها را (تا ۳ گیگابایت، در `<داده>/known`) با چکیده نگه می‌دارد و `workers.task_payload` چکیدهٔ هر ورودی را می‌گوید؛ عکسی که همین رایانه کشیده برای ساختنِ کلیپ از سایت برنمی‌گردد.
- **دانلودِ قطع‌شده از وسط ادامه پیدا می‌کند (۰٫۴۵):** nginx ِ پنل با `proxy_cache` روشن سرآیندِ `Range` را به برنامه نمی‌داد و هر قطعی فایل را از صفر شروع می‌کرد (بستهٔ ۱۵ مگابایتی سه بار). کارگر (`agent.download_inputs`) همان را در `X-Resume-Range` هم می‌فرستد و میان‌افزارِ `instai/core/resume_range.py` سرِ جایش می‌گذارد. برای پخشِ فیلم در مرورگر این کافی نیست: در nginx باید `proxy_cache off` باشد.
- **تکه‌ای که دوبار فرستاده شد یک بار نوشته می‌شود (۰٫۴۶):** روی خطِ کند فرستنده بعد از مهلت همان تکه را دوباره می‌فرستد و هر دو نسخه با هم می‌رسند. اندازه‌گیری و نوشتن حالا زیرِ یک قفل است (`instai/core/pieces.py`، فراخوان `jobs/worker_api._output_piece`). همتای یک‌به‌یکِ NM `apps/common/pieces.py`.
- **جای مبارزه خالی کشیده می‌شود (۰٫۴۶):** پس‌زمینهٔ نمای اکشن با همان جمله‌های `production/empty_place.py` نوشته می‌شود و نامی از آدم در آن نیست؛ پیش‌تر یک رهگذر پشتِ قهرمان می‌ایستاد (`action_shots.CUT = 2`، پس نماهای قدیمی از نو ساخته می‌شوند).
- **درزِ تکهٔ بازسازی‌شده دیده نمی‌شود (۰٫۴۶):** نگهبانِ کلیپ تکهٔ خراب (مثلِ دستِ سوم) را میانِ دو فریمِ سالم از نو می‌سازد. `render/retake.fit_piece` فریمِ قدیم و تازه را فقط وقتی در هم محو می‌کند که روی هم بیفتند (`same_place`)؛ وقتی دوربین یا آدم جابه‌جا شده، محو کردن خطِ دوتایی می‌ساخت (نمای ۲۰۳ «دفترچهٔ سینا»). رنگ با `render/colormatch.match_between` در هر سر با فریمِ سالمِ همان سر یکی می‌شود، نه با میانگینِ دو سر که کم‌رنگ بود. `production/autofix.rebuild` بازه را به اندازهٔ ۴k+1 فریمِ مدل پهن می‌کند تا فریمی تکرار نشود. همتای NM: `services/video/regen/stitch.py`.
- **زیرنویس روی خودِ صدا می‌نشیند (۰٫۴۶):** زمانِ هر واژه پیش‌تر از روی تعدادِ حرف‌ها برآورد می‌شد. حالا «گوشِ گوینده» بعد از قبولِ برداشت همان فایل را یک بارِ دیگر با زمان می‌شنود (`voicetone/hear.Ear.clock`، `asr_worker` با `words`)، `gpu/executors.run_voice_tts` آن را با کلیدِ `words` برمی‌گرداند و `voicetone/speak.speak_line` اگر لحن صدا را کش داده باشد زمان‌ها را با `render/prosody.moved` جابه‌جا می‌کند. `render/captions.align_words` متنِ نوشته‌شدهٔ خودمان را با کلیدِ آوایی (`_key`: «۸» و «هشت» یکی‌اند) روی آن می‌نشاند. گرهِ قدیمی یا بی‌گوش ⇐ همان برآورد.
- **صورتِ گوینده از کنارِ قاب بیرون نمی‌رود (۰٫۴۶):** `production/guard_core.aside_flags` از روی کادرِ چهره می‌فهمد دوربین از گوینده رد شده است؛ اگر ته کلیپ اضافه باشد بریده می‌شود، وگرنه کلِ نما از نو ساخته می‌شود. نمای باز و پشت کردن به دوربین ایراد نیست.
- **لباسِ شخصیت نمای نزدیک را دور نمی‌کند (۰٫۴۶):** `styles/modest.worded` پیش از برداشتنِ وصفِ آدم از متن (`production/same_person._unsaid`، `framing.look`) روی همان وصف هم زده می‌شود. پیش‌تر «شلوارِ تمرین» در یک جا عوض می‌شد و در جای دیگر نه، پس شلوار و کفش در متن می‌ماند و «از کمر به بالا» تمام‌قد کشیده می‌شد.
- **عکسی که فقط دیده می‌شود سبک می‌رود (۰٫۴۷):** `providers/glance.py`. پرسشِ تصویری از مدلِ بیناییِ سیستمِ پردازش (`remote_text._pack`) هر عکس را به اندازهٔ همان مدل (۱۰۲۴ برای Gemma، ۱۶۰۰ برای مدلی که ریزنوشته می‌خواند) و JPEG می‌فرستد: حدودِ یک‌دهم. همتای یکسانِ NM: `services/ai/glance.py`. آزمون: `tests/test_glance.py`.
- **گوینده خیره نمی‌ماند و جلوی آینه نیست (۰٫۴۷):** `production/framing.no_mirror` بازتابِ آدم را از متنِ عکس و حرکت برمی‌دارد و `production/speaking.add` «خیره می‌ماند» را به «با حرفش سر تکان می‌دهد» بدل می‌کند.
- **گفت‌وگو در یک جا می‌گذرد (۰٫۴۸):** `agents/director.meet` وقتی فیلم بیش از یک گوینده دارد، «خانه»ی آدمی را که بیشتر دیده می‌شود جای همهٔ آدم‌ها می‌کند و گلدان یا قفس هم «در همان جا» نوشته می‌شود. حرف زدن از پشتِ تلفن استثناست. داستان‌ها (`TALES`) از قبل `one_place` را داشتند. `director.his_or_her` ضمیرِ عکسِ یک‌نفره را با خودِ آدم یکی می‌کند.

همتای NM ۴٫۶۵: `processing/packing.py` (همان فایل) و `processing/outbox.py` ⇐ `Pace`. آزمون‌ها: `tests/test_weak_line.py`، `tests/test_connected_site.py`.
