# instai/providers/ — آداپتورها

رابط به سرویس‌های بیرونی: مدل‌های متن، ComfyUI و موتورهای صدا.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `base.py`: `TextProvider`، `ProviderError`؛ `registry.py`: ارائه‌دهندهٔ فعال؛ `ollama.py`، `openai_compat.py`، `fake.py`.
- `comfy/`: مشتری، راه‌انداز، گردش‌کارهای نسخه‌دار (`workflows.py` + `templates/`).
- `tts/`: موتورهای گفتار (MOSS، Piper، Pocket، Edge)؛ `audio/`: افکت و موسیقی و سرویس‌های صدا.
- `tts/__init__.py`: هر آداپتورِ گفتار `synthesize(..., tone=)` را می‌پذیرد؛ فقط موتورهای `accepts_tone` پارامترهای بومیِ لحن (Piper: length_scale/noise، Edge: rate/pitch/volume، MOSS: temperature) را می‌گیرند.

## اگر خواستید عوض کنید

- گردش‌کارِ تازه: ردیف در `comfy/workflows.py` + الگوی JSON در `comfy/templates/` + مانیفست و مجوز.
- موتورِ گفتارِ تازه: کلاسِ `TTSProvider` در `tts/__init__.py`.
