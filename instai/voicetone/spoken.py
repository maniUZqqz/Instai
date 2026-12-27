"""متنِ «گفتاری»: عدد، قیمت، تاریخ، ساعت، تلفن و کد پیش از رفتن به موتورِ صدای فارسی به حروف نوشته می‌شوند («۰۹۱۲…» شماره خوانده می‌شود، نه «نهصد و دوازده میلیون»).
فقط برای آنچه گفته می‌شود؛ متنِ زیرنویس و روایت دست نمی‌خورد. فراخوان: `voicetone/speak.speak_line` (تنها راهِ ساختِ هر خطِ گفتار).

What is SPOKEN: numbers, prices, dates, times, phone numbers and codes are written out as Persian words before the text reaches the voice engine.
Captions and the stored narration keep the digits.

SOURCE: the passes below the «ported» line are copied from NMarketing:backend/services/audio/fa_pron/normalize.py (split_glued_digits ... spell_numbers),
and the leading-zero rule from NMarketing:backend/services/audio/lexicon.py spell_numbers_in. Keep them in step.
"""
from __future__ import annotations

import re

from . import numwords
from .numwords import cardinal, ordinal, to_ascii_digits

ZWNJ = "\u200c"
_PERSIAN = re.compile("[آ-یپچژگ]")
#: a model or product code written in Latin letters («MP4», «A52», «3D») is a name, not a number
_LATIN_CODE = re.compile(r"(?<![A-Za-z0-9])(?:[A-Za-z]+-?\d[A-Za-z0-9\-]*|\d[Dd](?![A-Za-z0-9]))")
#: a code that starts with zero («کد ۰۴۵۰») is read digit by digit; a decimal, a time or a date is left to its own reader
_LEADING_ZERO = re.compile(r"(?<!\d)(?<!\d[.,/:])0\d+(?!\d)(?![.,/:]\d)")


def spoken_text(text: str, language: str = "fa") -> str:
    """متنی که باید «گفته» شود: اگر زبان فارسی است و رقم دارد، عدد/قیمت/تاریخ/ساعت/تلفن/کد به حروف؛ وگرنه همان متن.

    The text to be spoken: for Persian text with digits, the digits are written out; anything else is returned unchanged."""
    if not text or not (language or "").lower().startswith("fa") or not re.search(r"\d", text) or (re.search("[A-Za-z]", text) and not _PERSIAN.search(text)):
        return text
    kept: list[str] = []

    def keep(m):
        """یک کدِ لاتین را کنار می‌گذارد تا دست نخورد (جای آن نشانه‌ای بی‌رقم می‌ماند).

        Set a Latin code aside behind a marker without digits."""
        kept.append(m.group(0))
        return "\x00" + "q" * len(kept) + "\x00"

    t = _LATIN_CODE.sub(keep, to_ascii_digits(text))
    t = re.sub(r"(?<=\d)،(?=\d{3}(?!\d))", ",", t)          # «۱،۲۵۰،۰۰۰»: the Persian comma used as the thousands separator
    t = fix_dot_thousands(split_glued_digits(t))
    t = t.replace("٫", ".").replace("٬", ",")
    t = spell_phones(spell_times(spell_dates(t)))
    t = _LEADING_ZERO.sub(lambda m: numwords.digits_one_by_one(m.group(0)), t)
    t = spell_numbers(t)
    return re.sub("\x00(q+)\x00", lambda m: kept[len(m.group(1)) - 1], t)


# ------------------------------------------------------------------ ported from NMarketing fa_pron/normalize.py

# a digit glued to a Persian word («۳جلسه», «۲۰تومان», «جلسه۳»): read as two words. The ordinal endings («۱۲ام», «۳م»,
# «۱۰مین») are left alone, spell_numbers turns them into «دوازدهم».
_FA = "آ-يپچژکگی"      # Persian letters without the Arabic-Indic digits and the decimal / thousands marks that sit in between
_DIGIT_THEN_WORD = re.compile(r"(\d)(?=[" + _FA + "])(?!(?:‌?ام(?:ین)?|م(?:ین)?)(?![" + _FA + "]))")
_WORD_THEN_DIGIT = re.compile(r"(?<=[" + _FA + r"]{2})(?=\d)")


