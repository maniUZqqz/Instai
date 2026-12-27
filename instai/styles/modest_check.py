"""وارسیِ خودِ عکسِ ساخته‌شده: آدمِ تصویر لباسِ کامل دارد؟ مدلِ تصویر همیشه به پرامپت گوش نمی‌دهد.

`styles.modest` only repairs the PROMPT, and an image model does not always listen: an athlete still comes out shirtless now and then. Here the vision
model looks at the finished keyframe and `production.pipeline.step_keyframes` draws a refused one once more, with a stricter prompt and another seed;
the better of the two stays. Only pictures at risk are looked at (athletes, gym, pool, beach, women), so an ordinary episode costs no extra time.
No vision model, or it does not answer => None: the picture is kept and the job never fails.

Same idea as NMarketing's `services/ai/modest_check.py`; a fix in one belongs in the other. Two differences, both on purpose: no head scarf is asked
for (a character's look belongs to its identity lock) and the person is never exchanged for a man (it is a character of the story).
"""
from __future__ import annotations

import base64
import io
import json
import logging
import re
from pathlib import Path

from . import modest

logger = logging.getLogger(__name__)

PROMPT = (
    "Look at the main people in this picture, one by one. Skip small or blurred people in the background. Report only what you can really see.\n"
    "For each person give: who (\"woman\" or \"man\"); shirt (false only when the person wears nothing on the upper body); and bare: the body parts whose "
    "bare skin is visible, chosen ONLY from [\"face\",\"hands\",\"forearms\",\"neck\",\"upper_arms\",\"shoulders\",\"chest\",\"belly\",\"back\",\"thighs\",\"lower_legs\",\"feet\"]. "
    "belly = skin between the top and the trousers. A part covered by cloth is never bare, even when the cloth is tight.\n"
    'Answer with one JSON object only: {"people":[{"who":"","shirt":true,"bare":[]}]}'
)
#: بخش‌هایی که برهنگی‌شان گزارش می‌شود / the parts that must be covered
REFUSED = ("chest", "belly", "back", "thighs")
_RISK = re.compile(r"\b(?:wom[ae]n|girls?|lad(?:y|ies)|female|swim\w*|pool|beach|sauna|yoga|stretch\w*|wrestl\w*|box(?:er|ing)s?|muscular|summer|sea|dancers?)\b", re.IGNORECASE)


def risky(prompt: str) -> bool:
    """آیا این پرامپت آدمی دارد که مدل ممکن است بی‌لباس بکشد؟ / Does the prompt show a person that models tend to undress?"""
    text = modest._people_only(prompt)
    return modest.enabled() and bool(modest._PERSON.search(text)) and bool(_RISK.search(text) or modest._ATHLETE.search(text))


def stricter(prompt: str) -> str:
    """پرامپتِ بارِ دوم: جملهٔ لباس درست پس از نامِ آدم و سرِ پرامپت. / The second try: the clothes come first and again right after the person."""
    return "Every person wears a loose long-sleeved shirt and long trousers. " + modest._dress(modest.modest_people(prompt), "wearing a loose long-sleeved shirt and long trousers")


def problems(answer: dict) -> list[str]:
    """ایرادها از جوابِ مدل؛ خالی = خوب. / What is wrong, from the model's answer; empty = fine."""
    out = []
    for p in (answer or {}).get("people") or []:
        if not isinstance(p, dict):
            continue
        man = not str(p.get("who", "")).lower().startswith(("wom", "fem", "girl", "lad"))
        if p.get("shirt") is False:
            out.append("no shirt")
        elif not man:                                          # «chest» of a dressed man is an open collar; only a missing shirt counts for him
            out += [f"bare {x}" for x in (str(v).lower() for v in p.get("bare") or []) if x in REFUSED]
    return list(dict.fromkeys(out))


def ask_vision(image: Path) -> dict | None:
    """از مدلِ بیناییِ نصب‌شده می‌پرسد؛ None اگر نبود یا جواب نداد. / Ask the installed vision model; None when it cannot answer."""
    import requests
    from PIL import Image

    from instai.core import settings_store
    from instai.identity.check import _vision_model

    url = str(settings_store.effective("ollama_url"))
    model = _vision_model(url)
    if not model:
        return None
    with Image.open(image) as im:
        im = im.convert("RGB")
        im.thumbnail((896, 896))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
    body = {"model": model, "stream": False, "format": "json", "options": {"temperature": 0.1},
            "messages": [{"role": "user", "content": PROMPT, "images": [base64.b64encode(buf.getvalue()).decode()]}]}
    r = requests.post(url.rstrip("/") + "/api/chat", json=body, timeout=300)
    r.raise_for_status()
    return json.loads(r.json()["message"]["content"])


def check(image: Path, prompt: str, ask=ask_vision) -> list[str] | None:
    """عکس را وارسی می‌کند: ایرادها، [] = خوب، None = وارسی نشد. / Look at the picture: the problems, [] = fine, None = not checked."""
    if not risky(prompt):
        return []
    try:
        answer = ask(Path(image))
    except Exception as exc:  # noqa: BLE001 - the check must never stop the pictures
        logger.info("modest check skipped: %s", exc)
        return None
    return None if not isinstance(answer, dict) or not isinstance(answer.get("people"), list) else problems(answer)
