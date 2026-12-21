# scripts/ — اسکریپت‌ها

راه‌اندازی، به‌روزرسانی، دانلودِ مدل، ساختِ UI و ابزارهای مستندسازی.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `bootstrap.py`، `self_update.py`، `apply_update.py`، `download_models.py`، `setup_remotion.py`، `autostart.py`، `build_ui.py`.
- `voicetone_moss_probe.py`: آزمونِ لحن روی MOSS-TTSِ واقعیِ رایانهٔ پردازش (`plan` نمونهٔ مرجعِ هر احساس و طرح را می‌سازد، `report` خروجیِ گره را با همان پس‌پردازشِ تولیدی می‌سنجد؛ ۰٫۳۰).
- `docs_tool.py`، `docs_ts.mjs`، `check_comments_only.py`، `gen_files_doc.py`: ابزارهای مستندسازی (هیچ‌کدام رفتارِ برنامه را عوض نمی‌کنند).

## اگر خواستید عوض کنید

- پوشهٔ ریشهٔ `tools/` مالِ رایانهٔ مالک است و در به‌روزرسانی دست نمی‌خورد؛ ابزارهای مخزن به همین دلیل اینجا هستند.