def split_glued_digits(text: str) -> str:
    """بینِ عدد و واژهٔ چسبیده به هم فاصله می‌گذارد (مثلاً «۱۰عدد» ⇒ «۱۰ عدد»)."""
    text = _DIGIT_THEN_WORD.sub(r"\1 ", text)
    return _WORD_THEN_DIGIT.sub(" ", text)


#: «۴۵۰.۰۰۰ تومان»: a dot (or the Arabic decimal mark «٫», which many keyboards type for it) between a digit and exactly three digits is the
#: thousands separator when it repeats («۱.۲۵۰.۰۰۰», «۱٫۲۰۰٫۰۰۰»), when the three digits are «000» («۴۵۰.۰۰۰») or when a price / count
#: word follows («۲.۵۰۰ تومان», «۳٫۵۰۰ تومان»); otherwise it is a decimal point («۳.۱۴۱»).
_SEP = "[.٫]"
_DOT_THOUSANDS_MULTI = re.compile(rf"(?<![\d.,/٫])(\d{{1,3}}(?:{_SEP}\d{{3}}){{2,}})(?![\d])(?!{_SEP}\d)")
_DOT_THOUSANDS_ZEROS = re.compile(rf"(?<![\d.,/٫])([1-9]\d{{0,2}}{_SEP}000)(?![\d])(?!{_SEP}\d)")
_DOT_THOUSANDS_ONE = re.compile(
    rf"(?<![\d.,/٫])([1-9]\d{{0,2}}{_SEP}\d{{3}})(?![\d])(?=\s*(?:تومان|تومن|ریال|دلار|یورو|پوند|درهم|نفر|عدد|فالوور|دنبال‌کننده|بازدید|لایک|"
    r"کالری|کیلوکالری|گام|قدم|بار|جلسه|دقیقه|ثانیه|کلمه|واژه))")


def _group(m) -> str:
    """جداکنندهٔ هزارگان (نقطه یا ٫) را به «,» استاندارد می‌کند."""
    return m.group(1).replace(".", ",").replace("٫", ",")


def fix_dot_thousands(text: str) -> str:
    """عددهایی مثل «۱.۵۰۰.۰۰۰» را که نقطه جداکنندهٔ هزارگان است نه اعشار، به «,» اصلاح می‌کند."""
    text = _DOT_THOUSANDS_MULTI.sub(_group, text)
    text = _DOT_THOUSANDS_ZEROS.sub(_group, text)
    return _DOT_THOUSANDS_ONE.sub(_group, text)


# ------------------------------------------------------------------ names

JALALI_MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان",
                 "آذر", "دی", "بهمن", "اسفند"]
GREGORIAN_MONTHS = ["ژانویه", "فوریه", "مارس", "آوریل", "مه", "ژوئن", "ژوئیه", "اوت",
                    "سپتامبر", "اکتبر", "نوامبر", "دسامبر"]
_MONTH_ALT = "|".join(JALALI_MONTHS + GREGORIAN_MONTHS)


def _jalali_days(month: int, year: int) -> int:
    """شمارِ روزهای یک ماهِ شمسی (۳۱/۳۰/۲۹ یا ۳۰ با کبیسه)."""
    if month <= 6:
        return 31
    if month <= 11:
        return 30
    return 30 if year % 33 in (1, 5, 9, 13, 17, 22, 26, 30) else 29


def _valid_date(y: int, m: int, d: int) -> str | None:
    """اگر `(y, m, d)` تاریخِ شمسیِ معتبر (۱۳۰۰–۱۴۹۹) باشد نوعش را می‌دهد، وگرنه None."""
    if 1300 <= y <= 1499:
        if 1 <= m <= 12 and 1 <= d <= _jalali_days(m, y):
            return "j"
    elif 1900 <= y <= 2100:
        if 1 <= m <= 12 and 1 <= d <= 31:
            return "g"
    return None


