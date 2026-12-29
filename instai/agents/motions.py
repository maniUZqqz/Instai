"""حرکتِ هر نما: بعد از استوری‌بورد یک پرسشِ کوچک از مدلِ متن می‌پرسد «از همین عکس، چه چیزی و چطور تکان می‌خورد؟» و جواب در `motion` ِ نما می‌نشیند.

چرا: مدلِ متنِ محلی در استوری‌بوردِ بلند `motion` را خالی می‌گذاشت (۸ نما از ۸) و مدلِ ویدیو فقط «همین کار را طبیعی ادامه می‌دهد» می‌شنید؛ مردی که
آب می‌ریخت همان‌جا یخ می‌زد. پرسشِ جدا و کوتاه جواب می‌گیرد.
چطور: حرکتِ کوچک و ادامهٔ همان عکس خواسته می‌شود (راه رفتن، چرخیدن و برداشتنِ چیزِ تازه جایی است که مدلِ ویدیو دست و پا را خراب می‌کند).
نمونه‌ای در پرسش نیست، چون مدلِ کوچک آن را کپی می‌کرد: مردی که فقط گلدان در دست داشت «آب باریک روی خاک ریخت» و مدلِ ویدیو از هیچ گلدانِ دومی ساخت
(۱۴۰۵/۱۰/۰۸). `grounded` هم تکه‌ای را که چیزِ نبوده‌ای (آب، فنجان، گوشی، حیوان …) می‌آورد برمی‌دارد.
حرکتِ دوربین این‌جا نوشته نمی‌شود: `hero.motion_of` آن را از دوربینِ خودِ نما می‌گذارد.
که صدا می‌زند: `roles.storyboarder`. نشد ⇐ `motion` خالی می‌ماند و `hero.motion_of` جملهٔ پیش‌فرض را می‌گوید. همتای NM: `motion_prompt` در `video_script`.

What moves in every shot: a small second question after the storyboard fills the empty `motion` fields."""
from __future__ import annotations

import logging
import re

from . import schemas
from .cast import MARK
from .runner import AgentError, call_json

log = logging.getLogger("instai.motions")

#: فن‌هایی که در نسخهٔ نهایی ویدیو می‌شوند (نمای عروسکی وقتی شخصیتش عروسک ندارد: `hero.acted`)
MOVING = ("puppet_2d", "wan_i2v", "wan_flf")
_PERSIAN = re.compile("[\u0600-\u06ff]")

SYSTEM = (
    "You direct the movement of short clips. A video model starts from each numbered picture and turns it into 4 to 6 seconds of video. For EVERY picture write 'motion': 12 to 30 English words that say "
    "what moves, starting from exactly that picture. First the ONE action of the person or animal: small, slow and complete, the next natural moment of what they are already doing, with the things "
    "this picture names and nothing else. Then one small living detail (a breath, a blink, cloth, leaves, steam).\n"
    "Rules, because the video model breaks bodies otherwise: nobody walks away, turns around, sits down or stands up; hands keep holding what they hold and never pick up or put down anything new; both feet "
    "stay where they are; nobody talks; nothing appears, disappears or changes shape; with a person in the picture the light and the colours stay as they are. Only what a camera can see: no smells, sounds or feelings, and steam only over something hot; nobody trembles, twitches or sweats, and solid things (walls, floors, furniture, signs) never move. A picture without a person: only light, air, water, leaves or steam move. "
    "Say 'the man', 'the woman' or 'the cat', never a name. Do not describe the picture, the clothes or the place again, and never mention the camera.")


def _open(shot: dict) -> bool:
    """نمایی که ویدیو می‌شود و هنوز حرکت ندارد؛ حرکتِ ورزشیِ فهرست جملهٔ سنجیدهٔ خودش را دارد."""
    from . import moves

    return shot.get("technique") in MOVING and not (shot.get("motion") or "").strip() and moves.guide_for(shot.get("image_prompt") or "") is None


def clean(text: str) -> str:
    """جملهٔ حرکت، یک‌دست: بی جملهٔ دوربین و بی نقطهٔ پایان؛ فارسی، خیلی کوتاه یا خیلی بلند ⇐ خالی یا کوتاه‌شده."""
    parts = [p.strip(" ,;") for p in re.split(r"(?<=[.!?;])\s+", re.sub(r"\s+", " ", text or "").strip()) if p.strip(" .,;")]
    said = " ".join(p for p in parts if "camera" not in p.lower()).strip(" .,;")
    words = said.split()
    return "" if len(words) < 5 or _PERSIAN.search(said) else " ".join(words[:45]).strip(" .,;")


#: چیزهایی که مدلِ متن بی‌دلیل وسطِ حرکت می‌آورد، و واژه‌هایی که اگر در متنِ عکس باشند یعنی آن چیز واقعاً هست
_THINGS = {
    r"water|stream|drops?|droplets?|puddle": r"water\w*|pour\w*|drink\w*|rain\w*|fountain|river|sea|lake|pool|stream|sprinkler|hose|tap|wash\w*|flood\w*|wet|spray\w*|drops?|droplets?|bath\w*|shower",
    r"(?:watering )?can|jug|kettle|saucer": r"water(?:ing|s)|can|jug|kettle|pour\w*|saucer|tea\w*",
    r"cup|mug|glass|bottle": r"cup|mug|glass|bottle|tea|coffee|drink\w*|juice|milk",
    r"phone|tablet|laptop|screen": r"\w*phone|mobile|tablet|laptop|computer|screen|monitor|desk",
    r"door|curtains?": r"door\w*|gate|curtains?|window\w*|entrance",
    r"dogs?|cats?|birds?|butterfl(?:y|ies)|bees?": r"dogs?|cats?|kittens?|pupp(?:y|ies)|birds?|butterfl(?:y|ies)|bees?|pets?|animals?|garden|park|flower\w*",
    r"smoke|steam|fire|flames?": r"smoke|steam\w*|fire\w*|flames?|hot|tea|coffee|soup|cook\w*|stove|oven|kettle|grill|boil\w*|candle\w*|kitchen",
    r"ball|book|pen|knife|spoon|basket|bag": "",
}


