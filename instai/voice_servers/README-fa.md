# instai/voice_servers/ — سرورهای صدا

سرورهای کوچکِ صدای محلی (MOSS-TTS، MOSS-SFX، ACE-Step) با پروتکلِ `/health` + `/run`.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `_common.py`: کلاسِ `Worker` و `serve()`؛ هر موتور یک فایل.

## اگر خواستید عوض کنید

- راه‌اندازی در لحظهٔ نیاز: `providers/audio/services.py`.
