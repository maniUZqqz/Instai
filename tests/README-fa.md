# tests/ — آزمون‌ها

آزمون‌های pytest؛ همه با ارائه‌دهنده‌های جعلی و بدونِ GPU.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `conftest.py`: فیکسچرها؛ `fakes.py`: خدماتِ جعلی؛ هر `test_*.py` یک موضوع (نام را ببینید).

## اگر خواستید عوض کنید

- اجرا: `.venv\Scripts\python -m pytest -q` (علامت‌های `gpu`، `ui`، `slow`).
- `server_mode/`: آزمون‌های «حالتِ سرور» (سبک + کنترل بازدید)؛ فقط با `INSTAI_LIGHT_MODE=1 INSTAI_INSIGHT=1` و بستهٔ `nm_insight` جمع می‌شوند. `test_server_mode_launcher.py` آن‌ها را در یک pytestِ جدا اجرا می‌کند و `test_server_mode_off.py` ثابت می‌کند حالتِ عادی دست‌نخورده است.
