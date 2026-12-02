# instai/jobs/ — صفِ کار

صفِ کارِ بادوامِ پشتِ دیتابیس (بدونِ Redis/Celery)، کارگر، handlerها و رایانهٔ دوم.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `queue.py`: ساخت، برداشتِ اتمیک، اجاره، تلاش، لغو، «انتظارِ بی‌هزینه».
- `worker.py`: کارگر (خط‌های cpu/net/gpu و تیک‌های نگهداری)؛ `context.py`: `JobContext` handlerها.
- `handlers/`: یک handler برای هر نوعِ کار؛ `registry.py`: ثبتِ handlerها.
- `workers.py`، `worker_api.py`، `api_workers.py`: رایانهٔ دوم (جفت‌سازی و API کارگر)؛ `describe.py`: توضیحِ فارسیِ هر کار.

## اگر خواستید عوض کنید

- نوعِ کارِ تازه: handler در `handlers/` + عنوانِ دو زبانه در `describe.KIND_TEXT`.
- کارِ GPUدار باید از `instai/gpu/compute.run_task` بگذرد.
