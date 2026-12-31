"""اندازهٔ نما برای مدلِ عکس: «نمای نزدیک» واقعاً نزدیک کشیده شود، نه یک آدمِ تمام‌قد با همان جمله.

چرا (۱۴۰۵/۱۰/۰۸): در فیلمِ آزمایشیِ InstAI نماهای «Close-up» و «Waist-up» همه تمام‌قد آمدند. دو دلیل داشت: اندازهٔ نما وسطِ متن گم می‌شد، و جملهٔ ظاهرِ
شخصیت همیشه شلوار و کفش را می‌گفت و مدل برای نشان دادنشان عقب می‌رفت. در نمای تمام‌قد دست‌های آویزانِ عکسِ مرجع هم کنارِ دست‌های مشغول می‌آمد: مردِ چهاردست.
چطور: اندازهٔ نما از متنِ صحنه خوانده می‌شود (``kind``)، یک جملهٔ روشن برایش ساخته می‌شود (``sentence``) و لباسی که در این قاب دیده نمی‌شود از ظاهر برداشته می‌شود (``look``).
آدمِ خوابیده (``bed``): بدنِ درازکشیده را مدل کوتاه، کج یا با دست و پای اضافه می‌کشید؛ فقط سر روی بالش و پتو تا سینه خواسته می‌شود. سنجیده روی ۱۶ عکس: خام از ۸ عکس ۵ تا بدنِ خراب، با این جمله هر ۸ تا سالم.
که صدا می‌زند: ``same_person`` (ساختِ شخصیتِ آماده در صحنهٔ تازه) و سازندهٔ دستورِ ویدیو (``gentle``، ``calm``). این فایل در NM و InstAI بایت‌به‌بایت یکی است: اول در NM عوض کنید.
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
_WHO = r"(?:\w*wom[ae]n|(?:\w*[^u\W])?m[ae]n|person|character|boy|girl|child|kid|father|mother|doctor|patient|worker|student|he|she)"
_ASLEEP = r"(?:sleeps|sleeping|asleep|snores|snoring|dozing|napping)"
#: آدمی که خودش خوابیده («the man is sleeping»، «a sleeping woman»)؛ «her sleeping child» و «sleeping pills» نه
_SLEEPER = re.compile(rf"\b{_WHO}\s+(?:is\s+|are\s+)?(?:still\s+|now\s+|[a-z]+ly\s+)*{_ASLEEP}\b|(?<!her )(?<!his )(?<!their )\b{_ASLEEP}\s+(?:[a-z-]+\s+)?{_WHO}\b", re.IGNORECASE)
_LYING = re.compile(rf"\b{_WHO}\s+(?:is\s+)?(?:still\s+|now\s+|[a-z]+ly\s+)*(?:lies|lying|laying)\b", re.IGNORECASE)
_SOFT = re.compile(r"\b(?:bed|pillow|mattress|sofa|couch)\b", re.IGNORECASE)
#: حرکتِ ورزشی یا کفِ زمین: تمامِ تن باید دیده شود
_ON_FLOOR = re.compile(r"\b(?:mat|floor|ground|grass|exercis\w*|stretch\w*|yoga|bench press|gym|workout|beach|sand)\b", re.IGNORECASE)
_HANDS_ACT = re.compile(r"\b(?:wav|hold|point|reach|gestur|scroll|read|thumb)\w*", re.IGNORECASE)
_FAR = re.compile(r"\s*\b(?:an?\s+)?(?:wide|long|full[- ]body|establishing|medium)\s+shot(?:\s+of(?=\s))?\s*[.,:;]?\s*", re.IGNORECASE)
_SAY = {
    "bed": "Framing: a near view from the side of the bed: only the head on the pillow, the neck and the shoulders are seen; a thick smooth blanket covers the whole body from the chest down; no legs and no feet in the picture.",
    "hands": "Framing: a very near close-up, only the two hands, the forearms and what they touch fill the picture; no face, no legs.",
    "shoulder": "Framing: seen from behind, over the shoulder: the back of the head and one shoulder are near the camera, and in front of them is what the person looks at.",
    "close": "Framing: a near close-up, the head and shoulders fill the picture and the lower edge of the picture cuts the body at the chest; the hands are seen only if they hold something; the legs and feet are outside the picture.",
    "waist": "Framing: from the waist up, near the camera, the person fills most of the picture and the lower edge of the picture cuts the body at the belt; the legs and feet are outside the picture.",
    "wide": "Framing: a wide shot, the whole person from head to feet and much of the place around.",
}
#: لباسی که پایینِ کمر است و در نمای نزدیک نباید گفته شود
_LOW = re.compile(r"\b(?:trousers|(?:sweat|track|jogging )?pants|sweats|joggers|slacks|chinos|jeans|skirt|shorts|leggings|shoes?|boots|sandals|sneakers|trainers|loafers|heels|slippers|socks|bare feet|barefoot)\b", re.IGNORECASE)


def in_bed(text: str) -> bool:
    """آیا آدمِ این صحنه خوابیده یا روی تخت و مبل دراز کشیده است؟ نمای دست و نمای پشتِ شانه و حرکتِ روی زمین نه."""
    text = text or ""
    if _ON_FLOOR.search(text) or any(re.search(pattern, text, re.IGNORECASE) for _name, pattern in _KINDS[:2]):
        return False
    return bool(_SLEEPER.search(text) or (_LYING.search(text) and _SOFT.search(text)))


#: هالتری که آدم در دست دارد. مدلِ عکس آن را در نمای نزدیک از وسط می‌برید یا دستِ اضافه می‌کشید: ۱ عکسِ سالم از ۶؛ در نمای تمام‌قد با ``BAR`` ۲ از ۳ (۱۴۰۵/۱۰/۰۹)
_BAR = re.compile(r"\b(?:lift|hold|press|curl|rais|squat|deadlift|hoist|grip|grab|carr[yi]|struggl)\w*\b[^.]{0,60}\bbarbell\b|\bbarbell\b[^.]{0,30}\b(?:in (?:his|her|both) hands|on (?:his|her) (?:shoulders|back)|overhead)\b", re.IGNORECASE)
_BAR_AWAY = re.compile(r"\b(?:overhead|above (?:his|her|the) head|shoulders|back|squat\w*|floor|bench press\w*|deadlift\w*)\b", re.IGNORECASE)
BAR = "The barbell is one single straight steel bar{where}, unbroken from end to end, both hands are closed around it, one round black weight plate on each end."
_NEAR = re.compile(r"\b(?:extreme )?(?:waist[- ]?up|close[- ]?up|medium(?: close[- ]?up)?|half[- ]body|portrait)(?: shot| photo| view)?(?:, head and shoulders)?(?=\s*[.,:;])", re.IGNORECASE)


def barbell(text: str) -> bool:
    """آیا آدمِ این صحنه هالتر در دست دارد؟ «به هالتر اشاره می‌کند» و نمای نزدیکِ دست‌ها نه."""
    return bool(_BAR.search(text or "")) and not any(re.search(pattern, text, re.IGNORECASE) for _name, pattern in _KINDS[:2])


def kind(text: str) -> str:
    """اندازهٔ نما در متنِ انگلیسیِ یک صحنه: hands، shoulder، bed (آدمِ خوابیده)، close، waist، wide یا خالی (گفته نشده)."""
    if in_bed(text):
        return "bed"
    if barbell(text):
        return "wide"                                            # میلهٔ دو متری در نمای نیم‌تنه جا نمی‌شود
    return next((name for name, pattern in _KINDS if re.search(pattern, text or "", re.IGNORECASE)), "")


def sentence(text: str) -> str:
    """جملهٔ روشنِ اندازهٔ نما برای سرِ پرامپت؛ خالی وقتی متن چیزی نگفته."""
    size = kind(text)
    calm_face = " The person sleeps peacefully: closed eyes, smooth relaxed brows, a calm face." if asleep(text) and not _TROUBLED.search(text) else ""
    return _SAY.get(size, "") + (" The arms are under the blanket." if size == "bed" and not _HANDS_ACT.search(text) else "") + calm_face


#: «خوابش نمی‌برد»، «پیش از خواب»: کسی که هنوز بیدار است
_AWAKE = re.compile(r"\b(?:awake|trouble|difficulty|problems?|cannot|can['’]?t|unable to|not|without|before|after|avoid\w*|stop\w*|about|instead of) (?:[\w'’]+ ){0,2}(?:sleep\w*|asleep|snor\w*)|\bawake\b|\bwakes?\b|\bwaking\b", re.IGNORECASE)


#: خوابِ ناآرامی که خودِ صحنه می‌خواهد
_TROUBLED = re.compile(r"\b(?:nightmare|restless\w*|pain\w*|frown\w*|grimac\w*|sweat\w*|fever\w*|sick|cough\w*|uncomfortabl\w*|cry\w*|worried)\b", re.IGNORECASE)
#: «a slight snore visible»: صدا دیدنی نیست و مدلِ عکس کنارِ دهان خط می‌کشید (۵ عکس از ۵؛ بی این تکه ۱ از ۵، ۱۴۰۵/۱۰/۰۹)
_SNORE_SEEN = re.compile(r"\s*(?:,|\band\b)\s*(?:with\s+)?(?:an?\s+|the\s+)?(?:[a-z-]+\s+){0,2}(?:snor(?:e|es|ing)|z{2,})\b[^,.;]*(?=[,.;]|$)", re.IGNORECASE)


#: «با دهانِ باز» در متنِ صحنه؛ در ویدیو گفته نمی‌شود، چون نام بردن از دهان آن را به حرکت می‌آورد
_MOUTH_OPEN = re.compile(r"\s*,?\s*(?:\band\s+)?(?:\bwith\s+)?(?:\b(?:his|her|their|the|an?)\s+)?(?:\b(?:wide|slightly)\s+)?\b(?:mouths?\s+(?:(?:is|are|hangs?|hanging|falls?|falling|wide|slightly|partly|a little)\s+)*open(?:ed)?|open[- ]mouth(?:ed)?)\b", re.IGNORECASE)
_ONE = re.compile(r"\b(man|woman|boy|girl|child|baby|father|mother)\b", re.IGNORECASE)
_MANY = re.compile(r"\b(?:couple|two people|family|parents|men|women|children|kids|twins|partner|wife|husband|everyone)\b", re.IGNORECASE)
#: بلندیِ یک نفس در کلیپِ دوربینِ عمقی، به کسری از بلندیِ تصویر (حدودِ ۴ پیکسل در ۱۲۸۰)
BREATH = 0.0035
_CAMERA_PART = re.compile(r"(?:\bthe\s+)?\bcamera\b.*", re.IGNORECASE | re.DOTALL)


def asleep(text: str) -> str:
    """جملهٔ ویدیو برای آدمِ خواب: کاملاً بی‌حرکت؛ کسی که خواب نیست ⇐ خالی. ورودی: متنِ صحنه؛ خروجی: انگلیسی.

    چرا (۱۴۰۵/۱۰/۰۹): در فیلمِ «خوابیدن با دهان باز» دهانِ مردِ خواب مدام باز و بسته شد. مدلِ ویدیو هر چیزی را که نامش بیاید بزرگ حرکت می‌دهد: «دهان باز می‌ماند» در
    ۳ کلیپ از ۳ خمیازه شد و «فقط پتو با نفس بالا و پایین می‌رود» پتو را مثلِ چادر بلند کرد. پس جمله نه از دهان می‌گوید نه از پتو نه از نفس؛ آدمی که تنها خوابیده
    اصلاً به مدلِ ویدیو نمی‌رود (``sleeps_alone``)."""
    if not in_bed(text) or not re.search(rf"\b{_ASLEEP}\b", text, re.IGNORECASE) or _AWAKE.search(text):
        return ""
    sleeper = _SLEEPER.search(text)
    who = (_ONE.search(sleeper.group(0)) if sleeper else None) or _ONE.search(text)
    return f"The {who.group(1).lower() if who else 'person'} is fast asleep and does not move at all"


def sleeps_alone(text: str) -> bool:
    """آیا در این نما فقط یک نفر هست و او خواب است؟ کلیپش را دوربینِ عمقی از خودِ عکس می‌سازد (با نفسی به اندازهٔ ``BREATH``)، نه مدلِ ویدیو: صورت و دهان نمی‌توانند خراب شوند."""
    return bool(asleep(text)) and len({w.lower() for w in _ONE.findall(text)}) < 2 and not _MANY.search(text)


def still(motion: str, text: str) -> str:
    """حرکتِ کلیپِ آدمِ خواب: به‌جای حرکتِ نوشته‌شده جملهٔ سکون می‌آید و فقط دوربینش می‌ماند. دو نفر در قاب ⇐ حرکتِ نفرِ بیدار هم می‌ماند؛ کسی خواب نیست ⇐ همان حرکت."""
    quiet = asleep(text)
    if not quiet:
        return motion
    if len({w.lower() for w in _ONE.findall(text)}) > 1:
        return f"{motion.rstrip(' .')}. {quiet}"
    camera = _CAMERA_PART.search(motion)
    return f"{quiet}. {camera.group(0)[:1].upper()}{camera.group(0)[1:]}" if camera else quiet


def unopened(text: str, whole: str = "") -> str:
    """متنِ صحنه برای ویدیوی آدمِ خواب، بی «با دهانِ باز» و «خروپف». ``whole``: متنِ کاملِ صحنه، وقتی ``text`` کوتاه شده است."""
    return _SNORE_SEEN.sub("", _MOUTH_OPEN.sub("", text)) if asleep(whole or text) else text


_HOLDS = re.compile(r"\b(?:holds?|holding|sips?|sipping|drinks?|drinking|reads?|reading|cradl\w+)\b", re.IGNORECASE)
#: دست‌ها دو کارِ جدا دارند یا چیزی یک‌دستی گرفته شده
_ONE_EACH = re.compile(r"\b(?:one|other|left|right|free) (?:hand|arm)\b|\b(?:point|wav|gestur|pour|writ|stir|reach|cut|water(?:s|ing)\b|thumb|shak|open|touch|carr)\w*", re.IGNORECASE)
BOTH_HANDS = "both hands are at the thing they hold, and no arm rests on the table"


def both_hands(text: str) -> bool:
    """آیا آدمِ این صحنه فقط چیزی را گرفته (لیوان، گوشی، کتاب) و دستِ دیگرش کاری ندارد؟ آن‌وقت گفته می‌شود هر دو دست روی همان است.

    سنجیده روی ۳۲ عکس با همان دانه‌ها: دستورِ خام در ۲ از ۱۱ ساعدِ سومی روی میز گذاشت، «دو بازو و دو دست» در ۱ از ۱۱، این جمله در هیچ‌کدام از ۱۰. شمارندهٔ دست آن ساعد را نمی‌بیند، چون کفِ دستش پنهان است."""
    return bool(_HOLDS.search(text or "")) and not _ONE_EACH.search(text) and kind(text) not in ("hands", "shoulder", "bed")


#: کارِ یک‌دستی: فعل (یا فعل و جای دست روی بدن). True یعنی خودِ متن نمی‌گوید «با یک دست»
_BODY_PART = r"(?:chin|beard|jaw|cheek|face|nose|forehead|temple|head|neck|hair|mouth|lips?|chest|heart|belly|stomach|shoulder)"
_ONE_HAND = (
    (r"(?<!the )(?<!sea )(?<!ocean )(?<!big )\bwav(?:e|es|ing)\b(?! of\b)(?! hair\b)", True),
    (rf"\b(?:rub|strok|scratch|touch|tap|cup)\w*\s+(?:his|her|their|the)\s+(?:[a-z]+\s+)?{_BODY_PART}\b", True),
    (r"\bpoint(?:s|ing)\b", True),
    (r"\bthumbs?[- ]up\b", True),
    (r"\b(?:rais|lift)\w*\s+(?:a|one|his|her|their)\s+(?:[a-z]+\s+)?(?:hand|arm|finger)\b", False),
    (r"\bone\s+(?:[a-z]+\s+)?(?:hand|arm)\s+(?:raised|lifted|up)\b", False),                       # «one open hand raised»: آستینِ سومِ گوینده در نمای ۱۸۵ (۱۴۰۵/۱۰/۱۰)
)
_BUSY = re.compile(r"\b(?:both|two|other|second|left|free) (?:hands?|arms?)\b|\b(?:his|her|their) hands\b|\b(?:carr|water|pour|writ|stir|cut|cook|push|pull)\w*", re.IGNORECASE)
_SEATED = re.compile(r"\b(?:sit|sits|sitting|seated|sofa|couch|armchair|on (?:a|the) (?:chair|bed|bench)|edge of (?:a|the) bed)\b", re.IGNORECASE)
_AT_DESK = re.compile(r"\b(?:at|behind) (?:a|an|the|his|her|their) (?:[a-z-]+ ){0,2}(?:desk|table|counter)\b", re.IGNORECASE)
#: پایانِ همان کار در جمله: نقطه و ویرگول (نه ویرگولِ میانِ دو صفت) یا «با لبخند»
_ACT_ENDS = re.compile(r"(?<!\bbig)(?<!\blarge)(?<!\bsmall)(?<!\bhuge)(?<!\btall)(?<!\bwide)(?<!\blong)(?<!\bold)(?<!\bnew)(?<!\bbright)(?<!\bwhite)[,.;!?]|\s+with\s+(?:an?|his|her|their|the)\s+(?:[a-z-]+\s+){0,3}(?:smile|expression|look|face|frown|grin|eyes|gaze|laugh)\b|\s+while\s|$", re.IGNORECASE)


#: در نمای تمام‌قد: آدمی که ایستاده و همان‌جا کاری می‌کند؛ راه رفتن، زانو زدن و مانندِ آن نه
_STANDS = re.compile(rf"\b((?:the|an?)\s+(?:[a-z-]+\s+){{0,3}}?{_WHO})\s+(?:(is\s+standing|stands)\b|(?=(?:look|wav|point|smil|rais|lift|rub|strok|scratch|touch|tap|cup|greet|nod|gestur)\w*s\b))", re.IGNORECASE)
_ON_THE_MOVE = re.compile(r"\b(?:walk|run|jog|step|stair|kneel|crouch|squat|danc|jump|rid|climb|lean|bend|stretch)\w*", re.IGNORECASE)


def feet(text: str) -> str:
    """نمای تمام‌قدِ آدمِ ایستاده با جای پاها: «The woman points …» ⇐ «The woman stands with both feet side by side, points …»؛ نمای دیگر، آدمِ نشسته یا در حرکت ⇐ همان متن.

    چرا (۱۴۰۵/۱۰/۰۸): بی این جمله، در نمای تمام‌قدِ «نشان دادن با یک دست» از ۱۲ عکس سه تا پای سوم داشت و یکی دستِ سوم؛ با آن از ۱۳ عکس یکی پای سوم و هیچ‌کدام دستِ سوم."""
    if kind(text) != "wide" or _SEATED.search(text) or _ON_THE_MOVE.search(text) or re.search(r"\bfeet\b", text, re.IGNORECASE):
        return text
    return _STANDS.sub(lambda m: f"{m[1]} stands with both feet side by side" + ("" if m[2] else ", "), text, count=1)


def _one_handed(text: str):
    """کارِ یک‌دستیِ این متن: (جایی که پیدا شد، آیا «با یک دست» باید گفته شود) یا None؛ دستِ دیگر هم مشغول است یا در قاب نیست ⇐ None."""
    if not text or _HOLDS.search(text) or _BUSY.search(text) or kind(text) in ("hands", "shoulder", "bed", "close"):
        return None
    return next(((found, say) for pattern, say in _ONE_HAND if (found := re.search(pattern, text, re.IGNORECASE))), None)


def placed(text: str) -> str:
    """متنِ صحنهٔ یک‌نفره با جای دستِ دیگر، درست کنارِ همان کار: «waves gently» ⇐ «waves gently with one hand, the other hand is on the hip». کارِ دیگر ⇐ همان متن.

    چرا (۱۴۰۵/۱۰/۰۸): «waves gently» جای دستِ دیگر را نمی‌گفت و مدل هم دستِ بلندشده می‌کشید و هم هر دو دستِ آویزان. اول این جمله سرِ دستور گفته می‌شد؛ برای دست تکان دادن
    بس بود، ولی «rubbing his chin» در خودِ صحنه دوباره هر دو دست را به چانه می‌برد (۲ عکس از ۶).
    شمارشِ با چشم، داخلِ متن: دست تکان دادن ۰ از ۱۲، چانه مالیدن ۱ از ۱۲، نشان دادن در تمام‌قد ۱ از ۲۰، ولی نشان دادن در نمای کمر به بالا ۴ از ۱۶؛ آن چند تا را ``pose_match.torn_hands`` می‌گیرد.
    «دستِ دیگر آویزان است» و «پشتِ کمر» بدتر بود (۳ از ۶ و ۳ از ۶) و نامِ راست و چپ فرقی نکرد."""
    act = _one_handed(text)
    if not act:
        return text
    found, say = act
    how = re.match(r"(?:\s+(?:[a-z]+ly|hello|hi|goodbye|farewell))+\b", text[found.end():], re.IGNORECASE)
    cut = found.end() + (how.end() if how else 0)
    stop = _ACT_ENDS.search(text, cut)
    where = "lies on the desk" if _AT_DESK.search(text) else "rests on the knee" if _SEATED.search(text) else "is on the hip"
    rest = text[stop.start():]
    return f"{text[:cut]}{' with one hand' if say else ''}{text[cut:stop.start()]}, the other hand {where}{',' if rest.startswith(' ') else ''}{rest}"


#: دستی که روی شانه یا پشتِ آدمِ دیگری می‌نشیند: «The first man puts a hand on the second man’s shoulder»، «pats the woman on the back»
_PERSON = r"(?:the|an?|his|her|their)\s+(?:[a-z-]+\s+){0,3}?(?:wom[ae]n|m[ae]n|person|boy|girl|child|kid|son|daughter|father|mother|friend|brother|sister|doctor|patient|coach|trainer|worker|student|teacher|colleague|customer|husband|wife)"
_DOES = rf"\b(?P<who>{_PERSON}|he|she)\s+(?:(?:is|also|then|now|[a-z]+ly)\s+)*"
_TOUCH = (
    re.compile(rf"{_DOES}(?:put|plac|rest|lay|has|with|keep|lean)\w*\s+(?:an?|one|his|her|the)\s+(?:[a-z]+\s+)?(?:hand|arm|palm)\s+(?:gently\s+|softly\s+)?(?:up)?(?:on|around|over|across)(?:to)?\s+(?P<whom>{_PERSON})['’]s\s+(?:[a-z]+\s+)?(?:shoulders?|back|arm)\b", re.IGNORECASE),
    re.compile(rf"{_DOES}(?:pat|tap|clap|slap)\w*\s+(?P<whom>{_PERSON})(?:['’]s\s+(?:[a-z]+\s+)?|\s+on\s+(?:the|his|her)\s+(?:[a-z]+\s+)?)(?:shoulders?|back|arm)\b", re.IGNORECASE),
)
_GROWN = (re.compile(r"\b(?:m[ae]n|father|brother|husband)$", re.IGNORECASE), re.compile(r"\b(?:wom[ae]n|mother|sister|wife)$", re.IGNORECASE))


def touching(text: str) -> str:
    """صحنهٔ دو نفره‌ای که یکی دست روی شانه یا پشتِ دیگری می‌گذارد ⇐ همان دو نفر، بی دستِ دراز روی تنِ هم. متنِ دیگر دست نمی‌خورد.

    چرا (۱۴۰۵/۱۰/۱۰، نمای ۲۰۵ِ «دفترچهٔ سینا»، شمارش با چشم): «دست روی شانه» به هر زبانی که گفته شد گاهی دستِ سومی می‌کشید (بهترین متن ۱ از ۴)؛
    دست دادن ۰ از ۴ و «رو به هم با لبخند، دست‌ها آویزان» ۰ از ۴. دست دادن فقط برای دو مرد یا دو زنِ بزرگسال که ننشسته‌اند؛ بقیه رو به هم لبخند می‌زنند."""
    act = next((m for p in _TOUCH if (m := p.search(text or ""))), None)
    if not act:
        return text
    who, whom = act["who"], act["whom"]
    same_kind = any(p.search(who) and p.search(whom) for p in _GROWN)
    does = "stand face to face, seen from the side, and shake hands" if same_kind and not (_SEATED.search(text) or in_bed(text)) else "turn to each other and smile, their arms relaxed at their sides"
    return f"{text[:act.start()]}{who} and {whom[:1].lower() + whom[1:]} {does}{text[act.end():]}"


def arms(text: str) -> str:
    """جملهٔ شمارِ دست برای نمای یک‌نفره؛ آدمِ خوابیده خالی (دست‌هایش زیرِ پتوست)."""
    if kind(text) == "bed" or (kind(text) == "close" and not _HANDS_ACT.search(text) and not _HOLDS.search(text)):
        return ""                                                # نمای سر و شانه: گفتنِ «دو دست» دوربین را عقب می‌بُرد (۱۴۰۵/۱۰/۰۸)
    return f"One person with exactly two arms: {BOTH_HANDS}." if both_hands(text) else "One person with two arms and two hands."


#: عکسِ مرجع اخم داشت و همان اخم در هر چهار نمای بعد آمد (فیلمِ آزمایشیِ ۱۴۰۵/۱۰/۰۸)
ONLY_WHO = "The earlier pictures only show who it is: the expression of the face, the look of the eyes and the pose are not copied from them, they are the ones of this scene."


def same(person: str) -> str:
    """چه چیزی از عکسِ مرجع همان بماند: مو یا، برای کسی که روسری دارد، روسری. «همان مو» موی بیرون‌آمدهٔ مرجع را دوباره می‌آورد."""
    return f"the same face, the same {'headscarf' if _VEIL.search(person or '') else 'hair'}, the same clothes in the same colours"


#: آدم جلوی آینه: مدلِ تصویر بازتابِ دیگری می‌کشد و در فیلم دو آدمِ ناهمگام دیده می‌شود
_SEES_SELF = re.compile(r"\b(?:look|glanc|gaz|star)(s|es|ing|e)?(?: \w+ly)? (?:(?:(?:at|into) )?(?:himself|herself|themselves|(?:his|her|their) (?:own )?reflection)(?: \w+ly)? )?(?:in|into|at) (?:the|a|his|her) (?:[\w-]+ ){0,2}mirror\b"
                        r"|\b(?:look|glanc|gaz|star)(s|es|ing|e)?(?: \w+ly)? (?:at|into) (?:his|her|their) (?:own )?reflections?\b(?! (?:in|on) )", re.IGNORECASE)
_MIRROR = re.compile(r",?\s*\b(?:(?:while|and) )?(?:facing|in front of|before|next to|beside|near|with) (?:a|an|the|his|her) (?:[\w-]+ ){0,3}mirrors?\b", re.IGNORECASE)


def no_mirror(text: str) -> str:
    """صحنهٔ آدم بی آینه: «standing, facing a mirror» ⇒ «standing». ورودی/خروجی: متنِ انگلیسی؛ بی آینه همان متن."""
    if not re.search(r"mirror|reflection", text or "", re.IGNORECASE):
        return text
    ahead = {"ing": "looking ahead", "": "look ahead", "e": "look ahead"}                  # «continues to gaze at his reflection» ⇒ «continues to look ahead»
    out = _MIRROR.sub("", _SEES_SELF.sub(lambda m: ahead.get((m.group(1) or m.group(2) or "").lower(), "looks ahead"), text))
    return re.sub(r"\s+([,.])", r"\1", re.sub(r"\s{2,}", " ", out)).strip(" ,")


def scene(text: str, alone: bool = False) -> str:
    """متنِ صحنه برای دستورِ عکس: آدمِ خوابیده بی «wide shot» (دو اندازه در یک دستور هم‌دیگر را خنثی می‌کنند)؛ ``alone=True`` (یک نفر در قاب) ⇐ جای دستِ دیگر هم داخلِ متن (``placed``)."""
    text = no_mirror(touching(text))
    if barbell(text):
        said = _NEAR.sub("Wide shot", text)
        return f"{feet(said) if alone and not _BAR_AWAY.search(text) else said} {BAR.format(where='' if _BAR_AWAY.search(text) else ' in front of the body')}"
    if not in_bed(text):
        return feet(placed(text)) if alone and _one_handed(text) else text
    kept = _FAR.sub(" ", _SNORE_SEEN.sub("", text) if asleep(_SNORE_SEEN.sub("", text)) else text).strip()
    return kept[:1].upper() + kept[1:]


def bed(prompt: str) -> str:
    """دستورِ عکسِ آدمِ خوابیده با جملهٔ قابش سرِ آن؛ صحنهٔ دیگر ⇐ همان دستور."""
    return f"{sentence(prompt)} {scene(prompt)}" if in_bed(prompt) else prompt


#: روسری و هم‌خانواده‌هایش؛ شالِ گردن («scarf»ِ تنها) نه
_VEIL = re.compile(r"\b(head ?scar(?:f|ves)|hijab|maghnaeh|chador)\b(?:\s+(?:(?:loosely|neatly|softly|tightly)\s+)?(?:over|on|covering|around|wrapped|draped|framing)\b[^,.;]*?(?=,|\.|;|$|\s+and\s+(?!(?:the\s+|her\s+)?(?:hair|ears?|neck)\b)))?", re.IGNORECASE)
_HAIR_WORD = r"(?:long|short|medium|loose|wavy|curly|straight|thick|thin|neat|neatly|soft|shiny|sleek|flowing|messy|tied|braided|natural|dark|light|jet|black|brown|blond|blonde|red|ginger|gr[ae]y|white|silver|golden|auburn|chestnut|honey|visible|beautiful|[a-z]+-[a-z]+(?:-[a-z]+)?)"
_HAIR = re.compile(rf"(?:\b(?:with|and|has|having)\s+)?(?:\b(?:a few|some|her|a|an)\s+)?(?:\b{_HAIR_WORD},?\s+)*\b(?:strands? of (?:{_HAIR_WORD}\s+)*hair|hair|ponytail|braids?|bun|bangs|curls)\b(?:\s+(?:is|are|falling|flowing|tied|pulled|styled|partly|partially|tucked|peeking|visible|down)\b[^,.;]*?(?=,|\.|;|$|\s+(?:under|beneath|and|with)\s+))?(?:\s+(?:under|beneath|underneath|in|with|and)\s+(?=(?:an?|her)\s))?", re.IGNORECASE)
COVERED = "covering all of her hair, the ears and the neck"


def veiled(person: str) -> str:
    """ظاهرِ کسی که روسری دارد، بی وصفِ مو. «long wavy hair, a lavender hijab» دو حرفِ متناقض است و مدل موی بلند را از زیرِ روسری بیرون می‌ریخت (فیلمِ آزمایشیِ ۱۴۰۵/۱۰/۰۸)."""
    if not _VEIL.search(person or "") or COVERED in person:
        return person
    text = _VEIL.sub(r"\1", person)                                    # «over the hair» خودش واژهٔ مو دارد
    text = _VEIL.sub(rf"\1 {COVERED}", _HAIR.sub(" ", text), count=1)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\b(?:with|and)\s*(?=,|$)", "", re.sub(r"\s+,", ",", text))
    text = re.sub(r"(?:,\s*)+,", ",", re.sub(r"\s+,", ",", text)).strip(" ,.")
    return re.sub(r"^((?:an?|the)\s(?:[a-z-]+\s){0,3}(?:woman|girl|lady))\s+(an?\s)", r"\1 with \2", text, flags=re.IGNORECASE)


_HAIR_MOVES = re.compile(r"\b(?:hair|ponytail|braids?|bangs|curls|locks?|strands?)\b", re.IGNORECASE)


def tucked(motion: str, text: str) -> str:
    """حرکتِ کسی که روسری دارد، بی تکان خوردنِ مو. «a strand of hair falls across her cheek» برای زنِ باحجاب مو را از زیرِ روسری بیرون می‌آورد (فیلمِ خبرِ ورزشی، ۱۴۰۵/۱۰/۰۹).

    ``text``: وصفِ صحنه. فقط وقتی در صحنه یک نفر است؛ در صحنهٔ دو نفره شاید موی نفرِ دیگر باشد."""
    motion = no_mirror(motion)
    if not motion or not _VEIL.search(text or "") or len({w.lower() for w in _ONE.findall(text)}) > 1:
        return motion
    said = re.sub(r"\bhair and (?=clothes\b)", "", motion, flags=re.IGNORECASE)
    parts = [p for p in re.split(r"\s*,\s*", said) if not _HAIR_MOVES.search(p)]
    return ", ".join(parts) if parts else said


#: پوششِ پا که مالِ خانه است؛ کفشِ واقعی؛ جای بیرون از خانه؛ خانه یا جایی که کفش پا نمی‌کنند
_HOME_FEET = re.compile(r"\b(?:(is|are) )?(?:(?:an?|his|her|their|pair|of|plain|thick|thin|soft|warm|fluffy|cozy|comfortable|simple|knitted|wool(?:en)?|cotton|light|dark|pale|white|black|gr[ae]y|blue|navy|brown|beige|cream|red|green|pink|purple|lavender|yellow|orange) )*(?:socks|slippers|bare feet|barefoot)\b", re.IGNORECASE)
_REAL_SHOES = re.compile(r"\b(?:shoes?|boots|sandals|sneakers|trainers|loafers|heels)\b", re.IGNORECASE)
_AWAY = re.compile(r"\b(?:doctor|physician|dentist|nurse|pharmacist)['’]s\b|\b(?:clinic|hospital|pharmacy|office|workplace|factory|workshop|street|sidewalk|pavement|park|shop|store|mall|market|supermarket|bakery|restaurant|caf[eé]|coffee shop|gym|school|classroom|university|library|station|airport|bank|bus|train|taxi|greenhouse|farm|construction site)\b|\boutdoors\b", re.IGNORECASE)
_NO_SHOES = re.compile(r"\b(?:bed|bedroom|living room|sofa|couch|armchair|kitchen|bathroom|bathtub|pillow|blanket|mattress|at home|home office|mat|yoga|pilates|karate|judo|taekwondo|pool|beach|mosque)\b", re.IGNORECASE)


def shod(person: str, text: str) -> str:
    """آدمی که لباسِ ثابتش جوراب، دمپایی یا پای برهنه است بیرون از خانه کفش می‌پوشد. ورودی: جملهٔ ظاهر، متنِ صحنه؛ خروجی: همان جمله، با کفش اگر صحنه بیرون از خانه است.

    چرا (۱۴۰۵/۱۰/۰۸): فیلمِ «خوابیدن با دهان باز» مرد را با شلوارِ خانه و جوراب می‌خواست و همان لباس در همهٔ صحنه‌ها می‌ماند؛ در مطبِ پزشک هم با جوراب نشسته بود."""
    if not _HOME_FEET.search(person or "") or _REAL_SHOES.search(person) or not _AWAY.search(text or "") or _NO_SHOES.search(text):
        return person
    return _HOME_FEET.sub(lambda m: ("wears " if m[1] else "") + "white sneakers", person, count=1)


def look(person: str, text: str) -> str:
    """ظاهرِ شخصیت بی چیزهایی که در این قاب دیده نمی‌شود (شلوار و کفش در نمای نزدیک، موی زیرِ روسری همیشه) و با کفش بیرون از خانه. ورودی: جملهٔ ظاهر، متنِ صحنه؛ خروجی: جملهٔ آماده."""
    person = shod(veiled(person), text)
    if kind(text) not in ("hands", "shoulder", "bed", "close", "waist") or not _LOW.search(person or ""):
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


#: چیزِ کوچکِ توی دست که مدلِ ویدیو وسطِ کلیپ به چیزِ دیگری تبدیلش می‌کند؛ کاری که خودش شکلِ آن را عوض می‌کند (باز کردن، ریختن، ورق زدن)
_THING = r"(notebook|notepad|diary|journal|book|booklet|magazine|newspaper|letter|envelope|clipboard|folder|card|phone|smartphone|tablet|cup|mug|glass|bottle|box|bag|wallet|camera|remote)"
_IN_HAND = re.compile(rf"\b(?:hold(?:s|ing)?|carr(?:y|ies|ying)|read(?:s|ing)?|hand(?:s|ing)|tak(?:e|es|ing)|giv(?:e|es|ing)|pass(?:es|ing)|show(?:s|ing)|look(?:s|ing) at(?=\s+(?:his|her|their)\b))\s+(?:up\s+|out\s+|over\s+)?(?:an?|his|her|the|their)\s+(?:[a-z-]+\s+){{0,3}}?{_THING}\b(?!\s+(?:of|full)\b)", re.IGNORECASE)
_RESHAPED = re.compile(r"\b(?:opens|opening|clos\w+|unfold\w*|fold(?:s|ing)|pour\w*|fill\w*|tear\w*|unwrap\w*|unbox\w*|wrap(?:s|ping)|flip\w*|leaf\w*|turn(?:s|ing) (?:the |a |its )?pages?|drops?|breaks?|drink\w*|sip\w*)\b", re.IGNORECASE)


def kept(motion: str, text: str) -> str:
    """جملهٔ حرکت با «چیزِ توی دست همان می‌ماند». ورودی: حرکت، متنِ صحنه؛ بی چنین چیزی، یا وقتی کارِ صحنه شکلش را عوض می‌کند، دست نمی‌خورد.

    فیلمِ «دفترچهٔ سینا» (۱۴۰۵/۱۰/۰۹): دفترچه‌ای که مربی به شاگرد می‌داد وسطِ کلیپ گوشی شد؛ با این جمله دفترچه ماند."""
    found = _IN_HAND.search(text or "")
    if not motion or not found or "stays the same" in motion or _RESHAPED.search(f"{motion} {text}"):
        return motion
    thing = found[1].lower()
    return f"{motion.rstrip(' .')}, the {thing} they hold stays the same {thing}, its shape, size and colour do not change"


#: لرزش و عرق که کسی نخواسته (مدلِ ویدیو از آن بدنِ لرزان می‌سازد) و چیزِ سفتی که تکان بخورد
_UNREST = re.compile(r"\b(?:tremors?|twitch\w*|quiver\w*|shiver\w*|sweat\w*|shimmer\w*|vibrat\w*|puffs? of (?:air|breath)|visible breath)\b|\b(?:hands?|fingers?|arms?|legs?|body|head|lips?|shoulders?|eyelids?)\b[^,;]*\btrembl\w*", re.I)
_SOLID = r"(?:walls?|floors?|ceilings?|tables?|desks?|bench(?:es)?|chairs?|signs?|buildings?|houses?|paint|shel(?:f|ves)|furniture|bed|frame|mirror|street|road|roof)"
_SOLID_MOVES = re.compile(rf"\b(?:ripples?|waves?|pulses?)\b[^,;]*\b{_SOLID}\b|^(?:and\s+)?(?:an?\s+|the\s+)?(?:[a-z-]+\s+){{0,3}}{_SOLID}(?:['’]s\s+[a-z]+)?\s+(?:[a-z]+ly\s+)?(?:rippl|sway|puls|shift|mov|wobbl|bend|breath|flow|glow|expand|tilt|rock)\w*", re.I)
SHAKY = re.compile(r"\s+(?:shakily|tremulously|jerkily)\b", re.IGNORECASE)


def restless(part: str) -> bool:
    """آیا این تکه از جملهٔ حرکت لرزش، پرش یا عرقِ بدن می‌خواهد یا دیوار و میز را تکان می‌دهد؟"""
    return bool(_UNREST.search(part) or _SOLID_MOVES.search(part))


def calm(motion: str) -> str:
    """جملهٔ حرکتِ یک صحنهٔ آدم‌دار بی تکه‌های ``restless``؛ اگر چیزی نماند همان جمله. «دستش آرام بالا می‌آید، انگشتش می‌لرزد» ⇐ «دستش آرام بالا می‌آید»."""
    kept = ""
    for n, part in enumerate(parts := re.split(r"(\s*[,;]\s*|(?<=[.!?])\s+)", SHAKY.sub("", motion or ""))):
        if n % 2 == 0 and part and not restless(part):
            kept += (parts[n - 1] if n and kept else "") + part
        elif n % 2 == 0 and part[-1:] in (".", "!") and kept and kept[-1] not in ".!?":
            kept += "."                                                  # پایانِ جمله با تکهٔ برداشته نرود
    kept = re.sub(r"\s*[,;]\s*$", "", kept).strip()
    return kept if len(kept.split()) >= 4 else (motion or "")


#: چیزهایی که مدلِ متن بی‌دلیل وسطِ حرکت می‌آورد، و واژه‌هایی که اگر در متنِ عکس باشند یعنی آن چیز واقعاً هست
_THINGS = {
    r"water|stream|drops?|droplets?|puddle": r"water\w*|pour\w*|drink\w*|rain\w*|fountain|river|sea|lake|pool|stream|sprinkler|hose|tap|wash\w*|flood\w*|wet|spray\w*|drops?|droplets?|bath\w*|shower",
    r"(?:watering )?can|jug|kettle|saucer": r"water(?:ing|s)|can|jug|kettle|pour\w*|saucer|tea\w*",
    r"cup|mug|glass|bottle": r"cup|mug|glass|bottle|tea|coffee|drink\w*|juice|milk",
    r"phone|tablet|laptop|screen": r"\w*phone|mobile|tablet|laptop|computer|screen|monitor|desk",
    r"door|curtains?": r"door\w*|gate|curtains?|window\w*|entrance",
    r"dogs?|cats?|birds?|butterfl(?:y|ies)|bees?": r"dogs?|cats?|kittens?|pupp(?:y|ies)|birds?|butterfl(?:y|ies)|bees?|pets?|animals?|garden|park|flower\w*",
    r"smoke|steam|fire|flames?": r"smoke|steam\w*|fire\w*|flames?|hot|tea|coffee|soup|cook\w*|stove|oven|kettle|grill|boil\w*|candle\w*|kitchen",
    r"glasses|spectacles|goggles|sunglasses": r"\w*glasses|spectacles|goggles",
    r"reflections?|mirrors?": r"mirror\w*|window\w*|water\w*|glass\w*|screen\w*|lake|river|pool|puddle\w*",
    r"dust\w*|specks?|motes?|particles?|crumbs?|sparks?|sparkles?|confetti|feathers?|snow\w*|petals?": r"dust\w*|sand\w*|sweep\w*|saw\w*|wood\w*|flour|bak\w+|bread|crumbs?|weld\w*|spark\w*|party|confetti|feathers?|birds?|snow\w*|winter|petals?|flower\w*|roses?|blossom\w*",
    r"leaf|leaves|foliage|branch(?:es)?": r"leaf|leaves|foliage|branch(?:es)?|plants?|potted|ferns?|trees?|garden\w*|park|forest|jungle|bush(?:es)?|flower\w*|roses?|vines?|grass|farm\w*|orchard|crops?|herbs?|autumn",
    r"ball|book|pen|knife|spoon|basket|bag": "",
    # «نسیم» در باشگاهِ سربسته: مدل از آن زیراندازِ موج‌دار و لباسِ در باد می‌سازد (۱۴۰۵/۱۰/۰۹)
    r"breezes?|winds?|gusts?|drafts?": r"wind\w*|breez\w*|storm\w*|outdoors?|outside|open air|garden\w*|yard|courtyard|park|streets?|alley|field|farm\w*|beach|sea|coast|river|lake|mountain\w*|hills?|forest|jungle|trees?|roof\w*|balcony|terrace|sky|flags?|kite|fan|desert",
    # «یک نخ از لبهٔ دستمال باز می‌شود» در کلیپ خطِ سیاهی زیرِ بینیِ مرد شد (۱۴۰۵/۱۰/۰۹)
    r"threads?|strings?|yarn|fray\w*|teardrops?|tears?(?= (?:roll|run|fall|stream|down|on)\w*)|drool\w*|saliva|stains?": r"threads?|string\w*|yarn|sew\w*|knit\w*|embroider\w*|loom|kite|guitar|violin|harp|tears?|cry\w*|weep\w*|sad\w*|stains?|spill\w*",
}

#: چیزی که وسطِ کلیپ پیدا یا گم شود: مدلِ ویدیو آن را از هیچ می‌سازد («بازتابِ دکتر در عینکش پیدا می‌شود»، مردی که عینک نداشت؛ فیلمِ آزمایشیِ ۱۴۰۵/۱۰/۰۸)
_FROM_NOTHING = re.compile(r"\b(?:appears?|appearing|disappears?|disappearing|vanish\w*|emerg\w+|materiali[sz]\w*|fades? (?:in|out|away)|pops? up|unravel\w*)\b", re.I)

#: نوری که روی آدم جابه‌جا شود رنگِ لباس و پوستش را عوض می‌کند (پیراهنِ سبز وسطِ کلیپ قهوه‌ای شد و برگشت)
_LIGHT = re.compile(r"\b(?:sun(?:light|beams?|rays?|set|rise)?|rays?|light(?:ing)?|shadows?|glow\w*|shin(?:e|es|ing)|bright\w*)\b", re.I)
_ANYONE = re.compile(r"\b(?:\w*wom[ae]n|\w*m[ae]n|person|people|girl|boy|child|he|she)\b", re.I)


def grounded(said: str, picture: str, lead: bool = False) -> str:
    """جملهٔ حرکت بی تکه‌هایی که چیزی را می‌آورند که در متنِ عکس نیست، و در نمای آدم‌دار بی تغییرِ نور.

    کارِ اصلی (تکهٔ اول) چنین باشد ⇐ خالی، تا جملهٔ پیش‌فرض بیاید؛ با ``lead=True`` تکهٔ اول هر چه باشد می‌ماند (حرکتی که خودِ کاربر نوشته)."""
    somebody = bool(_ANYONE.search(picture or ""))

    def made_up(part: str) -> bool:
        """آیا این تکه چیزی را نام می‌برد که عکس ندارد، یا نورِ روی آدم را عوض می‌کند؟"""
        if restless(part) or _FROM_NOTHING.search(part) or (somebody and _LIGHT.search(part)):
            return True
        for things, proof in _THINGS.items():
            for word in re.findall(rf"\b(?:{things})\b", part, re.I):
                if not re.search(rf"\b(?:{proof or re.escape(word)})\b", picture or "", re.I):
                    return True
        return False

    parts = [re.sub(r"^and\s+", "", p) for p in re.split(r"\s*[,;]\s*|(?<=[.!?])\s+", SHAKY.sub("", said or "")) if p]
    if not parts or (made_up(parts[0]) and not lead):
        return (said or "") if lead else ""
    kept = ", ".join(p for n, p in enumerate(parts) if not made_up(p) or (lead and n == 0))
    return kept if lead or len(kept.split()) >= 5 else ""
