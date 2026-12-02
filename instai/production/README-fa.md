# instai/production/ — خطِ تولید

تولیدِ قسمت از کیفریم تا مونتاژ، قهرمان‌شات‌ها، LoRA، بازگرفت، میکس، ریگ، خودکارسازی.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `pipeline.py`: چه کم است ⇐ کدام کار بعدی؛ `automation.py`: سطح‌ها، بودجه، پنجرهٔ رندر؛ `hero.py`، `lora.py`، `retakes.py`، `mixing.py`.
- `api_*.py`: APIها؛ `models.py`؛ `voices.py`، `captions.py`، `deliveryqc.py`، `fallbacks.py`.

## اگر خواستید عوض کنید

- گامِ تازهٔ تولید: `pipeline.py` (+ هش ورودی) و handler در `jobs/handlers/prod.py`.
