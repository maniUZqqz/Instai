"""نوشته‌ای که مدلِ گفتار می‌شنود، به فارسیِ درست: واژه‌های دوتکه، نیم‌فاصله و رقم؛ زمانِ هر واژه می‌ماند. همین پرونده در NM و InstAI یکی است.

`mend_words(words)`: در زیرنویسِ خودکار و «تغییرِ صدا» به کار می‌رود.
What the recogniser wrote, turned into proper Persian (split words, half spaces, digits); the word times stay. The same file in NM and InstAI."""
from __future__ import annotations

import re

#: واژه‌هایی که مدلِ گفتار دو تکه می‌نویسد: (تکه‌ها) ⇐ شکلِ درست. زیرنویسِ فیلمِ چغر «حد دقل یک ساعت است راحت کنید … یاد داشت کنید» درآمد (۱۴۰۵/۱۰/۰۶)
_SPLIT = {tuple(k.split()): v for k, v in {
    "حد دقل": "حداقل", "حد اقل": "حداقل", "حد اکثر": "حداکثر", "یاد داشت": "یادداشت", "است فاده": "استفاده", "استفا ده": "استفاده", "است علام": "استعلام", "استع لام": "استعلام",
    "بر نامه": "برنامه", "بلا فاصله": "بلافاصله", "هیچ کدام": "هیچ‌کدام", "هم چنین": "همچنین", "هم چنان": "همچنان", "هم کاری": "همکاری", "باش گاه": "باشگاه", "فروش گاه": "فروشگاه",
    "دست گاه": "دستگاه", "آب پاش": "آبپاش", "آب یاری": "آبیاری", "گل خانه": "گلخانه", "کار خانه": "کارخانه", "انعطاف پذیری": "انعطاف‌پذیری", "ثبت نام": "ثبت‌نام",
    "بدن سازی": "بدن‌سازی", "پیاده روی": "پیاده‌روی", "صرفه جویی": "صرفه‌جویی", "نرم افزار": "نرم‌افزار", "وب سایت": "وب‌سایت"}.items()}
#: پسوندی که با نیم‌فاصله به واژهٔ پیش می‌چسبد، و پیشوندِ فعل
_SUFFIX = frozenset("ها های هایی هایم هایت هایش هایمان هایتان هایشان تر ترین ام ات اش".split())
_REST_NEXT = re.compile(r"^(?:کن|می|نمی|داشت|بده|کاف)")


def mend_words(words: list[dict], language: str = "fa") -> list[dict]:
    """واژه‌های دوتکه یکی می‌شوند، «می خورم» نیم‌فاصله می‌گیرد و رقم فارسی می‌شود؛ زمانِ واژه‌ها حفظ می‌شود. ورودی: واژه‌های زمان‌دار، زبان؛ خروجی: همان، تمیزتر.

    فقط متنِ فارسی دست می‌خورد. تکه‌هایی که بینشان مکث (بیش از ۰٫۴ ثانیه) یا نشانه‌گذاری هست، واقعاً دو واژه‌اند."""
    if language == "en" or not any(re.search(r"[\u0600-\u06ff]", w["w"]) for w in words):
        return words
    digits = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
    out: list[dict] = []
    for i, word in enumerate(words):
        w = dict(word)
        if not re.search(r"[A-Za-z]", w["w"]):
            w["w"] = w["w"].translate(digits)
        last = out[-1] if out else None
        if last is not None and w["s"] - last["e"] <= 0.4 and re.search(r"[\u0600-\u06ff]$", last["w"]):
            bare = w["w"].rstrip(".,،؛:!؟?…»)")
            tail, joined = w["w"][len(bare):], _SPLIT.get((last["w"], bare), "")
            if (last["w"], bare) == ("است", "راحت") and not tail and i + 1 < len(words) and _REST_NEXT.match(words[i + 1]["w"]):
                joined = "استراحت"                              # «ساده است، راحت باشید» دو واژه می‌ماند
            elif not joined and (last["w"] in ("می", "نمی") or bare in _SUFFIX) and re.search(r"^[\u0600-\u06ff]", bare):
                joined = f"{last['w']}\u200c{bare}"
            if joined:
                last["w"], last["e"] = joined + tail, w["e"]
                continue
        out.append(w)
    return out
