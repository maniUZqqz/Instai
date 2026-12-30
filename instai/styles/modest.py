"""پوششِ آدم‌ها در تصویر و ویدیوی ساخته‌شده: خروجی باید بی‌دردسر منتشر شود.

People in generated pictures and clips stay dressed. A page whose pictures show a shirtless athlete is reported or removed, so the rule is applied to
every prompt that goes to an image or video model: bare-body words are taken out, "fully clothed" is added when the prompt shows a person, and the
negative prompt names what must not appear. Same rule as NMarketing's `services/ai/modest.py`; a fix in one belongs in the other. Here no head scarf is
added: a character's look belongs to its identity lock. Off for a page that sells swimwear and the like: environment variable INSTAI_MODEST_PEOPLE=0.

Used by: `instai.production.pipeline` (keyframes, clips), `instai.identity.jobs` (model sheets). The finished keyframe is looked at too: `styles.modest_check`.
"""
from __future__ import annotations

import os
import re

_PERSON = re.compile(
    r"\b(?:wom[ae]n|m[ae]n|girls?|boys?|person|people|models?|athletes?|bodybuilders?|weightlifters?|lifters?|runners?|swimmers?|dancers?|coach(?:es)?|"
    r"trainers?|instructors?|customers?|workers?|farmers?|engineers?|warriors?|heroes|hero|heroine|kings?|queens?|princess|lad(?:y|ies)|guys?|couple|male|female|teenagers?)\b", re.IGNORECASE)
#: the same person goes on, with a job adjective between ("male fitness instructor") / ادامهٔ نامِ همان آدم، با یک واژهٔ شغلی در میان
_SAME = re.compile(r"(?:(?:fitness|gym|sports?|personal|young|professional|football|volleyball)\s+){0,2}" + _PERSON.pattern, re.IGNORECASE)
_NO_PERSON = re.compile(r"\b(?:no|without|free of)\s+(?:people|person|humans?|characters?|models?|hands?)\b[^.,;]*", re.IGNORECASE)
#: واژه‌هایی که شکلِ «آدم» را دارند ولی آدم نیستند: «model CUDU23» کدِ کالاست و «male/female thread» سرِ نر و مادهٔ اتصال (عکسِ ۵۵ اباوان: آبپاشی که
#: پرامپتش «wearing a sports t-shirt» گرفت، ۱۴۰۵/۱۰/۰۶)
_THING = re.compile(
    r"\bmodels?\s+(?:no\b\.?|numbers?|names?|codes?|years?|series|[a-z]{0,8}-?\d[\w-]*)|\b(?:3d|scale|product|latest|new|this)[- ]models?\b|"
    r"\b(?:fe)?male(?:[- ](?:and|to|or|/)[- ](?:fe)?male)?[- ](?:pipe[- ])?(?:thread(?:s|ed)?|connect(?:ors?|ions?)|couplings?|adapt[eo]rs?|fittings?|ends?|outlets?|inlets?|elbows?|tees?|sockets?|"
    r"plugs?|unions?|flanges?|hoses?|pipes?|npt|bsp|threading)\b|\bman[- ]?(?:made|hole)s?\b|\b(?:table|carpet|hall)[- ]runners?\b|\ba couple of\b|\bcoach(?:es)?[- ]bus(?:es)?\b", re.IGNORECASE)
#: وصفِ پوست و عضلهٔ برهنه: کنارِ «t-shirt» هم مدل را به بالاتنهٔ لخت می‌برد (پوسترِ ۳۴ چغر: «torso and arms visible … sweat glistening on his skin»)
_SKIN = re.compile(
    r",?\s*\b(?:(?:bare |muscular |toned )?(?:torso|chest|abs|abdomen|midriff|stomach|belly|back|shoulders|upper body|arms|legs)"
    r"(?:(?:,| and|, and) (?:bare )?(?:torso|chest|arms?|legs?|shoulders|back))* (?:clearly |fully )?(?:visible|exposed|on display)|"
    r"(?:highlighting|showing(?: off)?|revealing|emphasi[sz]ing|accentuating|displaying|showcasing) (?:his|her|their|the) (?:\w+ )?(?:physique|muscles|musculature|body|abs|torso)(?: and)?|"
    r"(?:sharp(?:ly)?,? )?(?:well[- ])?(?:defined|chiseled|sculpted|ripped|bulging) (?:muscles|musculature|physique|abs|torso)|"
    r"(?:beads of )?(?:sweat|perspiration) (?:\w+ )?(?:on|over|across|down) (?:his|her|their|the) (?:\w+ )?(?:skin|body|chest|torso|muscles))\b", re.IGNORECASE)
_DRESSED = re.compile(r"\b(?:t-?shirts?|shirts?|hoodies?|jackets?|sweaters?|uniforms?|tracksuits?|sportswear|coats?|suits?|overalls?|jerseys?|chador|manteau)\b", re.IGNORECASE)
_ATHLETE = re.compile(r"\b(?:athletes?|bodybuilders?|weightlifters?|lifters?|runners?|boxers?|wrestlers?|gym|muscular|workout|barbell|dumbbells?|fitness)\b", re.IGNORECASE)
_BARE = re.compile(r"\b(?:shirtless|bare[- ]?chest(?:ed)?|topless|naked|nude|in (?:his|her) underwear|six[- ]pack abs|bikini|lingerie)\b,?\s*", re.IGNORECASE)
NEGATIVE = "shirtless, bare chest, nudity, revealing clothes, bare midriff, crop top"


