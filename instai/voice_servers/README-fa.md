# instai/voice_servers/ — سرورهای صدا

سرورهای کوچکِ صدای محلی (MOSS-TTS، MOSS-SFX، ACE-Step) با پروتکلِ `/health` + `/run`.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `_common.py`: کلاسِ `Worker` و `serve()`؛ هر موتور یک فایل.
- `voice_pitch.py`: زیر و بمیِ گفتار را می‌سنجد و قدرتِ لایهٔ فارسیِ MOSS را از روی صاحبِ صدا انتخاب می‌کند تا صدای مرد مردانه بماند. همین فایل، بایت‌به‌بایت، در NM (`processing/audio/voice_pitch.py`) هست؛ هر دو را با هم عوض کنید (`tests/test_video_guard.py` برابری را می‌سنجد). وقتی گوشِ گوینده روشن است، خودِ برنامه قدرت را می‌فرستد (`instai/voicetone/hear.py`، `PERSON_TAKES`): اول ۰٫۵، بعد ۰٫۶۵ و ۰٫۸، تا کلونِ هر کس شبیهِ خودش بماند، نه شبیهِ «مانا».
- `asr_pieces.py` و `asr_worker.py`: شنیدنِ ضبط (faster-whisper). بلندیِ ضبط یکدست و سرِ مکث‌ها بریده می‌شود و هر تکه جدا شنیده می‌شود، چون مدل جملهٔ آرامِ کنارِ جملهٔ بلند را بی‌صدا رد می‌کند. بعد `voicetone/respell.py` املای هم‌آواها را با مدلِ متن درست می‌کند و فقط واژهٔ هم‌صدا را می‌پذیرد؛ نفی، عدد و زمانِ فعل عوض نمی‌شود. سنجش روی ۲۰ جملهٔ واقعیِ FLEURS (زن و مرد، ۵ دقیقه، بلندیِ صداها تا ۲۵ دسی‌بل متفاوت، ۴۱۴ واژه؛ نیم‌فاصلهٔ جاافتاده هم غلط شمرده شده): راهِ قبلی ۴ جمله را اصلاً نمی‌نوشت و ۴۵٫۹٪ واژه و ۲۵٫۹٪ حرف غلط بود؛ تکه‌به‌تکه هیچ جمله‌ای جا نماند، ۳۱٫۹٪ و ۵٫۹٪؛ با غلط‌گیر (gemma3:12b) ۱۸٫۱٪ و ۴٫۴٪. qwen3:8b تقریباً کمکی نکرد (۲۹٫۵٪). هر دو فایل در NM هم هست (`processing/asr_pieces.py`، `backend/services/editing/respell.py`).
- `acestep_server.py`: خودِ ACE-Step چک‌پوینت‌ها را فقط از `vendor/ACE-Step-1.5/checkpoints` می‌خواند، ولی Download-Models آن‌ها را در `models/acestep/checkpoints` می‌گذارد؛ برای همین `link_checkpoints` پیوند می‌سازد و `narrow_model_checks` دانلودِ خودکار وسطِ کار را می‌بندد (`INSTAI_ACESTEP_ALLOW_DOWNLOAD=1` آن را آزاد می‌کند).

## اگر خواستید عوض کنید

- راه‌اندازی در لحظهٔ نیاز: `providers/audio/services.py`.
