# instai/gpu/ — GPU

داورِ GPU، مسیردهیِ کار به این رایانه یا رایانهٔ دوم، اجراکننده‌ها و همزیستی با NMarketing.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `arbiter.py`: یک کارِ سنگین در لحظه و بیرون‌کشیدنِ مدلِ قبلی.
- `compute.py`: `run_task`/`fan_out` و انتخابِ دستگاه؛ `executors.py`: توابعِ کارِ GPU.
- `guard.py` + `vguard_engine.py`: کارِ `video.guard` (نگهبانِ فریم‌ها، روی CPU؛ توانِ `video:guard` فقط وقتی مدل‌ها و پایتونش هست).
- `sound_fill.py`: افکتِ صدا را پیش از فرستادن می‌سنجد: صدای پیوسته‌ای (آب، باران، موتور…) که بیشترش سکوت است دوباره ساخته می‌شود و بلندی یکدست می‌شود. همان پرونده در NM: `processing/sound_fill.py`.
- `brandmark.py`: نشانِ برندی را که مدلِ ویدیو از خودش روی لباس کشیده پیدا و از همان قاب‌ها پاک می‌کند (در همان کارِ `video.guard`؛ رونوشتِ بایت‌به‌بایتِ NM `processing/brandmark.py`، **در NM ویرایش شود**).
- `capabilities.py`: توان‌های این رایانه؛ `coexist.py`، `ollama_tune.py`: همزیستی و تنظیمِ Ollama.

## اگر خواستید عوض کنید

- نوعِ کارِ GPUِ تازه: تابع در `executors.py` + ورودی در `EXECUTORS` و `OCCUPANT` (و `TASK_NEEDS` در `capabilities.py`).
