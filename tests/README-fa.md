# tests/ — آزمون‌ها

آزمون‌های pytest؛ همه با ارائه‌دهنده‌های جعلی و بدونِ GPU.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `conftest.py`: فیکسچرها؛ `fakes.py`: خدماتِ جعلی؛ هر `test_*.py` یک موضوع (نام را ببینید).

## اگر خواستید عوض کنید

- اجرا: `.venv\Scripts\python -m pytest -q` (علامت‌های `gpu`، `ui`، `slow`).
