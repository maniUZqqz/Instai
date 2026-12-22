"""مقایسهٔ متنِ فارسی/انگلیسی برای هویتِ کانال: یکدست‌سازی (نیم‌فاصله، «ي/ك»، ارقام، حروفِ کوچک)، پیدا کردنِ یک واژه یا عبارت در متن (واژهٔ کامل با پسوندِ صرفی: «ورزش» در «ورزشی» پیدا می‌شود ولی «جنگ» در «جنگل» نه — ۰٫۳۰)، شمارشِ پوششِ فهرستِ کلیدواژه‌ها و تشخیصِ زبانِ یک متن.

Persian / English text matching for the channel identity: folding (ZWNJ, Arabic letters, digits, case), finding a word or phrase in a text (a WHOLE word, optionally with an inflection
suffix: «ورزش» finds «ورزشی», «جنگ» does not find «جنگل»), counting how many keywords a text covers, and a rough language detector.
"""
from __future__ import annotations

import re

_FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_STOP_RAW = ("و در به از که این آن را با برای یک است هست بود شد می‌شود تا هم یا اگر ولی اما پس چه چرا چگونه هر همه خود من تو ما شما او ان یه نه بر روی دیگر بسیار خیلی the a an of to in on and or for is are was be this that it with as at by from").split()


def fold(s: str) -> str:
    """متن را برای مقایسه یکدست می‌کند: حروفِ کوچک، حذفِ نیم‌فاصله و کشیده، «ي/ك» عربی ⇐ فارسی، ارقامِ فارسی/عربی ⇐ لاتین، حذفِ اعراب."""
    t = str(s or "").translate(_FA_DIGITS).lower()
    t = t.replace("‌", "").replace("ـ", "").replace("ي", "ی").replace("ك", "ک").replace("ۀ", "ه").replace("ة", "ه").replace("أ", "ا").replace("إ", "ا")
    t = re.sub(r"[ً-ٰٟ]", "", t)
    return re.sub(r"\s+", " ", t).strip()


_STOP = frozenset(fold(w) for w in _STOP_RAW)        # folded like the text it is compared with


#: پسوندهای صرفی که «همان واژه» را نگه می‌دارند: جمع، نسبت/نکره، برتر، ضمیرِ ملکی، چند پسوندِ اشتقاقیِ رایج، و پسوندهای انگلیسی.
#: نسخهٔ ۱۲/۲۰ (voicech2): پیش از این هر ادامه‌ای پذیرفته می‌شد و «جنگ» در «جنگل» پیدا می‌شد (بلوکِ نادرست)؛ حالا فقط «واژه + یکی از این‌ها».
_PLURAL = ("", "ها", "های", "هایی", "ان", "ات")
_POSS = ("", "م", "ت", "ش", "مان", "تان", "شان", "ام", "اش", "ی", "ای", "یی", "یم", "ید")
SUFFIXES = sorted(({p + q for p in _PLURAL for q in _POSS} | {"تر", "ترین", "تری", "کار", "کاران", "گر", "گری", "گاه", "ستان", "انه", "مند", "وار",
                                                            "s", "es", "ed", "ing", "er", "ers", "ly", "'s"}) - {""}, key=len, reverse=True)
#: واژه‌های مستقلی که تصادفاً شکلِ «ریشه + پسوند» دارند ولی معنایشان چیزِ دیگری است (بار ≠ باران، باز ≠ بازی، شکل ≠ شکلات، گوش ≠ گوشی).
#: ۱۲/۲۲: این‌ها هرگز با آن ریشه یکی شمرده نمی‌شوند؛ خودشان به‌عنوانِ واژهٔ جست‌وجو (و صرفِ خودشان) سرِ جای خود کار می‌کنند.
INDEPENDENT = frozenset("""باران بارانی بازی بادام درمان درمانی دفتر بستر تنها جوان جوانی تابستان تابستانی زمستان داستان داستانی ماهی کشتی رسمی
کیفی گوشی صندلی گلابی کاشی شکلات شکلاتی کلمات سلامت سلامتی امانت پایان پایانی میزان ارزان ارزانی انسان انسانی پهلوان گردان سازمان سازمانی
ساختمان ساختمانی قهرمان قهرمانی مردمان دیوانه رایانه دستگاه دستگاهی corner number flower shower tower letter""".split())
_SUFFIX_RE = "(?:" + "|".join(re.escape(x) for x in SUFFIXES) + ")?"


