# instai/covers/ — سازندهٔ کاور

کاورِ قسمت/سریال برای پلتفرم‌ها؛ موتورِ Pillow، پس‌زمینهٔ هوشمند و ایده‌پردازی.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `engine/`: موتور (`formats.py`، `styles.py`، `render.py`، `typo.py`، `palette.py`)؛ `service.py`، `jobs.py`، `background.py`، `ideation.py`، `api.py`.

## اگر خواستید عوض کنید

- چیدمانِ تازه: تابع در `engine/styles.py` + `StyleDef` در `STYLES`؛ قالبِ تازه: `engine/formats.py`.
