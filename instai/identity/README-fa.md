# instai/identity/ — هویتِ شخصیت

قفلِ هویت، استراتژی‌های ثبات، آدمکِ چوبی و بررسیِ ثبات.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `service.py`: هویت‌ها برای نما؛ `strategies.py`: ترتیبِ قدرتِ استراتژی‌ها؛ `stickshots.py`؛ `check.py`؛ `cast.py`.

## اگر خواستید عوض کنید

- استراتژیِ تازه: `strategies.py` + شرطِ قابلِ‌اجرا + استفاده در `service._plan`.
