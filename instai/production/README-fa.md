# instai/production/ — خطِ تولید

تولیدِ قسمت از کیفریم تا مونتاژ، قهرمان‌شات‌ها، LoRA، بازگرفت، میکس، ریگ، خودکارسازی.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `pipeline.py`: چه کم است ⇐ کدام کار بعدی؛ `automation.py`: سطح‌ها، بودجه، پنجرهٔ رندر؛ `hero.py`، `lora.py`، `retakes.py`، `mixing.py`.
- `api_*.py`: APIها؛ `models.py`؛ `voices.py`، `captions.py`، `deliveryqc.py`، `fallbacks.py`.
- لحنِ صدا: `voices.py` (نمونهٔ مرجعِ هر احساس: `save_emotion_clip`)، `pipeline.step_tts` لحنِ هر نما را از `instai/voicetone` می‌گیرد و `narration_hash` فقط برای لحنِ غیرِ پیش‌فرض عوض می‌شود.

## نگهبانِ همهٔ فریم‌ها و تعمیرِ خودکار

بعد از ساختِ هر کلیپِ Wan (`hero.make_clip` ⇐ `autofix.run`):

1. اگر نما شخصیت دارد و `consistency.check_clip` بگوید کلیپ از کی‌فریم دور شده، یک بارِ دیگر با seed ِ تازه ساخته می‌شود و نزدیک‌تر می‌ماند (به توانِ نگهبان وابسته نیست).
2. اگر رایانه‌ای توانِ `video:guard` دارد، همهٔ فریم‌ها وارسی می‌شوند: سر یا تهِ خراب ⇒ بریدن (فقط اگر نما هنوز به‌اندازهٔ مونتاژ بماند)، وسط ⇒ بازسازی میانِ دو فریمِ سالم (ماشینِ «بازگرفت»)، بیش از نیم ⇒ از نو، دو تلاشِ ناموفق ⇒ حرکتِ دوربین روی کی‌فریم. نسخهٔ تازه فقط اگر بهتر بود می‌ماند.

فقط `guard_core.ACTING_KINDS` (جهشِ تصویر، جانورِ تازه، سرِ بیرون از قاب، دستِ سوم؛ آدمِ تازه فقط در صحنهٔ بی‌آدم که InstAI فعلاً چنین علامتی ندارد) ویدیو را عوض می‌کنند؛ دست و بدن و چهره فقط ثبت می‌شوند. سابقه در `qc["autofix"]` ِ کلیپ است و یک جمله در لاگِ کار و ردیفِ «autofix» ِ کنترلِ کیفیت می‌آید. خاموش کردن: `INSTAI_VIDEO_AUTOFIX=0`.

مدل‌ها و پایتون را InstAI دانلود نمی‌کند؛ همان‌ها که NMarketing روی سیستمِ پردازش گذاشته (`<دادهٔ نود>/models/vguard`) خوانده می‌شوند (`gpu/guard.py`؛ برای پوشهٔ دیگر `INSTAI_VGUARD_DATA` و `INSTAI_VGUARD_PYTHON`).

`speaking.py`: آدمی که جملهٔ نما را می‌گوید و دیده می‌شود، در متنِ حرکت «حرف می‌زند»؛ نفرِ دیگر با دهانِ بسته گوش می‌دهد.

`guard_core.py`، `pose_match.py`، `framing.py` و `gpu/vguard_engine.py` بی‌تغییر با NMarketing مشترک‌اند (`tests/test_video_guard.py`).

## اگر خواستید عوض کنید

- گامِ تازهٔ تولید: `pipeline.py` (+ هش ورودی) و handler در `jobs/handlers/prod.py`.