KASRA = "ِ"


def _say_date(y: int, m: int, d: int, kind: str) -> str:
    """«۱۴۰۵/۰۸/۲۶» -> «بیست و ششم آبانِ هزار و چهارصد و پنج»: the month is linked to the year by an ezafe, written as the kasra the
    pronunciation layer reads as one (a plain «آبان هزار» is two nouns side by side)."""
    months = JALALI_MONTHS if kind == "j" else GREGORIAN_MONTHS
    return f"{ordinal(d, first_as_aval=False)} {months[m - 1]}{KASRA} {cardinal(y)}"


#: English month names (a capital first letter, so «may» / «mar» the words stay words) -> the Persian month name
_EN_MONTH_FA = {
    "jan": "ژانویه", "feb": "فوریه", "mar": "مارس", "apr": "آوریل", "may": "مه", "jun": "ژوئن", "jul": "ژوئیه", "aug": "اوت",
    "sep": "سپتامبر", "oct": "اکتبر", "nov": "نوامبر", "dec": "دسامبر",
}
_EN_MONTH = (r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|"
             r"Nov(?:ember)?|Dec(?:ember)?)")
_EN_DATE_MD = re.compile(rf"(?<![A-Za-z]){_EN_MONTH}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?(?![\d])")
_EN_DATE_DM = re.compile(rf"(?<![\d.])(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_EN_MONTH}\.?(?:,?\s+(\d{{4}}))?(?![\dA-Za-z])")


def _en_date(month: str, day: str, year: str | None) -> str:
    """«Nov», «18», «2026» -> «18 نوامبر 2026» (digits stay: the textual date pass above reads them next)."""
    if not 1 <= int(day) <= 31:
        return f"{month} {day}" + (f" {year}" if year else "")
    out = f"{int(day)} {_EN_MONTH_FA[month[:3].lower()]}"
    return out + (f" {year}" if year else "")


_DATE_YMD = re.compile(r"(?<![\d./])(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})(?![\d/]|\.\d)")
_DATE_DMY = re.compile(r"(?<![\d./])(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})(?![\d/]|\.\d)")


def spell_dates(text: str) -> str:
    """تاریخ‌ها (۱۴۰۵/۰۸/۲۳، ۲۳/۸/۱۴۰۵، «۲۳ آبان ۱۴۰۵») را به عبارتِ گفتاریِ فارسی تبدیل می‌کند."""
    def ymd(m):
        """الگوی سال/ماه/روز ⇒ گفتاری (یا بدونِ تغییر اگر تاریخ معتبر نبود)."""
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        kind = _valid_date(y, mo, d)
        return _say_date(y, mo, d, kind) if kind else m.group(0)

    def dmy(m):
        """الگوی روز/ماه/سال ⇒ گفتاری."""
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        kind = _valid_date(y, mo, d)
        return _say_date(y, mo, d, kind) if kind else m.group(0)

    text = _DATE_YMD.sub(ymd, text)
    text = _DATE_DMY.sub(dmy, text)
    # «Nov 18», «November 18th, 2026», «18 Nov 2026»: English month names become «۱۸ نوامبر [۲۰۲۶]», read below like any dated line
    text = _EN_DATE_MD.sub(lambda m: _en_date(m.group(1), m.group(2), m.group(3)), text)
    text = _EN_DATE_DM.sub(lambda m: _en_date(m.group(2), m.group(1), m.group(3)), text)

    # «۲۶ آبان ۱۴۰۵» and «۲۶ آبان»
    def textual(m):
        """الگوی «روز + نامِ ماه + سال» ⇒ گفتاری."""
        d = int(m.group(1))
        year = m.group(3)
        out = f"{ordinal(d, first_as_aval=False)} {m.group(2)}"
        if year:
            out += f"{KASRA} {cardinal(int(year))}"
        return out

    text = re.sub(rf"(?<![\d])(\d{{1,2}})\s+({_MONTH_ALT})(?:\s+(\d{{4}}))?(?![\d])", textual, text)
    return text


