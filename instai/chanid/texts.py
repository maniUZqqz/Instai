"""مقایسهٔ متنِ فارسی/انگلیسی برای هویتِ کانال: یکدست‌سازی (نیم‌فاصله، «ي/ك»، ارقام، حروفِ کوچک)، پیدا کردنِ یک واژه یا عبارت در متن (آغازِ واژه، تا «ورزش» در «ورزشی» هم پیدا شود)، شمارشِ پوششِ فهرستِ کلیدواژه‌ها و تشخیصِ زبانِ یک متن.

Persian / English text matching for the channel identity: folding (ZWNJ, Arabic letters, digits, case), finding a word or phrase in a text (at the START of a word, so «ورزش» also
finds «ورزشی»), counting how many keywords a text covers, and a rough language detector.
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


def _term_re(term: str) -> re.Pattern | None:
    """الگوی جست‌وجو برای یک واژه یا عبارت: آغازِ واژه؛ واژهٔ کوتاه‌تر از ۳ حرف باید کامل باشد."""
    t = fold(term)
    if not t:
        return None
    esc = re.escape(t).replace(r"\ ", r"\s+")
    end = r"(?!\w)" if len(t) < 3 else ""
    return re.compile(r"(?<!\w)" + esc + end)


def find_terms(text: str, terms: list[str]) -> list[str]:
    """کدام یک از `terms` در `text` هست؟ (به ترتیبِ ورودی، بدونِ تکرار)"""
    hay = fold(text)
    found: list[str] = []
    for term in terms:
        rx = _term_re(term)
        if rx and rx.search(hay) and term not in found:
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
