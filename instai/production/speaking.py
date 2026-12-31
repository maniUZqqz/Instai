"""کسی که در نما حرف می‌زند، دهانش هم حرف می‌زند: وقتی جملهٔ نما را یکی از شخصیت‌ها می‌گوید و خودش در همان عکس دیده می‌شود، به مدلِ ویدیو گفته می‌شود
لب‌های همان آدم تکان بخورد و دیگری گوش کند.

چرا: دستورِ حرکت می‌گفت «هیچ‌کس حرف نمی‌زند» (برای فیلمِ راوی‌دار درست است). در داستانِ گفت‌وگویی، «سینا» چهار جمله را با دهانِ بسته گفت و بیننده نمی‌فهمید
صدای کیست (فیلمِ «دفترچهٔ سینا»، ۱۴۰۵/۱۰/۰۹).
چطور: ظاهرِ گوینده (`CharacterLock.anchor`) را `agents/cast.py` سرِ متنِ نما گذاشته است؛ اگر همان جمله آن‌جا باشد یعنی گوینده در قاب است. نمایی که صورتش دیده
نمی‌شود (پشت به دوربین، سر در دست، خواب، فقط دست‌ها) دست نمی‌خورد. لب‌خوانیِ دقیق نیست؛ در انیمه هم نیست: لب باز و بسته می‌شود تا معلوم باشد چه کسی حرف می‌زند.
که صدا می‌زند: `hero.video_prompt`.

Whoever speaks a line and is seen in that shot also moves the lips; the others listen."""
from __future__ import annotations

import re

from . import framing

#: صورتِ گوینده دیده نمی‌شود
_HIDDEN = re.compile(r"\b(?:head|face)\b[^.;]{0,24}\bin (?:his|her|their) (?:hands|arms|palms)\b|\b(?:from behind|seen from the back|back view|back (?:is )?(?:to|towards) (?:the )?(?:camera|viewer|us))\b|"
                     r"\bface\b[^.;]{0,20}\b(?:hidden|buried|covered)\b|\b(?:asleep|sleeping|sleeps|silhouette)\b", re.I)
_WEAR = re.compile(r"\b(?:shirt|t-shirt|dress|jacket|coat|manteau|sweater|jumper|hoodie|suit|uniform|blouse|robe|vest|cardigan|overalls|kimono|armou?r|cloak|scarf|headscarf)\b", re.I)
_AGE = re.compile(r"\s*\b(?:(?:of|aged)\s+)?(?:about|around|roughly|approximately|some)?\s*\d+[\s-]*(?:years?[\s-]*old|year-old)?\b", re.I)
_HER = re.compile(r"\b(?:woman|girl|lady|mother|grandmother|queen|princess|female)\b", re.I)
_HIM = re.compile(r"\b(?:man|boy|father|grandfather|king|prince|male|guy)\b", re.I)
_NOBODY_TALKS = re.compile(r"\s*,?\s*(?:and\s+)?(?:one of them nods slowly while the other listens|(?:nobody|no one) talks|(?:his|her|the|their) (?:lips|mouth) (?:stays?|remains?|kept) (?:closed|shut))", re.I)

#: «خیره می‌ماند» با «حرف می‌زند» جور نیست: مدل خیره شدن را می‌کشد و دهان بسته می‌ماند (نمای سومِ همان فیلم، ۱۴۰۵/۱۰/۱۰)
_STARES = re.compile(r"\b(?:(?:continues?|persists?|keeps?|remains?|goes on)(?: to| in| on)? )?(?:gaz|star|look)(?:e|es|ing|s)?(?: \w+ly)? (?:ahead|(?:in|into|to) the distance|straight ahead)\b", re.I)


def called(look: str) -> str:
    """گوینده را کوتاه و قابلِ تشخیص می‌نامد. ورودی: جملهٔ ظاهرِ او؛ خروجی: «the man with short black hair in the plain dark green t-shirt»."""
    parts = [p.strip() for p in (look or "").split(",") if p.strip()]
    if not parts:
        return ""
    first = re.sub(r"\s+", " ", _AGE.sub(" ", parts[0])).strip()
    first = re.sub(r"^(?:an?|the)\s+", "", first, flags=re.I)
    wear = next((re.sub(r"^(?:an?|the|in|wearing)\s+", "", p, flags=re.I) for p in parts[1:] if _WEAR.search(p)), "")
    return f"the {first}" + (f" in the {wear}" if wear else "")


def look_of(shot) -> str:
    """جملهٔ ظاهرِ گویندهٔ این نما، اگر گوینده یکی از شخصیت‌های صفحه است و ظاهرش ثبت شده؛ راوی یا ناشناس ⇐ خالی."""
    name = (getattr(shot, "speaker", "") or "").strip()
    page = getattr(getattr(getattr(getattr(shot, "scene", None), "episode", None), "series", None), "page", None)
    if not name or page is None:
        return ""
    from instai.agents.cast import clean_look
    from instai.identity.models import CharacterLock

    lock = CharacterLock.objects.filter(character__page=page, character__name=name).exclude(anchor="").first()
    return clean_look(lock.anchor) if lock else ""


def add(move: str, picture: str, look: str) -> str:
    """جملهٔ حرکت به‌اضافهٔ «همین آدم حرف می‌زند». ورودی: حرکت، متنِ کاملِ عکس (با جمله‌های ظاهر)، ظاهرِ گوینده؛ گوینده در قاب نیست یا صورتش پیدا نیست ⇐ همان حرکت."""
    from instai.agents.cast import MARK

    seen = [m.group(1).strip(" .") for part in re.split(r"(?<=[.!?])\s+", picture or "") for m in [MARK.match(part)] if m]
    told = re.sub(r"(?:Main|Second|Third) character: [^.]*\.\s*", "", picture or "")
    if not look or look not in seen or _HIDDEN.search(told) or framing.kind(picture) == "hands":
        return move
    person = "her" if _HER.search(look) else "his" if _HIM.search(look) else "the"
    lips = f"{person} lips open and close in small speaking movements all the time"
    rest = _STARES.sub("nods slightly with the words", _NOBODY_TALKS.sub("", move or "")).strip(" ,.")
    if len(seen) == 1:
        he = {"her": "she", "his": "he"}.get(person, "the speaker")
        before, camera, after = rest.partition(", the camera ")                          # پیش از جملهٔ دوربین: آنچه آخر می‌آید کمتر دیده می‌شود
        return f"{before}, {he} is talking, {lips}{camera}{after}"
    return f"{called(look)} is talking, {lips}, the other one listens with a closed mouth, {rest[:1].lower() + rest[1:]}"