# ------------------------------------------------------------------ times

_TIME = re.compile(r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?![\d:])")


def spell_times(text: str) -> str:
    """ساعت‌ها (۱۴:۳۰) را به گفتارِ فارسی تبدیل می‌کند."""
    def rep(m):
        """یک تطبیق را (با توجه به متنِ پیشین) به گفتار تبدیل می‌کند."""
        start = m.start()
        before = text[max(0, start - 6):start]
        h, mi, s = int(m.group(1)), int(m.group(2)), m.group(3)
        out = cardinal(h)
        if mi:
            out += f" و {cardinal(mi)} دقیقه"
        if s and int(s):
            out += f" و {cardinal(int(s))} ثانیه"
        if "ساعت" not in before:
            out = "ساعت " + out
        return out

    return _TIME.sub(rep, text)


# ------------------------------------------------------------------ phones

_MOBILE = re.compile(r"(?<![\d])(?:\+98|0098|98|0)[\s\-]?(9\d{2})[\s\-]?(\d{3})[\s\-]?(\d{2})[\s\-]?(\d{2})(?![\d])")
_LANDLINE = re.compile(r"(?<![\d])0(\d{2})[\s\-]?(\d{8})(?![\d])")
_CARD = re.compile(r"(?<![\d])(\d{4})[\s\-](\d{4})[\s\-](\d{4})[\s\-](\d{4})(?![\d])")
_LONG_DIGITS = re.compile(r"(?<![\d.,])\d{11,}(?![\d])")


def _three(s: str) -> str:
    """عددِ سه‌رقمی را به حروف می‌نویسد."""
    return cardinal(int(s))


def spell_phones(text: str) -> str:
    """شماره‌های موبایل، ثابت، کارت و رشتهٔ رقمِ بلند را رقم‌به‌رقم/گروهی می‌خواند."""
    def mobile(m):
        """موبایل: پیش‌شمارهٔ کشور («+98») به‌صورتِ عدد و شمارهٔ ملی با «صفر»."""
        a, b, c, d = m.group(1), m.group(2), m.group(3), m.group(4)
        # «+98 912 ...»: the country code is said as a number («نود و هشت»); only the national form starts with «صفر»
        head = "نود و هشت،" if re.match(r"(?:\+98|0098|98)", m.group(0)) else "صفر"
        return f"{head} {_three(a)}، {_three(b)}، {cardinal(int(c)) if c[0] != '0' else numwords.digits_one_by_one(c)}، " \
               f"{cardinal(int(d)) if d[0] != '0' else numwords.digits_one_by_one(d)}،"

    def landline(m):
        """تلفنِ ثابت: پیش‌شماره + چهار جفت‌رقم."""
        area, num = m.group(1), m.group(2)
        pairs = [num[i:i + 2] for i in range(0, 8, 2)]
        spoken = "، ".join(cardinal(int(p)) if p[0] != "0" else numwords.digits_one_by_one(p) for p in pairs)
        return f"صفر {cardinal(int(area))}، {spoken}،"

    def card(m):
        """شمارهٔ کارت: چهار گروهِ چهاررقمی با «،» بینشان."""
        return "، ".join(numwords.digits_one_by_one(g) for g in m.groups()) + "،"

    def long_digits(m):
        """رشتهٔ رقمیِ بلند را چهارتا‌چهارتا می‌خواند."""
        return numwords.digits_one_by_one(m.group(0), group=4) + "،"

    text = _CARD.sub(card, text)
    text = _MOBILE.sub(mobile, text)
    text = _LANDLINE.sub(landline, text)
    text = _LONG_DIGITS.sub(long_digits, text)
    return text