#: نوری که روی آدم جابه‌جا شود رنگِ لباس و پوستش را عوض می‌کند (پیراهنِ سبز وسطِ کلیپ قهوه‌ای شد و برگشت)
_LIGHT = re.compile(r"\b(?:sun(?:light|beams?|rays?|set|rise)?|rays?|light(?:ing)?|shadows?|glow\w*|shin(?:e|es|ing)|bright\w*)\b", re.I)
_SOMEBODY = re.compile(r"\b(?:\w*wom[ae]n|\w*m[ae]n|person|people|girl|boy|child|he|she)\b", re.I)


#: لرزش و عرق که کسی نخواسته (مدلِ ویدیو از آن بدنِ لرزان می‌سازد) و چیزِ سفتی که تکان بخورد
_UNREST = re.compile(r"\b(?:tremors?|twitch\w*|quiver\w*|shiver\w*|sweat\w*|shimmer\w*|vibrat\w*|puffs? of (?:air|breath)|visible breath)\b|\b(?:hands?|fingers?|arms?|legs?|body|head|lips?|shoulders?|eyelids?)\b[^,;]*\btrembl\w*", re.I)
_SOLID = r"(?:walls?|floors?|ceilings?|tables?|desks?|bench(?:es)?|chairs?|signs?|buildings?|houses?|paint|shel(?:f|ves)|furniture|bed|frame|mirror|street|road|roof)"
_SOLID_MOVES = re.compile(rf"\b(?:ripples?|waves?|pulses?)\b[^,;]*\b{_SOLID}\b|^(?:and\s+)?(?:an?\s+|the\s+)?(?:[a-z-]+\s+){{0,3}}{_SOLID}(?:['’]s\s+[a-z]+)?\s+(?:[a-z]+ly\s+)?(?:rippl|sway|puls|shift|mov|wobbl|bend|breath|flow|glow|expand|tilt|rock)\w*", re.I)


def grounded(said: str, picture: str) -> str:
    """جملهٔ حرکت بی تکه‌هایی که چیزی را می‌آورند که در متنِ عکس نیست، و در نمای آدم‌دار بی تغییرِ نور. کارِ اصلی (تکهٔ اول) چنین باشد ⇐ خالی، تا جملهٔ پیش‌فرض بیاید."""
    somebody = bool(_SOMEBODY.search(picture or ""))

    def made_up(part: str) -> bool:
        """آیا این تکه چیزی را نام می‌برد که عکس ندارد، یا نورِ روی آدم را عوض می‌کند؟"""
        if _UNREST.search(part) or _SOLID_MOVES.search(part) or (somebody and _LIGHT.search(part)):
            return True
        for things, proof in _THINGS.items():
            for word in re.findall(rf"\b(?:{things})\b", part, re.I):
                if not re.search(rf"\b(?:{proof or re.escape(word)})\b", picture, re.I):
                    return True
        return False

    said = re.sub(r"\s+(?:shakily|tremulously|jerkily)\b", "", said)
    parts = [p for p in re.split(r"\s*[,;]\s*|(?<=[.!?])\s+", said) if p]
    if not parts or made_up(parts[0]):
        return ""
    kept = ", ".join(p for p in parts if not made_up(p))
    return kept if len(kept.split()) >= 5 else ""


def fill(storyboard: dict, meta: dict, provider=None) -> int:
    """`motion` ِ خالیِ نماهای ویدیویی را پر می‌کند (درجا). خروجی: چند نما پر شد. هرگز استوری‌بورد را خراب نمی‌کند."""
    shots = [sh for sc in storyboard.get("scenes", []) for sh in sc.get("shots", []) if _open(sh)]
    if not shots:
        return 0
    lines = []
    for n, s in enumerate(shots, 1):
        sentences = re.split(r"(?<=[.!?])\s+", s.get("image_prompt") or s.get("description") or "")
        lines.append(f"{n}. " + " ".join(x for x in sentences if not MARK.match(x)))           # ظاهرِ شخصیت این‌جا فقط حواسِ مدل را پرت می‌کند
    try:
        res = call_json("motions", schemas.MOTIONS, system=SYSTEM, user="Pictures:\n" + "\n".join(lines), meta={**{k: v for k, v in meta.items() if k != "identity_brief"}, "motion_shots": len(shots)},
                        provider=provider, max_tokens=1800, max_attempts=2, temperature=0.3)
    except AgentError as e:
        log.warning("the movement of the shots could not be written: %s", e)
        return 0
    done = 0
    for row in res.data.get("motions") or []:
        n, said = int(row.get("shot") or 0), clean(str(row.get("motion") or ""))
        said = grounded(said, shots[n - 1].get("image_prompt") or "") if 1 <= n <= len(shots) else ""
        if said and not shots[n - 1].get("motion"):
            shots[n - 1]["motion"] = said
            done += 1
    return done
