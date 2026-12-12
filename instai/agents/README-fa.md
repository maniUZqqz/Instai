# instai/agents/ — عامل‌های LLM

نقش‌های عاملِ متنی با خروجیِ JSON اعتبارسنجی‌شده.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `runner.py`: `call_json` (بپرس، تعمیر، اعتبارسنجی، تکرار)؛ `llm.py`: مدلِ متنِ هر صفحه و گروهِ وظیفه.
- `roles.py`، `studio_roles.py`، `pipeline_roles.py`: نقش‌ها؛ `schemas.py`، `*_schemas.py`: schemaها؛ `*_fake.py`: خروجیِ جعلی.
- `runner.call_json` اگر `meta["identity_brief"]` باشد (متنِ هویتِ کانال از `instai/chanid/brief.py`) آن را به پرامپتِ سیستمیِ هر نقش اضافه می‌کند؛ متای تازه باید با `brief.attach(meta, page)` ساخته شود.

## اگر خواستید عوض کنید

- نقشِ تازه: تابع در یکی از `*roles.py` + schema + خروجیِ جعلی (برای آزمون و حالتِ نمایشی).