UNITS_EN = {
    "kg": "کیلوگرم", "g": "گرم", "mg": "میلی‌گرم", "km": "کیلومتر", "m": "متر",
    "cm": "سانتی‌متر", "mm": "میلی‌متر", "ml": "میلی‌لیتر", "l": "لیتر", "lit": "لیتر",
    "kcal": "کیلوکالری", "cal": "کالری", "gb": "گیگابایت", "mb": "مگابایت",
    "kb": "کیلوبایت", "tb": "ترابایت", "hz": "هرتز", "khz": "کیلوهرتز", "mhz": "مگاهرتز",
    "ghz": "گیگاهرتز", "kw": "کیلووات", "w": "وات", "v": "ولت", "min": "دقیقه",
    "h": "ساعت", "hr": "ساعت", "hrs": "ساعت", "s": "ثانیه", "sec": "ثانیه",
    "bpm": "ضربه در دقیقه", "rpm": "دور در دقیقه", "mph": "مایل در ساعت",
    "km/h": "کیلومتر بر ساعت", "m/s": "متر بر ثانیه", "kmh": "کیلومتر بر ساعت",
    "px": "پیکسل", "fps": "فریم بر ثانیه", "usd": "دلار", "eur": "یورو",
    "rep": "تکرار", "reps": "تکرار", "set": "ست", "sets": "ست",
}
_UNIT_RE = "|".join(sorted((re.escape(k) for k in UNITS_EN), key=len, reverse=True))

SYMBOL_UNITS = {"°C": "درجه سانتی‌گراد", "℃": "درجه سانتی‌گراد", "°F": "درجه فارنهایت",
                "°": "درجه", "m²": "متر مربع", "m2": "متر مربع", "km²": "کیلومتر مربع"}

CURRENCY_BEFORE = {"$": "دلار", "€": "یورو", "£": "پوند", "﷼": "ریال", "¥": "ین"}

_NUM = r"\d+(?:[.,٬]\d+)*"
_ORD_FA = re.compile(r"(?<![\d.])(\d+)(?:‌?ام(?:ین)?|م(?:ین)?|[ ]مین|[ ]امین)(?![آ-یA-Za-z\d])")
_ORD_EN = re.compile(r"(?<![\d.])(\d+)(?:st|nd|rd|th)\b", re.I)
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|٪)|(?:%|٪)\s*(\d+(?:\.\d+)?)")
_RANGE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*[\-–—]\s*(\d+(?:\.\d+)?)(?![\d])")
_TIMES = re.compile(r"(?<![\d.])(\d+)\s*[x×]\s*(\d+)(?![\d])", re.I)
_TIMES_SPACED = re.compile(r"(?<=[A-Za-z؀-ۿ])\s+[x×]\s+(?=\d)")
_PLUS_AFTER = re.compile(r"(?<![\d.])(\d+)\+(?![\d\w])")
_FRACTION = re.compile(r"(?<![\d./])(\d{1,3})/(\d{1,3})(?![\d/])")
_KMB = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s?([kKmM])(?![A-Za-z\d])")
_CURR_BEFORE = re.compile(r"([$€£﷼¥])\s?(\d+(?:[.,٬]\d+)*)")
_CURR_AFTER = re.compile(r"(\d+(?:[.,٬]\d+)*)\s?([$€£﷼¥])")
_UNIT_AFTER = re.compile(rf"(?<![\d.])(\d+(?:\.\d+)?)\s?(°C|℃|°F|km²|m²|m2|{_UNIT_RE})(?![A-Za-z0-9])", re.I)
_THOUSANDS = re.compile(r"(?<![\d.,])\d{1,3}(?:[,٬]\d{3})+(?![\d])(?!\.\d)")
_DECIMAL = re.compile(r"(?<![\d.])(\d+)[.٫](\d+)(?![\d.])")
_BARE = re.compile(r"(?<![\d.])\d+(?![\d])")


def _num_to_words(s: str) -> str:
    """'1,250,000' / '12' / '3.5' -> words."""
    s = s.replace(",", "").replace("٬", "")
    if "." in s or "٫" in s:
        ip, fp = re.split(r"[.٫]", s, maxsplit=1)
        return numwords.decimal(int(ip or 0), fp)
    return cardinal(int(s))


