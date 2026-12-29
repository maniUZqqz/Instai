"""عکسِ نماهایی که وصفِ درستی ندارند: یک پرسشِ کوچک از مدلِ متن می‌پرسد «برای این جمله دوربین چه می‌بیند؟» و جواب در `image_prompt` می‌نشیند.

چرا: وقتی استوری‌بوردِ بلند از دستِ مدلِ محلی برنیاید، استوری‌بوردِ یدکی از روی فیلم‌نامه ساخته می‌شود و وصفِ عکسش تکه‌ای از خودِ جملهٔ فارسی بود. مدلِ عکس فارسی نمی‌فهمد و چیزِ بی‌ربط
می‌کشید (۱۴۰۵/۱۰/۰۸، قسمتِ «خوابیدن با دهان باز»). همین برای نمایی هم هست که مدل وصفش را فارسی نوشته است.
که صدا می‌زند: `roles.storyboarder`، پیش از `cast` و `motions`. نشد ⇐ وصفِ قبلی می‌ماند. همتای NM: ‏`_scene_words` در نویسندهٔ متنِ ویدیو که وصفِ صحنه را همیشه انگلیسی می‌خواهد.

What the camera sees for a line: a small question that fills the picture descriptions the picture model cannot read."""
from __future__ import annotations

import logging
import re

from .runner import AgentError, call_json

log = logging.getLogger("instai.pictures")
_PERSIAN = re.compile("[\u0600-\u06ff]")

PICTURES = {
    "type": "object", "required": ["pictures"],
    "properties": {"pictures": {"type": "array", "maxItems": 60, "items": {
        "type": "object", "required": ["shot", "picture"], "properties": {"shot": {"type": "integer"}, "picture": {"type": "string", "minLength": 1}}}}},
}

SYSTEM = (
    "You choose the pictures of a short film; every picture is a %s frame. You get the subject of the film and its numbered spoken lines. For EVERY line write 'picture': 20 to 45 ENGLISH words that describe ONE "
    "still picture which shows exactly what the line talks about, so that somebody who watches without sound understands it: first the framing (wide shot, waist-up shot, close-up), then the "
    "person or the thing the line names and the ONE plain action it is doing, then the real place where this happens with two or three things in it.\n"
    "Rules: the picture of a line belongs to the subject of the film, never scenery or a city sight the line does not talk about; change the framing from picture to picture; the same person stays the "
    "same through the film and is described with the same words; people are Iranians of today in ordinary modest clothes, a woman wears a neat headscarf; nobody holds or looks at written words, "
    "signs, posters or screens with text; no arrows, icons, diagrams or thought bubbles; no feelings or abstract ideas, only what a camera can see. English only.")


def unreadable(prompt: str) -> bool:
    """آیا وصفِ عکس برای مدلِ عکس خوانا نیست (خالی، یا جمله‌ای فارسی در آن است)؟ یک نامِ فارسیِ تنها اشکالی ندارد."""
    text = (prompt or "").strip()
    return not text or len([w for w in text.split() if _PERSIAN.search(w)]) > 3


def clean(text: str) -> str:
    """وصفِ عکس، یک‌دست: انگلیسی، دست‌کم هشت واژه و حداکثر ۶۰؛ وگرنه خالی."""
    said = re.sub(r"\s+", " ", text or "").strip(" .,;\"'")
    words = said.split()
    return "" if len(words) < 8 or _PERSIAN.search(said) else " ".join(words[:60]).strip(" .,;")


def fill(storyboard: dict, meta: dict, provider=None) -> int:
    """وصفِ ناخوانای عکسِ نماها را (درجا) با جوابِ همان پرسشِ کوچک عوض می‌کند. خروجی: چند نما وصفِ تازه گرفت. هرگز استوری‌بورد را خراب نمی‌کند."""
    shots = [sh for sc in storyboard.get("scenes", []) for sh in sc.get("shots", [])]
    todo = [(n, sh) for n, sh in enumerate(shots, 1) if sh.get("technique") != "motion_graphics" and unreadable(sh.get("image_prompt") or "")]
    if not todo:
        return 0
    script = meta.get("script") or {}
    about = str(script.get("title") or meta.get("episode_title") or "").strip()
    lines = [f"{n}. {(sh.get('narration') or sh.get('description') or '').strip()}" for n, sh in enumerate(shots, 1)]
    user = (f"Subject of the film: {about}\n" if about else "") + (f"Look of the pictures: {meta['visual_style']}\n" if meta.get("visual_style") else "") + "Lines:\n" + "\n".join(lines)
    try:
        res = call_json("pictures", PICTURES, system=SYSTEM % (meta.get("frame") or "vertical 9:16"), user=user, meta={**{k: v for k, v in meta.items() if k != "identity_brief"}, "picture_shots": len(shots)},
                        provider=provider, max_tokens=2600, max_attempts=2, temperature=0.4)
    except AgentError as e:
        log.warning("the pictures of the shots could not be written: %s", e)
        return 0
    said = {int(r.get("shot") or 0): clean(str(r.get("picture") or "")) for r in res.data.get("pictures") or []}
    style, done = str(meta.get("visual_style") or "").strip(), 0
    for n, sh in todo:
        if said.get(n):
            sh["image_prompt"] = f"{said[n]}. {style}".strip(" .") if style else said[n]
            done += 1
    return done
