# instai/styles/ — سبک و تم

کتابخانهٔ سبک‌ها و تم‌ها (داخلی در کد + مالک در دیتابیس).

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `library.py`: فهرست، کپی، ویرایش، صدور/ورود، ساختِ پرامپت؛ `builtin_*.py`، `styles_more.py`: داده؛ `schema.py`: واژگان.
- `previews.py`، `preview_svg.py`: نمونه‌تصویر؛ `aliases.py`: نام‌های جست‌وجو.

## اگر خواستید عوض کنید

- سبکِ تازه: ورودی در `styles_more.py` (بدونِ نامِ استودیو/هنرمند/برند).
- واژگانِ حرکتِ تازه ⇐ `remotion/src/kit/motion.ts` هم.
