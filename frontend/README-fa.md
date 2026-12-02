# frontend/ — رابطِ React

منبعِ رابط (React + TypeScript + Vite). خروجی در `instai/static/app` commit می‌شود.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `src/App.tsx`: مسیرها؛ `src/components/`: پوسته و اجزای مشترک؛ `src/pages/`، `pipeline/`، `lab/`، `ops/`، `covers/`، `remotion/`: صفحه‌ها؛ `src/api/`: مشتری و نوع‌ها؛ `src/i18n/`: متن‌های دو زبانه.

## اگر خواستید عوض کنید

- ساخت: `npm install` و `npm run build` (یا `python scripts/build_ui.py --force`)؛ بررسیِ نوع: `npm run typecheck`.
- هر متنِ دیدنی هم فارسی هم انگلیسی (`tests/test_i18n.py`).
