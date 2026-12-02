# instai/ — برنامهٔ Django

همهٔ کدِ پایتونِ InstAI: تنظیمات، مسیریابی، سرورِ محلی و زیربرنامه‌ها.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `settings.py`: تنظیمات و `INSTALLED_APPS`؛ `urls.py` و `api.py`: مسیرها؛ `serve.py`: سرورِ waitress؛ `wsgi.py`.
- `lan.py`: دروازهٔ شبکهٔ محلی (فقط `/api/worker/`).
- `version.py`: نسخه از فایلِ `VERSION`؛ `envfile.py`: خواندن/نوشتنِ `.env`.

## اگر خواستید عوض کنید

- زیربرنامهٔ تازه: پوشهٔ تازه + `INSTALLED_APPS` + یک خط در `api.py`.
- آدرسِ تازه: `<app>/api.py` ی همان برنامه.
