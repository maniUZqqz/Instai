# instai/voicetone/ — لحن و احساسِ صدا

هر گفتارِ InstAI (راوی و شخصیت‌ها) حالت (احساس)، شدت، سرعت و زیروبمی دارد؛ پیش‌فرضِ کانال، پیش‌فرضِ شخصیت و جایگزینِ هر خط/نما.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md) (بخشِ ۱۰ـد).

## فایل‌های اصلی

- `catalog.py`: ۱۴ حالت با اثرِ عددی و واژه‌های هم‌معنی (فارسی/انگلیسی)، `normalize_tone`، `merge`.
- `plan.py`: لایه‌ها ⇐ `TonePlan` ⇐ تقسیمِ کار میانِ موتور و پس‌پردازش (`ENGINE_SUPPORT`، `split_for_engine`، `engine_params`، `hash_part`، `describe`).
- `resolve.py`: خواندنِ لایه‌ها از دیتابیس (کانال، شخصیت، خطِ فیلم‌نامه، نما) و نمونه‌های مرجعِ هر احساس.
- `speak.py`: `speak_line` یک خط را با لحن می‌سازد و می‌گوید چه چیزی اعمال شد؛ پس‌پردازش در `instai/render/prosody.py`.
- `api.py`: `/api/voice-tones`، `/api/voice-tones/plan`، `/api/pages/<id>/voice-tone`، `/api/episodes/<id>/voice-tones`.

## اگر خواستید عوض کنید

- حالتِ تازه: یک `Emotion` در `catalog.EMOTIONS` (با واژه‌های هم‌معنی در `_SYNONYMS`)؛ متنِ رابطش از خودِ فهرست می‌آید.
- موتورِ گفتارِ تازه: `ENGINE_SUPPORT` + `engine_params` + پذیرشِ `tone=` در آداپتورِ `providers/tts`.
- رفتارِ کانال‌های موجود را عوض نکنید: لحنِ پیش‌فرض هش را تغییر نمی‌دهد و احساسِ فیلم‌نامه فقط با `audio.tone_from_script` اعمال می‌شود.
