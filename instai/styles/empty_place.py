"""نمای بی‌آدم (خیابانِ خالی، چراغ، ابزارِ روی میز) واقعاً بی‌آدم کشیده شود.

چرا (۱۴۰۵/۱۰/۰۹): در قسمتِ انیمهٔ «آخرین چراغ» دو نمای آخر فقط خیابانِ خیس و چراغ بود، ولی مدل در هر کدام یک پسرِ غریبه کشید. متنِ سبک برای همهٔ نماها یکی
است و «dynamic foreshortened poses, speed lines, impact flashes» را هم داشت؛ مدل برای «ژستِ پویا» خودش آدم پیدا می‌کرد.
چطور: از سبک تکه‌هایی که فقط دربارهٔ بدن و ضربه‌اند برداشته می‌شود (``style``) و جمله‌ای می‌گوید جا خالی است (``DESERTED``). نمایی که در متنش آدم، حیوان یا هیولا
هست دست نمی‌خورد (``applies``). که صدا می‌زند: ``production/pipeline.py`` (ساختِ کی‌فریم). همتای NM: ``apps/looks/compose.SUBJECT_FRAGMENT`` (پس‌زمینهٔ تامنیل).

Shots of a place or a thing: the style words about bodies are left out and the picture is told to be deserted, so no stranger is drawn."""
from __future__ import annotations

import re

#: تکهٔ سبکی که یک بدن می‌خواهد
_BODY = re.compile(r"\b(?:poses?|proportions|speed lines|impact (?:flash|frame)\w*|faces?|facial|eyes?|figures?|characters?|people|person|skin|hair|costumes?|"
                   r"acting|limbs?|expressions?|heroic|big head)\b", re.IGNORECASE)
#: تکه‌ای که دستِ نقاشی را هم می‌گوید می‌ماند («flat 2D character illustration»)، وگرنه این نما از بقیهٔ فیلم جدا می‌افتد
_HAND = re.compile(r"\b(?:illustrations?|animation|style|drawings?|cel|art|figurines?|silhouettes?|clay|plasticine|felt(?:ed)?|toy|puppets?|cut-?outs?)\b", re.IGNORECASE)
#: کسی یا جانداری در متنِ نما هست
_SOMEONE = re.compile(
    r"\b(?:\w*wom[ae]n|(?:\w*[^\W_u])?m[ae]n|persons?|people|crowds?|characters?|figures?|silhouettes?|boys?|girls?|child(?:ren)?|kids?|bab(?:y|ies)|students?|teachers?|doctors?|nurses?|"
    r"patients?|coach(?:es)?|trainers?|athletes?|runners?|chefs?|workers?|farmers?|gardeners?|customers?|sellers?|drivers?|soldiers?|warriors?|fighters?|hero(?:es|ine)?|villains?|"
    r"kings?|queens?|princes?(?:s|ses)?|father|mother|friends?|famil(?:y|ies)|couple|narrator|presenter|host|he|she|him|her|his|hers|they|their|someone|somebody|everyone|"
    r"hands?|fingers?|arms?|legs?|feet|fists?|faces?|heads?|bod(?:y|ies)|"
    r"demons?|monsters?|creatures?|beasts?|dragons?|ghosts?|spirits?|robots?|aliens?|wol(?:f|ves)|dogs?|cats?|horses?|lions?|tigers?|birds?|fish(?:es)?|animals?|snakes?)\b", re.IGNORECASE)
DESERTED = "the place is deserted and empty, only the place and its things are seen"


def applies(text: str) -> bool:
    """آیا این نما فقط یک جا یا یک چیز است؟ ورودی: متنِ عکس؛ متنِ خالی نه."""
    return bool((text or "").strip()) and not _SOMEONE.search(text)


def style(words: str) -> str:
    """متنِ سبک بی تکه‌هایی که فقط بدن و ضربه می‌خواهند."""
    parts = [p.strip() for p in (words or "").split(",") if p.strip()]
    return ", ".join(p for p in parts if not _BODY.search(p) or _HAND.search(p))
