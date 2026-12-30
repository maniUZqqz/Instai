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

from instai.production import framing

from . import schemas
from .cast import _SEVERAL, MARK
from .runner import AgentError, call_json

log = logging.getLogger("instai.motions")

#: فن‌هایی که در نسخهٔ نهایی ویدیو می‌شوند (نمای عروسکی وقتی شخصیتش عروسک ندارد: `hero.acted`)
MOVING = ("puppet_2d", "wan_i2v", "wan_flf")
_PERSIAN = re.compile("[\u0600-\u06ff]")
#: جملهٔ ظاهرِ شخصیت سرِ پرامپت
MARK_OF = re.compile(r"(?:Main|Second|Third) character: [^.]*\.\s*")

SYSTEM = (
    "You direct the movement of short clips. A video model starts from each numbered picture and turns it into 4 to 6 seconds of video. For EVERY picture write 'motion': 12 to 30 English words that say "
    "what moves, starting from exactly that picture. First the ONE action of the person or animal: the picture shows it going on, and it is STILL going on at the last moment of the clip, small, slow and steady, with the things "
    "this picture names and nothing else. Never write that it stops, ends, is finished, let go, lowered or put away: the clip would then show something else than the story tells. Then one small living detail (a breath, a blink, cloth, leaves, steam).\n"
    "Rules, because the video model breaks bodies otherwise: nobody walks away, turns around, sits down or stands up; hands keep holding what they hold and never pick up or put down anything new; both feet "
    "stay where they are; nobody talks; nothing appears, disappears or changes shape; with a person in the picture the light and the colours stay as they are. Only what a camera can see: no smells, sounds or feelings, and steam only over something hot; nobody trembles, twitches or sweats, and solid things (walls, floors, furniture, signs) never move. A picture without a person: only light, air, water, leaves or steam move. "
    "Say 'the man', 'the woman' or 'the cat', never a name. Do not describe the picture, the clothes or the place again, and never mention the camera.")


#: نمای چندنفره: کارِ دستِ یکی روی تنِ دیگری جایی است که مدلِ ویدیو دو بدن را در هم می‌برد
TOGETHER = "The people stay where they are and breathe calmly, one of them nods slowly while the other listens, their hands keep still"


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


#: «دستمال را رها می‌کند»، «دیگر چانه نمی‌مالد»: کلیپ از موضوعِ جمله دور می‌شد (۵ نما از ۶ در فیلمِ آزمایشیِ ۱۴۰۵/۱۰/۰۹)
_ENDS = re.compile(r"\b(?:stops?|stopping|stopped|ceas\w+|ends?|ending|finish\w*|complet\w+|conclud\w*|releas\w+|lets? go|letting go|stills?(?= (?:on|in|at|after|as|for|over|against)\b)|"
                   r"com(?:es?|ing) to (?:a |an )?(?:rest|stop|halt|end)|lower(?:s|ing)|pull(?:s|ing)? away|mov(?:es?|ing) away|withdraw\w*|puts? (?:it |them )?(?:down|away)|after \w+ing)\b", re.I)


def goes_on(said: str, picture: str) -> str:
    """جملهٔ حرکت بی «تمام شدنِ کار»: تکه‌ای که کار را به پایان می‌برد کنار می‌رود، مگر خودِ عکس همان را نشان دهد؛ کارِ اصلی تمام شود ⇐ خالی، تا جملهٔ «همین کار را ادامه می‌دهد» بیاید."""
    seen = (picture or "").lower()

    def over(part: str) -> bool:
        """آیا این تکه کارِ عکس را تمام می‌کند؟"""
        return any(m.group(0).lower()[:4] not in seen for m in _ENDS.finditer(part))

    parts = [p for p in re.split(r"\s*[,;]\s*", said or "") if p]
    if not parts or over(parts[0]):
        return ""
    return ", ".join(p for p in parts if not over(p))


#: فقط چیزهایی تکان می‌خورند که در خودِ عکس هستند (قاعده‌اش در فایلِ مشترک با NM است)
grounded = framing.grounded


def fill(storyboard: dict, meta: dict, provider=None) -> int:
    """`motion` ِ خالیِ نماهای ویدیویی را پر می‌کند (درجا). خروجی: چند نما پر شد. هرگز استوری‌بورد را خراب نمی‌کند."""
    shots = [sh for sc in storyboard.get("scenes", []) for sh in sc.get("shots", []) if _open(sh)]
    if not shots:
        return 0
    done = 0
    for s in shots:
        if _SEVERAL.search(MARK_OF.sub("", s.get("image_prompt") or "")):
            s["motion"] = TOGETHER
            done += 1
    shots = [s for s in shots if not s.get("motion")]
    if not shots:
        return done
    lines = []
    for n, s in enumerate(shots, 1):
        sentences = re.split(r"(?<=[.!?])\s+", s.get("image_prompt") or s.get("description") or "")
        lines.append(f"{n}. " + " ".join(x for x in sentences if not MARK.match(x)))           # ظاهرِ شخصیت این‌جا فقط حواسِ مدل را پرت می‌کند
    try:
        res = call_json("motions", schemas.MOTIONS, system=SYSTEM, user="Pictures:\n" + "\n".join(lines), meta={**{k: v for k, v in meta.items() if k != "identity_brief"}, "motion_shots": len(shots)},
                        provider=provider, max_tokens=1800, max_attempts=2, temperature=0.3)
    except AgentError as e:
        log.warning("the movement of the shots could not be written: %s", e)
        return done
    for row in res.data.get("motions") or []:
        n, said = int(row.get("shot") or 0), clean(str(row.get("motion") or ""))
        picture = MARK_OF.sub("", shots[n - 1].get("image_prompt") or "") if 1 <= n <= len(shots) else ""
        said = goes_on(grounded(said, picture), picture) if picture else ""
        if said and not shots[n - 1].get("motion"):
            shots[n - 1]["motion"] = said
            done += 1
    return done
