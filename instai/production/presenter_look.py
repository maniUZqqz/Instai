"""گویندهٔ رو به دوربین کیست، چه می‌پوشد و کجا ایستاده است؟

چرا (۱۴۰۵/۱۰/۰۷): ایدهٔ مشتری «باغداری که با این آب‌پاش باغش را آبیاری می‌کند؛ در پایان خودش رو به دوربین می‌گوید …» بود، ولی صحنهٔ آخر در سناریو
فقط کالا را شرح می‌داد؛ پس گوینده «یک مجریِ ساده» شد: خانمی در راهروی خانه، با صدای مرد. تصویر و لب‌خوانی طبیعی بود و فیلم با این همه غلط.
این‌جا سه چیز با هم جور می‌شود: نقش از ایده، جا از خودِ سناریو، و زن یا مرد بودن از ایده یا (وقتی ایده نگفته) از صدای همان فیلم.

ورودی: متنِ ایده (فارسی یا انگلیسی)، «female»/«male» یا خالی، جا و نورِ صحنه؛ خروجی: جملهٔ انگلیسی برای مدلِ تصویر. بی مدل و بی دیتابیس.
همین فایل، بی هیچ فرقی، در هر دو برنامه است: NM ``services/video/presenter_look.py`` و InstAI ``instai/production/presenter_look.py``.
"""
from __future__ import annotations

import re

_LETTER = "\u0621-\u064a\u066e-\u06d3"                      # حرف‌های فارسی و عربی، بی زیر و زبر
_MARKS = re.compile("[\u064b-\u0652\u0670]")


def _words(fa: str, en: str) -> re.Pattern:
    """واژهٔ کاملِ فارسی (با «ی/م/مان/ِ» در آخر) یا انگلیسی. جمع نه: «کشاورزان» مخاطب‌اند، نه گوینده."""
    return re.compile(rf"(?<![{_LETTER}])(?:{fa})[\u200c ]?(?:ی|م|ام|مان|مون)?(?![{_LETTER}])|\b(?:{en})\b", re.IGNORECASE)


_FEMALE = _words("خانم|بانو|زن|دختر|مادر|مامان", "woman|lady|girl|mother|female")
_MALE = _words("آقا|آقای|مرد(?!م)|پسر|پدر|بابا", "man|gentleman|boy|guy|father|male")
#: «برای کارمندی که …» مخاطبِ فیلم است، نه گوینده
_AUDIENCE = re.compile(rf"(?<![{_LETTER}])برای [^،؛.!؟?\n]*?(?= که |[،؛.!؟?\n]|$)")

#: (نشانه، شغل، لباس و چهرهٔ آقا، لباسِ خانم). پزشک عمداً نیست: پزشکِ ساختگی برای کالا تبلیغِ گمراه‌کننده است
ROLES = (
    (_words("باغدار|باغبان|کشاورز|زارع", "farmer|gardener|grower"), "a farmer", "sun-tanned face, short gray beard, plain long-sleeved work shirt",
     "sun-tanned face, headscarf, plain long-sleeved work shirt"),
    (_words("مربی|مربی ورزش", "coach|trainer"), "a sports coach", "short beard, plain gray sports t-shirt", "plain loose long-sleeved sports top"),
    (_words("سرآشپز|آشپز|شیرینی[\u200c ]?پز|نانوا", "chef|cook|baker"), "a chef", "clean white chef jacket", "clean white chef jacket and a chef headscarf"),
    (_words("تکنسین|تعمیرکار|مکانیک|نصاب|برقکار|لوله[\u200c ]?کش", "technician|mechanic|plumber|electrician"), "a technician", "short beard, dark blue work overalls",
     "headscarf, dark blue work overalls"),
    (_words("مهندس", "engineer"), "an engineer", "short beard, plain light blue shirt", "headscarf, plain light blue shirt"),
    (_words("کارگر", "worker"), "a factory worker", "short beard, dark blue work clothes", "headscarf, dark blue work clothes"),
    (_words("فروشنده|مغازه[\u200c ]?دار", "shopkeeper|seller"), "a shopkeeper", "short beard, plain neat shirt", "plain neat long-sleeved shirt"),
    (_words("معلم|مدرس|استاد", "teacher"), "a teacher", "short beard, glasses, plain neat shirt", "glasses, plain neat long-sleeved shirt"),
    (_words("باریستا", "barista"), "a barista", "plain shirt, brown apron", "plain long-sleeved shirt, brown apron"),
    (_words("دانشجو", "student"), "a university student", "plain casual shirt", "plain casual long-sleeved shirt"),
)


