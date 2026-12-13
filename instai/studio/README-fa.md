# instai/studio/ — استودیو

اتاقِ توسعه، پیش‌تولید و «نردبانِ» مرحله‌ها.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `templates.py`، `services.py`، `jobs.py`: اتاقِ توسعه؛ `preprod.py`، `animatic.py`، `gates.py`: پیش‌تولید (از ۰٫۲۷ روایتِ آزمایشیِ انیماتیک با همان لحنِ روایتِ نهایی خوانده می‌شود و لحنِ غیرپیش‌فرض در `animatic_hash` است).
- `ladder*.py`: نردبان (کاتالوگِ مرحله‌ها `ladder_stages.py`)؛ `selftest.py`: خودآزمون (از ۰٫۲۷ بررسیِ GPUِ `voice_tone`: لحنِ صدا با موتورِ واقعی، نمونه‌ها در `data/selftest/voice-tone/`).

## اگر خواستید عوض کنید

- گامِ تازه در قالب: `templates.py`؛ مرحلهٔ تازهٔ نردبان: `ladder_stages.py`.
