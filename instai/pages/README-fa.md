# instai/pages/ — صفحهٔ محتوایی

`ContentPage`، پروفایل‌های تنظیمات، فرمت‌ها و شخصیت‌ها.

فهرستِ کاملِ فایل‌ها با توضیحِ هر کدام: [`docs/FILES-fa.md`](../../docs/FILES-fa.md)؛ معماریِ کلی: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md).

## فایل‌های اصلی

- `models.py`، `profiles.py` (شش نوع پروفایل و پیش‌فرض‌ها)، `formats.py` (ثبتِ فرمت‌ها)، `api.py` (ذخیرهٔ پروفایلِ صدا یا قالبِ صدا، لحن را به هویتِ کانالِ هم‌گام هم می‌رساند: `chanid.service.follow_audio`).
- `profiles.DEFAULTS["audio"]["tone"]`: لحنِ پیش‌فرضِ کانال؛ `tone_from_script`: خواندنِ کلمهٔ احساسِ فیلم‌نامه (پیش‌فرض خاموش).

## اگر خواستید عوض کنید

- فرمتِ تازه: یک ورودی در `formats.FORMATS`.
- فیلدِ تازهٔ پروفایل: پیش‌فرض در `profiles.DEFAULTS`.