def enabled() -> bool:
    """آیا قاعدهٔ پوشش روشن است؟ پیش‌فرض: بله. / Is the rule on? Default: yes."""
    return os.getenv("INSTAI_MODEST_PEOPLE", "1") != "0"


def _people_only(text: str) -> str:
    """The same text, same length, with "no people" and look-alike words ("model CUDU23", "male thread") blanked. / همان متن که واژه‌های آدم‌نمایش سفید شده است."""
    def blank(m):
        """As many spaces as the match. / به همان درازا فاصله."""
        return " " * len(m.group(0))

    return _THING.sub(blank, _NO_PERSON.sub(blank, str(text or "")))


#: «لباسِ ورزشی» و «شلوارِ تمرین»: مدلِ عکس و ویدیو با این واژه‌ها نشانِ یک برندِ خارجی روی لباس می‌کشد (کلیپِ خبرِ ورزشی، ۱۴۰۵/۱۰/۰۹). «بی نشان» گفتن هم خودِ
#: نشان را می‌آورد؛ پس فقط «ساده» گفته می‌شود
_SPORTY = re.compile(
    r"\b(?:plain )?((?:(?:light|dark|pale|bright|navy)[- ])?(?:black|white|gr[ae]y|navy|blue|green|beige|brown|red|pink|purple|teal|olive|cream|yellow|orange) )?"
    r"(?:training|sports?|athletic|track|jogging|gym|workout|running)[- ](t-?shirts?|shirts?|tops?|trousers|pants|shorts|shoes|trainers|sneakers|hoodies?|jackets?)\b", re.IGNORECASE)


def unbranded(text: str) -> str:
    """«a navy sports t-shirt» ⇐ «a plain navy t-shirt»: لباسِ ورزشی با نامِ ساده گفته می‌شود تا نشانِ برند کشیده نشود. ورودی/خروجی: متن. / Sportswear is named plainly, so no brand mark is drawn on it."""
    return _SPORTY.sub(lambda m: f"plain {m.group(1) or ''}{m.group(2)}", str(text or ""))


def worded(text: str) -> str:
    """همان متن با واژه‌هایی که ``modest_people`` هم عوض می‌کند (برهنگی، پوست، لباسِ ورزشیِ نشان‌دار)، بی جملهٔ «لباسِ کامل». / The word changes of `modest_people` alone.

    چرا (۱۴۰۵/۱۰/۱۰): ``same_person`` جملهٔ ظاهرِ شخصیت را از دستور برمی‌دارد، چون عکسش هست. دستور «plain black trousers» شده بود و جملهٔ ظاهر هنوز «black training trousers» بود؛
    پیدا نمی‌شد، شلوار و کفش در دستور می‌ماند و نمای «کمر به بالا» تمام‌قد کشیده می‌شد. پس هر دو از همین یک راه می‌گذرند."""
    if not enabled():
        return str(text or "")
    text = _BARE.sub("", str(text or ""))
    return unbranded(re.sub(r"\s+([,.;])", r"\1", re.sub(r"(?:,\s*){2,}", ", ", _SKIN.sub("", text))).strip())


def modest_people(prompt: str) -> str:
    """اگر پرامپت آدم دارد «لباسِ کامل» را می‌افزاید و واژه‌های برهنگی را برمی‌دارد؛ بی‌آدم ⇒ بی‌تغییر. / Dress the people of a prompt."""
    text = str(prompt or "")
    if not enabled():
        return text
    text = _BARE.sub("", text)
    if not _PERSON.search(_people_only(text)):
        return text
    text = worded(text)
    if "fully clothed" in text.lower():
        return text
    if not _DRESSED.search(text) and _ATHLETE.search(text):    # an athlete with no clothes named is drawn bare-chested, so the clothes are said right after the person
        text = _dress(text, "wearing a plain t-shirt and plain long trousers")
    return f"{text.rstrip(' .,')}, everyone fully clothed in modest clothing that covers the body"


def _dress(text: str, clothes: str) -> str:
    """Say the clothes right after the first person of the prompt. جملهٔ لباس را درست پس از اولین آدمِ متن می‌گذارد («a male athlete wearing …»). ورودی: پرامپت، لباس؛ خروجی: پرامپت."""
    people = _people_only(text)
    who = _PERSON.search(people)
    if who is None:
        return text
    end = who.end()
    while (more := _SAME.match(people, end + 1)) is not None:      # «male athlete» و «male fitness instructor» یک نفرند
        end = more.end()
    return f"{text[:end]} {clothes}{text[end:]}"


def modest_negative(negative: str) -> str:
    """واژه‌های برهنگی را یک بار به پرامپتِ منفی می‌افزاید. / Add the bare-body words to a negative prompt, once."""
    text = str(negative or "")
    if not enabled() or "shirtless" in text.lower():
        return text
    return ", ".join(x for x in (text.strip(" ,"), NEGATIVE) if x)