def _clean(text) -> str:
    """یکدست کردنِ حرف‌ها، برداشتنِ زیر و زبر و کنار گذاشتنِ «برای فلانی»."""
    text = _MARKS.sub("", str(text or "").replace("ي", "ی").replace("ك", "ک"))
    return _AUDIENCE.sub(" ", text)


def gender_in(text) -> str:
    """زن یا مردی که متن از او می‌گوید: «female»، «male»، یا خالی (نگفته یا هر دو را گفته)."""
    text = _clean(text)
    she, he = bool(_FEMALE.search(text)), bool(_MALE.search(text))
    return "" if she == he else "female" if she else "male"


def look(idea, voice: str = "") -> str:
    """ظاهرِ گوینده به انگلیسی. ``idea``: ایدهٔ مشتری؛ ``voice``: جنسِ صدای فیلم، برای وقتی ایده نگفته گوینده زن است یا مرد."""
    text = _clean(idea)
    said = [(m.start(), job, his, hers) for words, job, his, hers in ROLES for m in words.finditer(text)]
    gender = gender_in(idea) or (voice if voice in ("female", "male") else "")
    if not said and not gender:
        return "Candid photo of a friendly Iranian presenter in modest everyday clothes"
    noun = "woman" if gender == "female" else "man"
    if not said:
        return f"Candid photo of a friendly Iranian {noun}, a presenter in modest everyday clothes"
    _at, job, his, hers = max(said)                          # آخرین نقشی که گفته شده به «رو به دوربین» نزدیک‌تر است
    return f"Candid photo of a friendly Iranian {noun}, {job}, {hers if gender == 'female' else his}, modest clothes"


def place(location, light="") -> str:
    """جای گوینده از جای صحنه؛ فقط نوشتهٔ انگلیسی (مدلِ تصویر فارسی نمی‌فهمد). بی جا ⇒ خالی."""
    words = [str(w or "").strip(" .,") for w in (location, light)]
    words = [w for w in words if re.search("[A-Za-z]{3}", w) and not re.search(f"[{_LETTER}]", w)]
    first = str(location or "").strip(" .,")
    return f"Behind the person, softly out of focus: {', '.join(words)}" if words and words[0] == first else ""


#: «رو به دوربین می‌گوید»، «جلوی دوربین حرف می‌زند»؛ «کسی رو به دوربین حرف نزند» نه
_TALKS = re.compile(r"(?:رو ?به|جلوی|مقابل|روبه[\u200c ]?روی|در برابر) ?(?:دوربین|لنز|بیننده)|\b(?:to|into|at|on) (?:the )?camera\b", re.IGNORECASE)
_SILENT = re.compile(r"(?:نزند|نگوید|نباشد|نکند|نزنند|نگویند|نباشند|بدون|\b(?:no one|nobody|without|never|not)\b)", re.IGNORECASE)
_AT_END = re.compile(r"پایان|آخر|انتها|\b(?:at the end|finally|last|ending)\b", re.IGNORECASE)
_AT_START = re.compile(r"ابتدا|آغاز|شروع|(?<![\u0621-\u06d3])اول(?![\u0621-\u06d3])|\b(?:first|opening|at the start|begins?)\b", re.IGNORECASE)


def names_someone(idea) -> bool:
    """آیا ایده آدمی را می‌خواهد که در فیلم دیده شود («باغداری که …»)؟ مخاطب («برای باغداران»، «برای کارمندی که …») حساب نیست."""
    text = _clean(idea)
    return bool(gender_in(idea)) or any(words.search(text) for words, *_look in ROLES)


def seats(idea, count: int) -> set[int]:
    """گوینده در کدام صحنه‌ها رو به دوربین است؟ ورودی: ایده و تعدادِ صحنه‌ها؛ خروجی: شماره‌ها از صفر. «در پایان» ⇐ آخرین، «در ابتدا» ⇐ اولین، نگفته ⇐ اول و آخر."""
    text = _MARKS.sub("", str(idea or ""))
    found: set[int] = set()
    for part in re.split(r"[.؛;!?؟\n]", text):
        if count < 1 or not _TALKS.search(part) or _SILENT.search(part):
            continue
        end, start = bool(_AT_END.search(part)), bool(_AT_START.search(part))
        found |= ({count - 1} if end or not start else set()) | ({0} if start or not end else set())
    return found