def _term_re(term: str) -> re.Pattern | None:
    """الگوی جست‌وجو برای یک واژه یا عبارت: واژهٔ کامل، با پسوندِ صرفیِ مجاز روی واژهٔ آخر (ورزش ⇐ ورزشی/ورزش‌ها، نه «جنگ» در «جنگل»).
    واژهٔ کوتاه‌تر از ۳ حرف باید دقیقاً کامل باشد (بی‌پسوند)."""
    t = fold(term)
    if not t:
        return None
    esc = re.escape(t).replace(r"\ ", r"\s+")
    tail = "" if len(t) < 3 else _SUFFIX_RE
    return re.compile(r"(?<!\w)" + esc + tail + r"(?!\w)")


def _same_word(term: str, found: str) -> bool:
    """آیا آنچه الگو پیدا کرد (`found`) واقعاً همان `term` با پسوندِ صرفی است؟ (۰٫۳۲)

    «م/ت/ش»ِ تکی فقط بعد از واژهٔ ۴حرفی به بالا پذیرفته است (کتابش بله؛ کار ⇏ کارت، مرد ⇏ مردم، بار ⇏ بارش) و واژهٔ مستقلِ هم‌شکل
    (`INDEPENDENT`) هرگز. ورودی: هر دو یکدست‌شده (`fold`)؛ خروجی: bool.
    Whether the match is really the term plus an inflection: a bare possessive letter needs a stem of 4+ letters; independent look-alikes never match."""
    last, got = term.split()[-1], found.split()[-1]
    if got == last:
        return True
    return got not in INDEPENDENT and (len(last) >= 4 or got[len(last):] not in ("م", "ت", "ش"))


def find_terms(text: str, terms: list[str]) -> list[str]:
    """کدام یک از `terms` در `text` هست؟ (به ترتیبِ ورودی، بدونِ تکرار)"""
    hay = fold(text)
    found: list[str] = []
    for term in terms:
        rx = _term_re(term)
        if rx and term not in found and any(_same_word(fold(term), m.group(0)) for m in rx.finditer(hay)):
            found.append(term)
    return found


def has_any(text: str, terms: list[str]) -> bool:
    """True اگر دست‌کم یکی از `terms` در `text` باشد."""
    return bool(find_terms(text, terms))


def words_of(text: str, *, min_len: int = 3) -> list[str]:
    """واژه‌های معنادارِ یک متن (بدونِ حرفِ ربط و واژهٔ کوتاه) برای ساختنِ کلیدواژه."""
    return [w for w in re.findall(r"[^\W\d_]+", fold(text)) if len(w) >= min_len and w not in _STOP]


def top_words(texts: list[str], n: int = 12, *, min_count: int = 2) -> list[str]:
    """پربسامدترین واژه‌های معنادارِ چند متن (حداقل `min_count` بار)."""
    freq: dict[str, int] = {}
    for t in texts:
        for w in set(words_of(t)):
            freq[w] = freq.get(w, 0) + 1
    ranked = sorted(((c, w) for w, c in freq.items() if c >= min_count), key=lambda x: (-x[0], x[1]))
    return [w for _, w in ranked[:n]]


def language_of(text: str) -> str:
    """زبانِ غالبِ متن: «fa» اگر بیشترِ حرف‌ها عربی/فارسی است، «en» اگر لاتین، وگرنه «».

    The dominant language of a text: fa / en / '' (unknown or too short)."""
    fa = len(re.findall(r"[؀-ۿ]", text or ""))
    en = len(re.findall(r"[A-Za-z]", text or ""))
    if fa + en < 8:
        return ""
    return "fa" if fa >= en else "en"


def sentences(text: str) -> list[str]:
    """متن را به جمله‌ها (و خط‌ها) می‌شکند؛ برای حذفِ جملهٔ متخلف از کپشن."""
    parts = re.split(r"(?<=[.!؟?!…])\s+|\n+", text or "")
    return [p for p in (x.strip() for x in parts) if p]
