# instai/voicetone/ — لحن و احساسِ صدا

هر گفتارِ InstAI (راوی و شخصیت‌ها) حالت (احساس)، شدت، سرعت و زیروبمی دارد؛ پیش‌فرضِ کانال، پیش‌فرضِ شخصیت و جایگزینِ هر خط/نما.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md) (بخشِ ۱۰ـد).

## فایل‌های اصلی

- `catalog.py`: ۱۵ حالت با اثرِ عددی و واژه‌های هم‌معنی (فارسی/انگلیسی)، `normalize_tone`، `merge`؛ از ۰٫۲۷ «لحن‌های آماده» (`PRESETS`، همان ۹ کلید و نامِ فارسیِ NMarketing) و سه پلهٔ شدت «کم / متوسط / زیاد» (`INTENSITY_STEPS`).
- `plan.py`: لایه‌ها ⇐ `TonePlan` ⇐ تقسیمِ کار میانِ موتور و پس‌پردازش (`ENGINE_SUPPORT`، `split_for_engine`، `engine_params`، `hash_part`، `describe`؛ `describe_auto` برای «خودکار» وقتی موتورِ واقعی این‌جا معلوم نیست، مثلاً روی سرورِ سبک).
- `resolve.py`: خواندنِ لایه‌ها از دیتابیس (کانال، شخصیت، خطِ فیلم‌نامه، نما) و نمونه‌های مرجعِ هر احساس؛ `legacy_speed=False` فقط برای هشِ روایت (سرعتِ قدیمیِ `VoiceCast.speed` هش را عوض نمی‌کند).
- `speak.py`: `speak_line` یک خط را با لحن می‌سازد و می‌گوید چه چیزی اعمال شد؛ پس‌پردازش در `instai/render/prosody.py`. `speak=` تابعِ گفتارِ دیگری می‌گیرد (انیماتیک مسیرِ مستقیمِ خودش را می‌دهد).
- `revoice.py` («تغییرِ صدا»): ضبطِ کاربر ⇐ متنِ زمان‌دار ⇐ همان حرف با صدای دیگر؛ API در `production/api_revoice.py`، کارها `voice.listen` و `voice.change` در `jobs/handlers/revoice.py`، کارِ راهِ دور `voice.hear` (Whisper). `revoice_core.py` و `heard_words.py` با NMarketing بایت‌به‌بایت یکی‌اند (`tests/test_video_guard.py::SHARED`).
- `api.py`: `/api/voice-tones`، `/api/voice-tones/plan`، `/api/pages/<id>/voice-tone`، `/api/episodes/<id>/voice-tones`.

## اگر خواستید عوض کنید

- حالتِ تازه: یک `Emotion` در `catalog.EMOTIONS` (با واژه‌های هم‌معنی در `_SYNONYMS`)؛ متنِ رابطش از خودِ فهرست می‌آید.
- موتورِ گفتارِ تازه: `ENGINE_SUPPORT` + `engine_params` + پذیرشِ `tone=` در آداپتورِ `providers/tts`.
- رفتارِ کانال‌های موجود را عوض نکنید: لحنِ پیش‌فرض هش را تغییر نمی‌دهد و احساسِ فیلم‌نامه فقط با `audio.tone_from_script` اعمال می‌شود.
- لحنِ آمادهٔ تازه: یک `Preset` در `catalog.PRESETS` با همان کلید و نامِ فارسیِ لحنِ NMarketing (آزمونِ `test_ready_tones_and_intensity_steps_share_nmarketing_names`).
- صدای واقعی را خودِ برنامه روی رایانه‌ای که MOSS یا Piper دارد می‌آزماید: بررسیِ خودکارِ `voice_tone` در `instai/studio/selftest.py` (نمونه‌ها در `data/selftest/voice-tone/`).

- ۰٫۳۰ (voicech2): سرعت برای هیچ موتوری «بومی» نیست؛ همیشه `render/prosody.py` اعمالش می‌کند (Piperِ واقعی از `length_scale` پیروی نکرد). `PUT .../voice-tone` با بدنهٔ غیرِشیء ⇐ ۴۰۰.
- آزمونِ MOSSِ واقعی و «نمونهٔ مرجعِ هر احساس» روی رایانهٔ پردازش: `scripts/voicetone_moss_probe.py plan` ⇐ `tone_probe.py` روی گره ⇐ `voicetone_moss_probe.py report` (نتیجه در `docs/BENCHMARKS.md`).
- ۰٫۳۰ (اجرای واقعیِ MOSS روی رایانهٔ پردازش، ۱۲/۲۰–۲۱): `plan.BRIGHT_GAIN` (۱٫۴ برای MOSS؛ `TEMPO_GAIN` ِ ۱٫۵ در ۰٫۳۲ برداشته شد چون سرعت را دو برابرِ تنظیم می‌کرد) و `REF_POST_SHARE` (با نمونهٔ مرجع، MOSS اثرِ کاملِ پس‌پردازش را می‌گیرد). این عددها از اندازه‌گیری آمده‌اند؛ بی‌اجرای دوباره روی گره عوضشان نکنید.

- ۰٫۳۲ (voicech2-fix): `moss_level.py` روشنیِ هر اجرای MOSS را پیش از لحن به مقدارِ معمولِ همان جمله نزدیک می‌کند (`plan.bright_level` ⇐ `prosody.process(..., bright_level=)`؛ در گزارش `level_db`). گزارشِ چنداجرا: `voicetone_moss_probe.py plan --neutral-takes N` و `summary --reports ...`؛ حکم روی میانه است.
