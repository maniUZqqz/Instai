# instai/motion_plan/ — برنامهٔ صحنه

موتورِ برنامهٔ صحنه برای نماهای موشن‌گرافیک (مؤلفه + JSON + بازرسی + نقد).

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `components.py`، `specs.py`، `timeline.py`؛ `fallback.py` (بدونِ مدل)؛ `patch.py`، `plans.py`؛ `qa.py`، `critique.py`؛ `shots.py`.

## اگر خواستید عوض کنید

- مؤلفهٔ تازه: `components.py` + `remotion/src/components/` (`defs.ts`، `registry.ts`، ...)؛ آزمونِ تطابق هر دو را می‌سنجد.
