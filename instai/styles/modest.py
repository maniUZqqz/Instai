"""پوششِ آدم‌ها در تصویر و ویدیوی ساخته‌شده: خروجی باید بی‌دردسر منتشر شود.

People in generated pictures and clips stay dressed. A page whose pictures show a shirtless athlete is reported or removed, so the rule is applied to
every prompt that goes to an image or video model: bare-body words are taken out, "fully clothed" is added when the prompt shows a person, and the
negative prompt names what must not appear. Same rule as NMarketing's `services/ai/modest.py`; a fix in one belongs in the other. Here no head scarf is
added: a character's look belongs to its identity lock. Off for a page that sells swimwear and the like: environment variable INSTAI_MODEST_PEOPLE=0.

Used by: `instai.production.pipeline` (keyframes, clips), `instai.identity.jobs` (model sheets).
"""
from __future__ import annotations

import os
import re

_PERSON = re.compile(
    r"\b(?:wom[ae]n|m[ae]n|girls?|boys?|person|people|models?|athletes?|bodybuilders?|weightlifters?|lifters?|runners?|swimmers?|dancers?|coach(?:es)?|"
    r"trainers?|customers?|workers?|farmers?|engineers?|warriors?|heroes|hero|heroine|kings?|queens?|princess|lad(?:y|ies)|guys?|couple|male|female|teenagers?)\b", re.IGNORECASE)
_NO_PERSON = re.compile(r"\b(?:no|without|free of)\s+(?:people|person|humans?|characters?|models?|hands?)\b[^.,;]*", re.IGNORECASE)
_BARE = re.compile(r"\b(?:shirtless|bare[- ]?chest(?:ed)?|topless|naked|nude|in (?:his|her) underwear|six[- ]pack abs|bikini|lingerie)\b,?\s*", re.IGNORECASE)
NEGATIVE = "shirtless, bare chest, nudity, revealing clothes"


def enabled() -> bool:
    """آیا قاعدهٔ پوشش روشن است؟ پیش‌فرض: بله. / Is the rule on? Default: yes."""
    return os.getenv("INSTAI_MODEST_PEOPLE", "1") != "0"


def modest_people(prompt: str) -> str:
    """اگر پرامپت آدم دارد «لباسِ کامل» را می‌افزاید و واژه‌های برهنگی را برمی‌دارد؛ بی‌آدم ⇒ بی‌تغییر. / Dress the people of a prompt."""
    text = str(prompt or "")
    if not enabled():
        return text
    text = _BARE.sub("", text)
    if not _PERSON.search(_NO_PERSON.sub(" ", text)) or "fully clothed" in text.lower():
        return text
    return f"{text.rstrip(' .,')}, everyone fully clothed in modest clothing that covers the body"


def modest_negative(negative: str) -> str:
    """واژه‌های برهنگی را یک بار به پرامپتِ منفی می‌افزاید. / Add the bare-body words to a negative prompt, once."""
    text = str(negative or "")
    if not enabled() or "shirtless" in text.lower():
        return text
    return ", ".join(x for x in (text.strip(" ,"), NEGATIVE) if x)
