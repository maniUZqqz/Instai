# instai/story/ — سریال و قسمت

سریال، قوس، قسمت، صحنه، نما، حافظهٔ داستان و ماشینِ وضعیتِ قسمت.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `models.py`؛ `services.py`: تنها جایِ نوشتنِ خروجیِ عامل‌ها؛ `states.py`: ماشینِ وضعیت؛ `costs.py`: برآوردِ زمان؛ `api.py`.
- `Shot.tone`: جایگزینِ لحنِ همان نما (`services.update_shot`)؛ `services._guard` دروازهٔ «هویتِ کانال» را در آماده‌شدن و تأیید صدا می‌زند (`instai/chanid/guard.py`).

## اگر خواستید عوض کنید

- وضعیتِ تازه برای قسمت: `states.py` + انتقال‌ها + برچسبِ فارسی + آزمون.