#: «۹۹۰/۰۰۰ تومان» (a slash as the thousands separator): only when the last group is «000» or a price word follows.
_SLASH_THOUSANDS = re.compile(
    r"(?<![\d/])(\d{1,3})/(\d{3})(?![\d/])(?=(?<=000)|\s*(?:تومان|تومن|ریال|دلار|یورو))")
#: «۲۴/۷» (support «24/7»): said as what it means.
_ALL_DAY = re.compile(r"(?<![\d/.])(?:24/7|7/24)(?![\d/])")
#: «-۵ کیلو»: a minus sign in front of a number (not a range «۵-۱۰», not a dash between words «برنامه - ۵ روز»).
_MINUS = re.compile(r"(?<![\w)\]])[-−](?=\d)")
#: «4G», «5G» (mobile network) and «4K» (picture size) are letter names, not grams / thousands.
_NETWORK_G = re.compile(r"(?<![\d.\w])([3-6])\s?G(?![A-Za-z0-9])")
_PICTURE_K = re.compile(r"(?<![\d.\w])([248])\s?[kK](?![A-Za-z0-9])")
#: «۲٫۵ میلیون» -> «دو و نیم میلیون» (and «۰٫۵ ساعت» -> «نیم ساعت»): a half before a quantity word is said «N و نیم».
_QUANT_FA = ("میلیون|میلیارد|هزار|ساعت|دقیقه|ثانیه|روز|هفته|ماه|سال|کیلو|کیلوگرم|گرم|متر|سانتی‌متر|لیتر|میلی‌لیتر|تومان|ریال|دلار|"
             "یورو|درصد|ست|تکرار|عدد|نفر|بار|جلسه|وعده|لیوان|قاشق|کالری|کیلوکالری|کیلومتر|مایل|قدم|گام")
_HALF_FA = re.compile(rf"(?<![\d.])(\d+)\.5(?!\d)(?=\s+(?:{_QUANT_FA})(?![آ-ی]))")
_HALF_UNIT = re.compile(rf"(?<![\d.])(\d+)\.5(?!\d)\s?(°C|℃|°F|km²|m²|m2|{_UNIT_RE})(?![A-Za-z0-9])", re.I)


#: «۲/۵ کیلو» (a slash typed as the decimal mark, common in Persian text): a decimal when a unit follows and it cannot be a plain
#: fraction («۱/۲ کیلو» stays one half, «۳/۴ لیتر» three quarters): the numerator is not smaller than the denominator, or the denominator
#: is a digit from 5 up, or it has two digits.
_SLASH_DECIMAL = re.compile(
    rf"(?<![\d/.])(\d{{1,3}})/(\d{{1,2}})(?![\d/])(?=\s*(?:(?:{_QUANT_FA})(?![آ-ی])|(?:{_UNIT_RE})(?![A-Za-z0-9])))", re.I)


def _slash_decimal(m) -> str:
    """کسرِ «۱/۲» یا اعشارِ نوشته‌شده با اسلش را به گفتار (نیم، یک‌دوم، …) برمی‌گرداند؛ مواردِ نامعتبر
    بدونِ تغییر.
    """
    num, den = m.group(1), m.group(2)
    if int(num) >= int(den) or int(den) >= 5 or len(den) == 2:
        return f"{num}.{den}"
    return m.group(0)


#: «۱ ۱/۲ اینچ» (سایزِ لوله و آبپاش): عددِ درست و کسر با هم یک عددند ⇒ «یک و نیم اینچ»؛ «۱/۲ اینچ» ⇒ «نیم اینچ»
_MIXED = re.compile(r"(?<![\d./])(\d{1,3})(?:\s+(?:و\s+)?|-)(1/2|1/4|3/4)(?![\d/])")
_HALF_INCH = re.compile(r"(?<![\d./])1/2(?=\s*(?:اینچ|\"|″))")
_QUARTERS = {"1/2": "نیم", "1/4": "یک چهارم", "3/4": "سه چهارم"}


def _half(n: str) -> str:
    """«نیم» یا «n و نیم»."""
    return "نیم" if int(n) == 0 else f"{cardinal(int(n))} و نیم"


