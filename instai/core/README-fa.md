# instai/core/ — زیرساخت

خطای یکسان، تنظیماتِ رابط، کشفِ سخت‌افزار و مدل‌ها، بنچمارک و لاگِ بی‌راز.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `errors.py`: شکلِ یکسانِ خطای API؛ `settings_store.py`: تنظیماتِ رابط؛ `runtime.py`: مسیرها و آدرس‌ها.
- `discovery.py` و `model_status.py`: کشفِ ComfyUI/Ollama/Piper و بارِ صفحهٔ «مدل‌ها».
- `hardware.py`، `gpu_diag.py`: سخت‌افزار و تشخیصِ «چرا GPU استفاده نمی‌شود».
- `benchmark.py`، `licences.py` (جدولِ مجوزها)، `fa_catalog*.py` (فارسی‌سازیِ کاتالوگ).

## اگر خواستید عوض کنید

- تنظیمِ تازهٔ رابط: کلید در `settings_store.py` و اعتبارسنجی در `api.py`.
- مجوزِ مدلِ تازه: ردیفی در `licences.py` و سپس `python scripts/gen_docs.py`.
- `lightmode.py` (حالتِ سبکِ سرور: `refuse()`، `mode_payload()`) و `insight.py` (اتصال به «کنترل بازدید و بازخورد مارکتینگ»: `FLOW_RULES`، middlewareها، تزریقِ اسکریپت)؛ فرمانِ `instai_insight_setup`. راهنما: `docs/SERVER-LIGHT-fa.md`.
