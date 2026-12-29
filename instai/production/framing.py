"""اندازهٔ نما برای مدلِ عکس: «نمای نزدیک» واقعاً نزدیک کشیده شود، نه یک آدمِ تمام‌قد با همان جمله.

چرا (۱۴۰۵/۱۰/۰۸): در فیلمِ آزمایشیِ InstAI نماهای «Close-up» و «Waist-up» همه تمام‌قد آمدند. دو دلیل داشت: اندازهٔ نما وسطِ متن گم می‌شد، و جملهٔ ظاهرِ
شخصیت همیشه شلوار و کفش را می‌گفت و مدل برای نشان دادنشان عقب می‌رفت. در نمای تمام‌قد دست‌های آویزانِ عکسِ مرجع هم کنارِ دست‌های مشغول می‌آمد: مردِ چهاردست.
چطور: اندازهٔ نما از متنِ صحنه خوانده می‌شود (``kind``)، یک جملهٔ روشن برایش ساخته می‌شود (``sentence``) و لباسی که در این قاب دیده نمی‌شود از ظاهر برداشته می‌شود (``look``).
که صدا می‌زند: ``same_person`` (ساختِ شخصیتِ آماده در صحنهٔ تازه) و سازندهٔ دستورِ ویدیو (``gentle``). این فایل در NM و InstAI بایت‌به‌بایت یکی است: اول در NM عوض کنید.
"""
from __future__ import annotations

import re

#: ترتیب مهم است: «نمای نزدیک از دست‌ها» پیش از «نمای نزدیک»
_KINDS = (
    ("hands", r"\b(?:extreme )?close[- ]?up(?: shot| photo| view)? (?:of|on) (?:[\w'’]+ ){0,4}(?:hands?|fingers?)\b"),
    ("shoulder", r"\bover[- ]the[- ]shoulder\b"),
    ("close", r"\b(?:extreme )?close[- ]?up\b|\bhead[- ]and[- ]shoulders\b|\bportrait (?:shot|photo)\b"),
    ("waist", r"\bwaist[- ]?up\b|\bmedium (?:close[- ]?up|shot)\b|\bhalf[- ]body\b"),
    ("wide", r"\bwide shot\b|\bfull[- ]body\b|\blong shot\b|\bestablishing shot\b"),
)
_SAY = {
    "hands": "Framing: a very near close-up, only the two hands, the forearms and what they touch fill the picture; no face, no legs.",
    "shoulder": "Framing: seen from behind, over the shoulder: the back of the head and one shoulder are near the camera, and in front of them is what the person looks at.",
    "close": "Framing: a near close-up, the head and shoulders fill the picture and the lower edge of the picture cuts the body at the chest; the hands are seen only if they hold something; the legs and feet are outside the picture.",
    "waist": "Framing: from the waist up, near the camera, the person fills most of the picture and the lower edge of the picture cuts the body at the belt; the legs and feet are outside the picture.",
    "wide": "Framing: a wide shot, the whole person from head to feet and much of the place around.",
}
#: لباسی که پایینِ کمر است و در نمای نزدیک نباید گفته شود
_LOW = re.compile(r"\b(?:trousers|pants|jeans|skirt|shorts|leggings|shoes?|boots|sandals|sneakers|trainers|slippers|socks)\b", re.IGNORECASE)


def kind(text: str) -> str:
    """اندازهٔ نما در متنِ انگلیسیِ یک صحنه: hands، shoulder، close، waist، wide یا خالی (گفته نشده)."""
    return next((name for name, pattern in _KINDS if re.search(pattern, text or "", re.IGNORECASE)), "")


def sentence(text: str) -> str:
    """جملهٔ روشنِ اندازهٔ نما برای سرِ پرامپت؛ خالی وقتی متن چیزی نگفته."""
    return _SAY.get(kind(text), "")


def look(person: str, text: str) -> str:
    """ظاهرِ شخصیت بی چیزهایی که در این قاب دیده نمی‌شود (شلوار و کفش در نمای نزدیک). ورودی: جملهٔ ظاهر، متنِ صحنه؛ خروجی: جملهٔ کوتاه‌شده."""
    if kind(text) not in ("hands", "shoulder", "close", "waist") or not _LOW.search(person or ""):
        return person
    parts = [p for p in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+(?=[^,]*$)", person.strip(" .")) if p]
    kept = [p for p in parts if not _LOW.search(p)]
    return ", ".join(kept) if kept else person


#: دوربینِ مدلِ ویدیو از آنچه گفته می‌شود تندتر جلو می‌رود؛ سر که از قاب بیرون برود، چهرهٔ دیگری برمی‌گردد
KEEP_HEAD = "the camera moves only a little and the whole head stays inside the picture"
#: آدمِ کامل در صحنه هست (نه فقط یک دست؛ گفتنِ «سر» در نمای دست مدل را به کشیدنِ یک سر وامی‌دارد)
_SOMEBODY = re.compile(r"\b(?:\w*wom[ae]n|(?:\w*[^u\W])?m[ae]n|person|people|character|boy|girl|child|kid|athlete|farmer|gardener|coach|trainer|chef|worker|teacher|doctor|customer|student|father|mother|he|she)\b", re.IGNORECASE)
_ONLY_HANDS = re.compile(r"\b\w+['’]s (?:\w+ )?(?:hands?|fingers?)\b", re.IGNORECASE)


def gentle(motion: str, text: str) -> str:
    """جملهٔ حرکتِ یک صحنهٔ آدم‌دار با «سر در قاب بماند». ورودی: حرکت، متنِ صحنه؛ نمای دست و نمای پشتِ شانه چهره‌ای ندارند و دست نمی‌خورند."""
    if kind(text) in ("hands", "shoulder") or KEEP_HEAD in motion or not _SOMEBODY.search(text or "") or _ONLY_HANDS.search(text or ""):
        return motion
    return f"{motion.rstrip(' .')}, {KEEP_HEAD}"