def spell_numbers(text: str) -> str:
    """Prices, units, ordinals, percentages, ranges, fractions, decimals and plain numbers."""
    text = _TIMES_SPACED.sub(" در ", text)       # «۴ ست × ۱۲ تکرار», «4 sets x 12 reps» (a word before the sign): said «در», like the unspaced «۴×۱۲»; first, before the units eat the digits
    text = _NETWORK_G.sub(lambda m: f"{cardinal(int(m.group(1)))} جی ", text)
    text = _PICTURE_K.sub(lambda m: f"{cardinal(int(m.group(1)))} کی ", text)
    text = _SLASH_THOUSANDS.sub(lambda m: f"{m.group(1)},{m.group(2)}", text)
    text = _ALL_DAY.sub(" بیست و چهار ساعته و هفت روز هفته ", text)
    text = _MIXED.sub(lambda m: f"{cardinal(int(m.group(1)))} و {_QUARTERS[m.group(2)]}", text)
    text = _HALF_INCH.sub("نیم", text)
    text = _SLASH_DECIMAL.sub(_slash_decimal, text)
    text = _MINUS.sub("منفی ", text)
    text = _CURR_BEFORE.sub(lambda m: f"{_num_to_words(m.group(2))} {CURRENCY_BEFORE[m.group(1)]}", text)
    text = _CURR_AFTER.sub(lambda m: f"{_num_to_words(m.group(1))} {CURRENCY_BEFORE[m.group(2)]}", text)
    text = _PERCENT.sub(lambda m: f"{_num_to_words(m.group(1) or m.group(2))} درصد", text)

    def kmb(m):
        """عددهای با پسوندِ K/M (مثل «۲k») را به هزار/میلیون تبدیل می‌کند."""
        n, suf = m.group(1), m.group(2).lower()
        mult = 1000 if suf == "k" else 1_000_000
        try:
            val = round(float(n) * mult)
        except ValueError:
            return m.group(0)
        return cardinal(val)

    text = _KMB.sub(kmb, text)
    text = _HALF_UNIT.sub(lambda m: f"{_half(m.group(1))} {SYMBOL_UNITS.get(m.group(2)) or SYMBOL_UNITS.get(m.group(2).replace('2', '²')) or UNITS_EN.get(m.group(2).lower(), m.group(2))}", text)
    text = _HALF_FA.sub(lambda m: _half(m.group(1)), text)

    def unit(m):
        """عدد + واحد (kg، %، …) را به «عدد + نامِ فارسیِ واحد» تبدیل می‌کند."""
        n, u = m.group(1), m.group(2)
        word = SYMBOL_UNITS.get(u) or SYMBOL_UNITS.get(u.replace("2", "²")) or UNITS_EN.get(u.lower(), u)
        return f"{_num_to_words(n)} {word}"

    text = _UNIT_AFTER.sub(unit, text)
    text = _ORD_EN.sub(lambda m: ordinal(int(m.group(1))), text)
    text = _ORD_FA.sub(lambda m: ordinal(int(m.group(1))) + ("ین" if m.group(0).endswith("ین") else ""), text)
    text = _TIMES.sub(lambda m: f"{cardinal(int(m.group(1)))} در {cardinal(int(m.group(2)))}", text)
    text = text.replace("×", " در ")
    text = _RANGE.sub(lambda m: f"{_num_to_words(m.group(1))} تا {_num_to_words(m.group(2))}", text)
    text = _PLUS_AFTER.sub(lambda m: f"{cardinal(int(m.group(1)))} به بالا", text)
    text = _FRACTION.sub(lambda m: numwords.fraction(int(m.group(1)), int(m.group(2))), text)
    text = _THOUSANDS.sub(lambda m: _num_to_words(m.group(0)), text)
    text = _DECIMAL.sub(lambda m: numwords.decimal(int(m.group(1)), m.group(2)), text)
    text = _BARE.sub(lambda m: cardinal(int(m.group(0))) if len(m.group(0)) <= 15
                     else numwords.digits_one_by_one(m.group(0), group=4), text)
    return text
