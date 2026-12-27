"""کمک‌های کوچکِ متنِ فارسی برای بررسی‌هایی که نثرِ فارسی می‌خوانند (کپشن، هشتگ): تبدیلِ ارقام و نرمال‌سازی. برگرفته از NMarketing (`fatext`).

Small Persian-text helpers for the checks that read Persian prose (caption lint, hashtags).

SOURCE: ported from NMarketing:backend/apps/common/fatext.py (en_digits, fa_digits, normalize) @ v3.02 (c23f861), half_spaces @ v4.56; the shop-rule helpers (negated phrases, Jalali
dates) are left out.

The same sentence can be typed in several byte-different ways: Persian or Arabic-Indic or Latin digits, with or without a half-space (ZWNJ), with Arabic ي/ك from an
old keyboard, with a kasra mark. `normalize` gives the form the checks compare in; it is never shown to a person."""
from __future__ import annotations

import re

_FA_TO_EN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_EN_TO_FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

# ZWNJ, ZWJ, LRM/RLM, tatweel, and the Arabic short-vowel / kasra marks.
_STRIP = re.compile("[‌‍‎‏ـً-ٰٟ]")
_PERCENT = str.maketrans({"٪": "%"})
_LETTERS = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه"})
_SPACES = re.compile(r"\s+")


def en_digits(text: str) -> str:
    """رقم‌های فارسی و عربی‌هندی ⇐ رقم‌های ASCII.

    Persian and Arabic-Indic digits -> ASCII digits."""
    return (text or "").translate(_FA_TO_EN)


def fa_digits(text) -> str:
    """رقم‌های ASCII ⇐ رقم‌های فارسی (برای متنی که آدم می‌خواند).

    ASCII digits -> Persian digits (for text a person will read)."""
    return str(text if text is not None else "").translate(_EN_TO_FA)


def normalize(text: str) -> str:
    """شکلِ مقایسه: casefold، رقمِ ASCII، بدونِ نیم‌فاصله و اعراب، حروفِ فارسی یکسان و فاصله‌های تکی.

    A comparison form: casefolded, ASCII digits, no half-spaces or marks, Persian letters unified, single spaces."""
    t = en_digits(text or "")
    t = _STRIP.sub("", t)
    t = t.translate(_LETTERS).translate(_PERCENT)
    t = re.sub(r"(\d)\s+%", r"\1%", t)
    return _SPACES.sub(" ", t).casefold().strip()


_FA = "آ-ی"
_DETACHED_PLURAL = re.compile(rf"(?<=[{_FA}])[ ]+(ها|های|هایی|هایم|هایت|هایش|هایمان|هایتان|هایشان)(?![{_FA}\u200c])")
_DETACHED_MI = re.compile(rf"(?<![{_FA}\u200c])(ن?می)[ ]+(?=[{_FA}]{{2,}})")
_DETACHED_BEST = re.compile(rf"(?<=[{_FA}]{{2}})[ ]+ترین(?![{_FA}\u200c])")
_DETACHED_TAKING = re.compile(rf"(?<![{_FA}\u200c])(اندازه|نتیجه|تصمیم|بهره|سخت|یاد|جلو|شکل|قالب|پی|اوج|نمونه|فاصله)[ ]+(گیری|گیری‌های?|گیر)(?![{_FA}\u200c])")
# فقط با این ریشه‌ها؛ «این کار شدنی است» جمله‌ای جداست و نباید بچسبد
_DETACHED_ABLE = re.compile(rf"(?<![{_FA}\u200c])(تنظیم|تمام|فراموش|حل|تعویض|تعمیر|جدا|باز|خم|شارژ|باور|توصیف|وصف|کنترل)[ ]+(ن?شدنی|ن?کردنی)(?![{_FA}\u200c])")


#: "ضربه ای", "قطره ای", "حرفه ای" get a half space; the vocative "ای کاش" stays / با نیم‌فاصله؛ «ای کاش» و «ای دوست» ندا است
_DETACHED_EI = re.compile(rf"(?<=[{_FA}]{{2}}ه)[ ]+ای(?![{_FA}\u200c])(?!\s+(?:کاش|که|دوست|یار|خدا|جان|وای|مردم|همه))")


#: حرفِ روسی ⇐ هم‌صدای فارسی‌اش. مدلِ محلی گاهی وسطِ واژهٔ فارسی حرفِ الفبای دیگری می‌نویسد («با Чغر»، فیلم‌نامهٔ ۳۴ چغر، ۱۴۰۵/۱۰/۰۶)
_CYRILLIC = str.maketrans({
    "а": "ا", "б": "ب", "в": "و", "г": "گ", "д": "د", "е": "ه", "ё": "یو", "ж": "ژ", "з": "ز", "и": "ی", "й": "ی", "к": "ک", "л": "ل", "м": "م", "н": "ن", "о": "و", "п": "پ",
    "р": "ر", "с": "س", "т": "ت", "у": "و", "ф": "ف", "х": "خ", "ц": "تس", "ч": "چ", "ш": "ش", "щ": "ش", "ъ": "", "ы": "ی", "ь": "", "э": "ا", "ю": "یو", "я": "یا"})
_ALIEN = "\u0530-\u05ff\u0900-\u0dff\u0e00-\u0e7f\u10a0-\u10ff\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af"
_HAS_ALIEN = re.compile(f"[\u0400-\u04ff{_ALIEN}\u3000-\u303f\uff01-\uff1f]")
_CYR_AND = re.compile(rf"(?<=[{_FA}] )[иИ](?= [{_FA}])")
_CYR_IN = re.compile(rf"(?<=[{_FA}\u200c])[\u0400-\u04ff]+|[\u0400-\u04ff]+(?=[{_FA}\u200c])")
_WIDE = str.maketrans({"，": "،", "、": "،", "。": ".", "：": ":", "；": "؛", "！": "!", "？": "؟", "（": "(", "）": ")"})
_WIDE_MARK = re.compile(rf"(?<=[{_FA}۰-۹])[，、。：；！？（）]")
_ALIEN_RUN = re.compile(rf"(?<=[{_FA}])[ \u200c]?[{_ALIEN}]+|[{_ALIEN}]+[ \u200c]?(?=[{_FA}])")


def native_letters(text) -> str:
    """حرفِ الفبای دیگر در متنِ فارسی: حرفِ روسیِ وسطِ واژه به هم‌صدای فارسی‌اش برمی‌گردد («Чغر» ⇒ «چغر») و واژهٔ چینی یا هندیِ چسبیده به متنِ فارسی برداشته می‌شود.

    Foreign letters inside Persian prose: a Cyrillic letter becomes its Persian sound ("Чغر" -> «چغر»), a CJK or Indic run glued to Persian text is dropped.

    ورودی: text؛ خروجی: str (بی‌اثرِ تکرارپذیر). متنی که خودش روسی یا چینی است و لاتین دست نمی‌خورد. همهٔ جواب‌های مدلِ متن از این‌جا رد می‌شوند
    (`instai.agents.runner.extract_json`)."""
    t = str(text if text is not None else "")
    if not _HAS_ALIEN.search(t):
        return t
    t = _CYR_AND.sub("و", t)
    t = _CYR_IN.sub(lambda m: m.group(0).lower().translate(_CYRILLIC), t)
    t = _WIDE_MARK.sub(lambda m: m.group(0).translate(_WIDE), t)
    return _ALIEN_RUN.sub("", t)


def half_spaces(text) -> str:
    """نیم‌فاصلهٔ جاافتاده در متنِ نمایشی: «لوله ها» ⇒ «لوله‌ها»، «می توانید» ⇒ «می‌توانید»، «مهم ترین» ⇒ «مهم‌ترین».

    ورودی: text؛ خروجی: str (بی‌اثرِ تکرارپذیر). «تر» تنها دست نمی‌خورد («هوای تر»). مدلِ محلی گاهی این‌ها را جدا می‌نویسد و روی پوستر و فیلم
    غلطِ املایی دیده می‌شد (موشنِ ۱۰۲ اباوان، ۱۴۰۵/۱۰/۰۶)."""
    from .spelling import fix

    t = fix(text)          # غلطِ یک‌حرفیِ مدل («کشاورفی» ⇒ «کشاورزی»)
    t = _DETACHED_PLURAL.sub("\u200c\\1", t)
    t = _DETACHED_MI.sub("\\1\u200c", t)
    t = _DETACHED_EI.sub("\u200cای", _DETACHED_BEST.sub("\u200cترین", t))
    return _DETACHED_TAKING.sub("\\1\u200c\\2", _DETACHED_ABLE.sub("\\1\u200c\\2", t))
