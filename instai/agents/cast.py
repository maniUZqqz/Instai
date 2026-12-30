"""ظاهرِ ثابتِ شخصیت‌ها در یک داستان: استوری‌بورد که نوشته شد، یک پرسشِ کوچک از مدلِ متن می‌پرسد «چه کسی در بیش از یک نما هست و دقیقاً چه شکلی است» و همان یک جمله را سرِ پرامپتِ همهٔ
نماهای آن شخصیت می‌گذارد.

چرا: استوری‌بوردنویس ظاهرِ شخصیت را فقط در نمای اول می‌گفت و بعد فقط نامش را («Agha Mortaza points to …»). مدلِ عکس از روی نام یک آدمِ دیگر می‌کشید: در فیلمِ «آبیاریِ درست»
آقا مرتضی یک بار سبیل و پیش‌بند داشت، یک بار عمامه، یک بار چفیه و یک بار اصلاً آدمِ دیگری بود. نامِ فارسی خودش مدل را به لباسِ عربی می‌کشاند، پس نام از پرامپت بیرون می‌رود.
چطور: جملهٔ ظاهر با «Main character:» شروع می‌شود؛ `production/same_person.py` از همین نشانه می‌فهمد کدام نماها یک شخصیت دارند و عکسِ آمادهٔ او را به مدل نشان می‌دهد.
کجا می‌ماند: شخصیتِ تازه در «شخصیت‌ها»ی صفحه ساخته می‌شود و جمله در هویتِ پیش‌نویسش (`CharacterLock.anchor`)، پس قسمتِ بعد هم همان آدم است؛ صاحبِ صفحه می‌تواند عوضش کند.
که صدا می‌زند: کارِ `story.storyboard`. نشد (مدلِ ضعیف، پاسخِ خراب) ⇐ استوری‌بورد دست‌نخورده می‌ماند.

One look for every recurring character: a small second question after the storyboard, then the same English sentence in every prompt that shows the character."""
from __future__ import annotations

import logging
import re

from instai.production import framing

from . import schemas
from .runner import AgentError, call_json

log = logging.getLogger("instai.cast")

#: شروعِ جملهٔ ظاهر در پرامپت، به ترتیب؛ بیش از سه شخصیت در یک قاب را مدلِ عکس هم درست نمی‌کشد
MARKS = ("Main character: ", "Second character: ", "Third character: ")
MARK = re.compile(r"^(?:Main|Second|Third) character: (.+)$", re.S)
_PERSIAN = re.compile("[\u0600-\u06ff]")

SYSTEM = (
    "You keep the cast of an animated or filmed story looking the same in every picture. You get the numbered picture descriptions of one episode and the names of its speakers.\n"
    "List every individual person, animal or creature that is visible in TWO or more of the pictures. For each one give:\n"
    "- name: the name the story uses for them, spelled as in the speaker list when it is there;\n"
    "- called: every exact wording the descriptions use for this individual when they use a NAME, copied letter by letter (for example \"Agha Mortaza\", \"agha mortaza\"); [] when no name is used;\n"
    "- short: a short noun phrase without a name, for example \"the man\", \"the old woman\", \"the cat\";\n"
    "- look: ONE English phrase that starts with \"a\" or \"an\" and fixes this individual for the whole film: what it is (a man, a woman, a boy, a girl or the kind of animal, never just \"person\"; say \"cartoon man\" when the pictures are drawn), age, face, hair colour and "
    "length, beard or moustache or clean-shaven, what is on the head (write \"bare head\" when it is a man and nothing is said), then EVERY piece of clothing with its colour, down to the trousers and the "
    "shoes. Keep everything the descriptions already say about them and decide the rest yourself: always a concrete age (\"about 35 years old\", never \"indeterminate\") and a concrete hair style and colour; bald only when a description says so. No name, no action, no place, no feelings in it;\n"
    "- shots: the numbers of ALL pictures in which they are visible, also when a description only shows them in the background.\n"
    "People are Iranians of today in ordinary modern clothes unless the story says otherwise: never a turban, a keffiyeh or a long robe that the story does not ask for; an Iranian woman wears a neat "
    "headscarf and modest clothes. Do not list crowds, single hands, products, plants, places or anybody who is seen only once. When nobody recurs the list is empty.")


def _prompts(storyboard: dict) -> list[dict]:
    """همهٔ نماهای استوری‌بورد به ترتیب (همان دیکشنری‌ها، نه رونوشت)."""
    return [sh for sc in storyboard.get("scenes", []) for sh in sc.get("shots", [])]


def _own_way(shot: dict) -> bool:
    """نمایی که ظاهرِ آدمش را جای دیگری می‌گیرد: حرکتِ ورزشیِ فهرست (راهنمای تن) و موشن‌گرافیک (آدم ندارد)."""
    from . import moves

    return shot.get("technique") == "motion_graphics" or moves.guide_for(shot.get("image_prompt") or "") is not None


_VAGUE = re.compile(r",?\s*\b(?:(?:of\s+)?(?:an?\s+)?(?:indeterminate|unspecified|unknown|undefined|ambiguous|unclear)\s+(?:age|gender|hair(?: colou?r)?|ethnicity)|(?:age|gender)\s+(?:is\s+)?(?:indeterminate|unspecified|unknown|unclear))\b", re.I)


def clean_look(look: str) -> str:
    """جملهٔ ظاهر، یک‌دست: بی نقطهٔ پایان و بی نقطهٔ میانی (نقطه مرزِ جملهٔ بعدیِ پرامپت است)، حداکثر ۶۰ واژه؛ ناقابل ⇐ خالی."""
    text = re.sub(r"\s+", " ", (look or "").replace(".", ",")).strip(" ,;:")
    text = _VAGUE.sub("", text).strip(" ,;:")                                 # «indeterminate age» چیزی را ثابت نمی‌کند
    words = text.split()
    if len(words) < 6 or _PERSIAN.search(text) or not re.match(r"(?:an?|two|three) ", text, re.I):
        return ""
    return " ".join(words[:60]).strip(" ,;:")


#: ظاهری که خودِ وصف برای آدم نوشته («with bright pink hair and mint green eyes»، «wearing a red coat»)
_DOES = r"(?:is|are|sits?|stands?|walks?|holds?|looks?|points?|smiles?|sitting|standing|walking|holding|looking|pointing|smiling|while|as)\b"
_HAIR = r"(?:hair|beard|moustache|mustache|eyes)\b"
_OWN_LOOK = re.compile(rf",?\s*\b(?:with|has|having)\s+(?:an?\s+)?(?:[a-z-]+,?\s+){{0,4}}{_HAIR}(?:,?\s*(?:and\s+)?(?:an?\s+)?(?:[a-z-]+\s+){{0,4}}(?:{_HAIR}|(?:skin|face)\b))*,?"
                       rf"|,?\s*\b(?:wearing|dressed in)\s+(?:(?!{_DOES})[a-z-]+[\s,]+)*(?!{_DOES})[a-z-]+(?:,(?=\s+{_DOES})|(?=\s+{_DOES}|\s*[.;]|$))", re.I)


def without_own_look(prompt: str) -> str:
    """مو، چشم و لباسی که وصفِ این نما خودش گفته برمی‌دارد: ظاهرِ ثبت‌شدهٔ شخصیت پیشِ آن نوشته می‌شود و دو حرفِ ناهمخوان («no hair» و «pink hair») چهره را در هر نما عوض می‌کند."""
    def out(m: re.Match) -> str:
        """جای خالیِ تکهٔ برداشته؛ «with white hair and green glasses» ⇐ «with green glasses»."""
        return " with " if re.match(r"\s*and\s+(?:an?\s+)?[a-z-]+", m.string[m.end():], re.I) and re.match(r",?\s*(?:with|has|having)\b", m[0], re.I) and not re.match(rf"\s*and\s+(?:(?:is|she|he|the|they)\b|{_DOES})", m.string[m.end():], re.I) else " "

    text = re.sub(r"\bwith\s+and\s+", "with ", re.sub(r"\s+", " ", _OWN_LOOK.sub(out, prompt or ""))).strip()
    text = re.sub(r"\s+([,.])", r"\1", text)
    return text if len(text.split()) >= 5 else (prompt or "")


_PERSONLIKE = re.compile(r"^(an?\s+(?:[a-z-]+,?\s+){0,2}?)(?:person|character|figure|human|individual|adult)\b", re.I)
_MALE, _FEMALE = re.compile(r"\b(?:m[ae]n|boys?|male|gentleman|father|grandfather)\b", re.I), re.compile(r"\b(?:wom[ae]n|girls?|female|lady|mother|grandmother)\b", re.I)


def settle(look: str, texts: list[str]) -> str:
    """«a cartoon person» ⇐ «a cartoon man» یا «a cartoon woman»: از ریش و «clean-shaven» ِ خودِ ظاهر، وگرنه از ضمیرهای وصفِ نماها؛ نشانه‌ای نبود ⇐ همان. «person» را مدلِ عکس در هر نما جورِ دیگری می‌کشید."""
    if not _PERSONLIKE.match(look) or _MALE.search(look) or _FEMALE.search(look):
        return look
    said = " ".join(texts)
    she, he = (len(re.findall(rf"\b(?:{w})\b", said, re.I)) for w in ("she|her|hers|herself|woman|lady", "he|him|his|himself|man"))
    noun = "man" if _BEARD.search(look) else "woman" if she > he else "man" if he > she else ""
    return _PERSONLIKE.sub(lambda m: m[1] + noun, look, count=1) if noun else look


_BEARD = re.compile(r"\b(?:clean-shaven|beard\w*|moustache|mustache)\b", re.I)


def same_kind(look: str, text: str) -> bool:
    """آیا این ظاهر می‌تواند آدمِ همین وصف باشد؟ وصفی که فقط از زن می‌گوید ظاهرِ مرد نمی‌گیرد و برعکس (نشانه‌ای نبود ⇐ بله)."""
    male, female = bool(_MALE.search(look) or _BEARD.search(look)), bool(_FEMALE.search(look))
    if male == female:
        return True
    man, woman = bool(_MALE.search(text)), bool(_FEMALE.search(text))
    return man == woman or man == male


def one_gender(text: str, look: str) -> str:
    """ضمیرهای وصفِ یک نمای یک‌نفره با ظاهرِ همان آدم یکی می‌شود («her mouth» برای مرد ⇐ «his mouth»)."""
    male, female = bool(_MALE.search(look)), bool(_FEMALE.search(look))
    if male == female:
        return text
    if male:
        swap = [(r"she", "he"), (r"herself", "himself"), (r"hers", "his"), (r"her(?=\s+[a-z])(?!\s+(?:and|to|in|on|at|with|as|while|from|by)\b)", "his"), (r"her", "him")]
    else:
        swap = [(r"he", "she"), (r"himself", "herself"), (r"his", "her"), (r"him", "her")]
    for a, b in swap:
        text = re.sub(rf"\b{a}\b" if not a.endswith(")") else rf"\b{a}", lambda m, w=b: w.capitalize() if m[0][0].isupper() else w, text, flags=re.I)
    return text


def write_in(prompt: str, looks: list[tuple[str, list[str], str]]) -> str:
    """یک پرامپت با جمله‌های ظاهر سرِ آن و بی نامِ شخصیت‌ها. looks: ‏(ظاهر، نام‌ها، عبارتِ کوتاه) برای هر شخصیتِ همین نما."""
    text = (prompt or "").strip()
    for _look, called, short in looks:
        for name in sorted({c.strip(" '\"") for c in called if len(c.strip(" '\"")) > 1}, key=len, reverse=True):
            quoted = rf"['\"‘’“”]?(?<!\w){re.escape(name)}(?!\w)(?:['\"’”](?!s\b))?"                          # «Mortaza's hand» مالکیت است، نه پایانِ نقلِ قول
            text = re.sub(rf",\s*(?:named |called )?{quoted}\s*,", ",", text, flags=re.I)                   # «A cartoon man, 'agha mortaza', with …» ⇐ خودِ مرد گفته شده
            text = re.sub(rf"\b(an?|the)((?: (?!and\b|with\b|of\b|in\b)[a-z-]+){{1,3}}) {quoted}", lambda m, noun=short.removeprefix("the "): f"{m[1]}{m[2]} {noun}", text, flags=re.I)      # «A cheerful Agha Mortaza» ⇐ «A cheerful man»
            text = re.sub(quoted, short, text, flags=re.I)
            text = re.sub(r"\b(?:an?|the) (the)\b", r"\1", text, flags=re.I)                              # «The character» که نامِ شخصیت هم «character» بود ⇐ «the the character»
    text = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), re.sub(r"\s+", " ", text)).strip()
    return " ".join(f"{MARKS[i]}{look}." for i, (look, _c, _s) in enumerate(looks)) + " " + text


#: وصفی که خودش بیش از یک نفر را نشان می‌دهد
_SEVERAL = re.compile(r"\b(?:two|three|both|several|together|each other|another|second|couple|pair|family|people|men|women|children|friends|customers|others)\b"
                      r"|\b(?:man|woman|boy|girl|person|character|doctor|nurse|teacher|farmer|seller|mother|father|cat|dog|he|she|him|her)\b[^.]*\b(?:and|with|to|at|behind|beside|next to|facing|toward|towards|hands?|gives?|greets?|helps?|shows?|examin\w*|treat\w*|feed\w*|hug\w*|holds?|holding|teach\w*)\s+(?:an?|the|his|her)\s+(?:[a-z-]+\s+){0,3}"
                      r"(?:man|woman|boy|girl|person|character|customer|doctor|patient|baby|pharmacist|mother|father|son|daughter|friend|neighbou?r|wife|husband|cat|dog)\b", re.I)


def in_picture(text: str, here: list[dict]) -> list[dict]:
    """از شخصیت‌هایی که مدل برای این نما گفته فقط آن‌ها که در وصفِ خودِ نما جا دارند: وصفِ یک‌نفره یک نفر می‌گیرد.

    چرا: شخصیتِ پیش‌نویسِ قبلیِ همان قسمت («pharmacist») در هر نما کنارِ شخصیتِ اصلی نوشته می‌شد و مدلِ عکس دو نفر می‌کشید (۱۴۰۵/۱۰/۰۸). ترتیبِ انتخاب: نامش آمده، بعد واژهٔ کوتاهش («the man»)، بعد کسی که در نماهای بیشتری است."""
    if len(here) < 2:
        return here
    def said(words: str) -> bool:
        """این نام یا واژه در وصف آمده؟"""
        return len(words) > 1 and re.search(rf"(?<!\w){re.escape(words)}(?!\w)", text, re.I) is not None

    def word(c: dict) -> str:
        """واژه‌ای که وصف با آن از او حرف می‌زند: نامش، وگرنه واژهٔ کوتاهش («man»)؛ هیچ‌کدام ⇐ خالی."""
        return next((n.lower() for n in [*c["called"], c["short"].removeprefix("the ")] if said(n)), "")

    there = [c for c in here if word(c)]
    if _SEVERAL.search(text):
        return there or here
    apart = []                                                                # «the man» و «the cat» هر دو در یک وصف: واقعاً دو نفرند؛ «character» داخلِ «cartoon character» نه
    for c in sorted(there, key=lambda c: -len(word(c))):
        if not any(re.search(rf"(?<!\w){re.escape(word(c))}(?!\w)", word(k)) for k in apart):      # واژهٔ کامل: «man» داخلِ «woman» نیست و مردِ گفت‌وگو چهره‌اش را گم نمی‌کند
            apart.append(c)
    if len(apart) > 1:
        return [c for c in here if c in apart]
    return apart or [max(here, key=lambda c: len(c["shots"]))]


def apply(storyboard: dict, people: list[dict], known: dict[str, str] | None = None, least: int = 2) -> list[dict]:
    """جملهٔ ظاهر را در نماهای هر شخصیت می‌نویسد (درجا). known: نام ⇐ ظاهرِ ثبت‌شدهٔ قسمت‌های قبل، که بر حرفِ تازهٔ مدل مقدم است. least: کمترین شمارِ نما برای شخصیتِ تازه (کارگردانِ هنری ۱ می‌دهد، چون ظاهرِ همه را خودش گفته). خروجی: شخصیت‌هایی که نشستند، [{name, look, shots}]."""
    shots, known = _prompts(storyboard), known or {}
    cast = []
    for p in people:
        name, short = str(p.get("name") or "").strip()[:120], re.sub(r"[^a-z ]", "", str(p.get("short") or "").lower()).strip() or "the character"
        look = known.get(name) or clean_look(str(p.get("look") or ""))
        seen = sorted({int(n) for n in p.get("shots") or [] if isinstance(n, (int, float)) and 1 <= int(n) <= len(shots) and not _own_way(shots[int(n) - 1])})
        if look and name not in known:
            look = settle(look, [shots[n - 1].get("image_prompt") or "" for n in seen])
        if not name or not look or (len(seen) < least and not (seen and name in known)) or any(c["name"] == name or c["look"] == look for c in cast):
            continue
        cast.append({"fixed": name in known, "name": name, "look": look, "called": [name, *[str(c) for c in p.get("called") or []]], "short": short if short.startswith("the ") else f"the {short}", "shots": seen})
    for n, shot in enumerate(shots, 1):
        there = [c for c in cast if n in c["shots"]]
        for c in [c for c in there if not same_kind(c["look"], shot.get("image_prompt") or "")]:        # «a young woman» ظاهرِ مردِ ثبت‌شده را نمی‌گیرد
            c["shots"].remove(n)
            there.remove(c)
        here = in_picture(shot.get("image_prompt") or "", there)[:len(MARKS)]
        for c in there:
            if c not in here:
                c["shots"].remove(n)
        if here:
            if len(here) == 1 and here[0]["fixed"]:                         # ظاهرش از پیش معلوم است: حرفِ تازهٔ این نما دربارهٔ مو و لباس می‌رود
                shot["image_prompt"] = without_own_look(shot.get("image_prompt") or "")
            if len(here) == 1 and not _SEVERAL.search(shot.get("image_prompt") or ""):
                shot["image_prompt"] = one_gender(shot.get("image_prompt") or "", here[0]["look"])
            shot["image_prompt"] = write_in(shot.get("image_prompt") or "", [(c["look"], c["called"], c["short"]) for c in here])
    cast = [c for c in cast if c["shots"]]
    for scene in storyboard.get("scenes", []):                       # صفحهٔ استوری‌بورد شخصیت‌های هر صحنه را نشان می‌دهد
        ids = {id(sh) for sh in scene.get("shots", [])}
        names = [c["name"] for c in cast if any(id(shots[n - 1]) in ids for n in c["shots"])]
        scene["characters"] = list(dict.fromkeys([*(scene.get("characters") or []), *names]))
    return [{k: c[k] for k in ("name", "look", "shots")} for c in cast]


#: آدمِ فرعی که وصف نمی‌گوید زن است یا مرد («a doctor examines him»)
_EXTRA = re.compile(r"\b(an?|another)\s+((?:(?!of\b|and\b|or\b|in\b|on\b)[a-z-]+\s+){0,2}?)(doctor|physician|nurse|dentist|pharmacist|therapist|specialist|expert|scientist|researcher|teacher|coach|trainer|instructor|seller|"
                    r"salesperson|shopkeeper|cashier|customer|patient|student|colleague|friend|neighbou?r|waiter|driver|engineer|technician|worker|farmer|gardener|chef|cook|barista|presenter|host|guest|person|stranger|passer-by)\b"
                    r"(?!['’]|[- ](?:desk|office|table|room|chair|coat|uniform|seat|bag|visit|appointment)\b)", re.I)
_GENDER = re.compile(r"\b(?:(?:fe)?male|m[ae]n|wom[ae]n|boys?|girls?|lad(?:y|ies)|gentlem[ae]n|mother|father|grandmother|grandfather|wife|husband|daughter|son|sister|brother)\b", re.I)
_HER = re.compile(r"\b(an?|another|the|his)\s+((?:[a-z-]+\s+){0,3}?)(woman|lady|mother|grandmother|wife|female [a-z]+)\b(?!['’])", re.I)
_SCARFED = re.compile(r"\b(?:head ?scar(?:f|ves)|hijab|veil|chador|maghnaeh)\b", re.I)
_FOR_WOMEN = re.compile(r"\b(?:pregnan\w*|breast\w*|menopaus\w*|menstru\w*|period pain|midwi\w*|gyn\w*)\b", re.I)


def extras(prompt: str) -> str:
    """آدم‌های فرعیِ یک وصف، روشن: «a doctor» ⇐ «a male doctor» و زنِ فرعی با روسری. شخصیتِ فیلم که جملهٔ ظاهرِ خودش را دارد دست نمی‌خورد.

    چرا (۱۴۰۵/۱۰/۰۹): در فیلمِ فارسیِ «خوابیدن با دهان باز» مدلِ عکس «a doctor» را زنِ بی‌روسری کشید؛ چنین عکسی در صفحهٔ یک کسب‌وکارِ ایرانی منتشر نمی‌شود.
    ورودی: پرامپتِ انگلیسیِ یک نما (فقط فیلمِ فارسی‌زبان)؛ خروجی: همان، با جنسیت و پوششِ گفته‌شده."""
    looks = re.match(r"(?:(?:Main|Second|Third) character: [^.]*\.\s*)*", prompt or "")[0]
    text = (prompt or "")[len(looks):]
    she = bool(re.search(r"\b(?:she|her|hers|herself)\b", text, re.I)) and not _FEMALE.search(looks) and not _FEMALE.search(text)
    kind = "female" if she or _FOR_WOMEN.search(text) else "male"

    def named(m: re.Match) -> str:
        """یک آدمِ بی‌جنسیت با جنسیت؛ «a doctor, a woman in …» و «a young male doctor» همان می‌ماند."""
        if _GENDER.search(m[2]) or re.match(r"\s*,\s*an?\s+(?:[a-z-]+\s+){0,4}(?:wom[ae]n|m[ae]n)\b", m.string[m.end():], re.I):
            return m[0]
        who = {"male": "man", "female": "woman"}[kind] if m[3].lower() == "person" else f"{kind} {m[3]}"
        article = m[1] if m[1].lower() == "another" else "A" if m[1][0].isupper() else "a"
        return f"{article} {who if not m[2] else m[2] + who}" if not re.match(r"[aeiou]", m[2] or "", re.I) or article.lower() == "another" else f"{article}n {m[2]}{who}"

    text = _EXTRA.sub(named, text)
    if not _SCARFED.search(text) and not _FEMALE.search(looks):
        text = _HER.sub(lambda m: f"{m[0]} in a neat headscarf {framing.COVERED}", text, count=1)
    return looks + text


_NOUN = r"(woman|man|girl|boy|doctor|farmer|gardener|teacher|presenter|host|chef|nurse|mother|father|grandmother|grandfather|character|cat|dog)"
#: «the same woman»، «the woman from the beginning»، «the woman reappears»: وصف خودش می‌گوید آدمِ یک نمای پیش است
_AGAIN = re.compile(rf"\bthe same (?:[a-z-]+,?\s+){{0,3}}{_NOUN}\b|\bthe (?:[a-z-]+,?\s+){{0,3}}{_NOUN} (?:from (?:the )?(?:beginning|introduction|intro|start|opening|first|earlier|before|previous)|(?:re-?appears|returns|is back|again)\b|(?:is )?now\b)", re.I)


def linked(storyboard: dict) -> list[dict]:
    """آدم‌هایی که خودِ وصف‌ها می‌گویند در چند نما یکی‌اند: [{noun, shots}]. نمای اول آن است که همین واژه را با «a» آورده."""
    shots, out = _prompts(storyboard), {}
    for n, s in enumerate(shots, 1):
        m = None if _own_way(s) else _AGAIN.search(s.get("image_prompt") or "")
        if not m:
            continue
        noun = next(g for g in m.groups() if g).lower()
        first = next((k for k, e in enumerate(shots[:n - 1], 1) if not _own_way(e) and re.search(rf"\ban? (?:[a-z-]+,?\s+){{0,4}}{noun}\b", e.get("image_prompt") or "", re.I)), None)
        if first:
            out.setdefault((noun, first), {first}).add(n)
    return [{"noun": noun, "shots": sorted(ns)} for (noun, _first), ns in out.items()]


def _look_from(text: str, noun: str, drawn: bool) -> str:
    """ظاهرِ یدکی از خودِ وصفِ نمای اول («A friendly, young woman with short, wavy brown hair sits …»)؛ لباسِ ساده را برنامه می‌گذارد تا در همهٔ نماها یکی باشد."""
    m = re.search(rf"\ban? ((?:[a-z-]+,?\s+){{0,4}}){noun}\b(\s+(?:with|in|wearing)\s+[^.]*?)?(?=\s+{_DOES}|\s*[.;]|$)", text, re.I)
    said = (m[2] or "").strip(" ,") if m else ""
    age = next((a for w, a in (("young", "about 28 years old"), ("old", "about 65 years old"), ("elderly", "about 70 years old"), ("middle-aged", "about 48 years old")) if m and w in m[1].lower()), "about 35 years old")
    clothes = "" if re.search(r"\b(?:wearing|dressed|shirt|coat|dress|sweater|jacket|apron)\b", said, re.I) else ", wearing a plain cream sweater, dark blue trousers and white shoes"
    hair = "" if re.search(r"\bhair|bald|headscarf|scarf\b", said, re.I) else ", with neat dark brown hair"
    return clean_look(f"a {'cartoon ' if drawn else ''}{noun}, {age}{', ' + said if said else ''}{hair}{clothes}")


def add_linked(storyboard: dict, people: list[dict], groups: list[dict], drawn: bool) -> list[dict]:
    """آدمِ «همان زن» که مدل در فهرستش نیاورده به فهرست می‌آید؛ آن که آورده، نماهایش کامل می‌شود (درجا در people)."""
    shots = _prompts(storyboard)
    for g in groups:
        mine = [p for p in people if len(set(g["shots"]) & {int(n) for n in p.get("shots") or [] if isinstance(n, (int, float))}) >= 1
                and same_kind(str(p.get("look") or ""), f"a {g['noun']}") and re.search(rf"\b{g['noun']}\b", f"{p.get('look')} {p.get('short')} {p.get('name')}", re.I)]
        if mine:
            mine[0]["shots"] = sorted({int(n) for n in mine[0].get("shots") or [] if isinstance(n, (int, float))} | set(g["shots"]))
            continue
        look = _look_from(shots[g["shots"][0] - 1].get("image_prompt") or "", g["noun"], drawn)
        if look and g["noun"] != "character":
            for p in people:                                                  # کسی که اشتباهی در نماهای او نوشته شده کنار می‌رود
                p["shots"] = [n for n in p.get("shots") or [] if n not in g["shots"]]
            people.append({"name": g["noun"], "called": [], "short": f"the {g['noun']}", "look": look, "shots": list(g["shots"])})
    return people


def fix(storyboard: dict, meta: dict, provider=None) -> list[dict]:
    """شخصیت‌های تکراریِ استوری‌بورد را پیدا و ظاهرشان را یکی می‌کند. meta['known_looks']: نام ⇐ ظاهرِ قبلی. هرگز کارِ استوری‌بورد را خراب نمی‌کند."""
    shots = _prompts(storyboard)
    if sum(1 for s in shots if not _own_way(s)) < 2:
        return []
    from .storyboard_builder import no_puppets

    known = {k: settle(no_puppets(v, meta.get("script")), []) for k, v in (meta.get("known_looks") or {}).items()}
    speakers = list(dict.fromkeys(str(s.get("speaker") or "").strip() for s in shots if s.get("speaker")))
    lines = [f"{n}. {s.get('image_prompt') or ''}" + (f" (speaker: {s['speaker']})" if s.get("speaker") else "") for n, s in enumerate(shots, 1)]
    user = "Speakers: " + (", ".join(speakers) or "none") + ("\nCharacters whose look is already fixed (list them with these names when they are visible): " + "; ".join(f"{k} = {v}" for k, v in known.items())
                                                             if known else "") + "\nPictures:\n" + "\n".join(lines)
    groups = linked(storyboard)
    if groups:
        user += "\nThe descriptions themselves say that these pictures show one and the same person, so list that person: " + "; ".join(f"the {g['noun']} in pictures {', '.join(map(str, g['shots']))}" for g in groups)
    drawn = bool(re.search(r"cartoon|anime|illustrat|drawn|drawing|comic|2d|3d|puppet|pixar|vector|paint", f"{meta.get('visual_style') or ''} " + " ".join(s.get("image_prompt") or "" for s in shots), re.I))
    try:
        res = call_json("cast", schemas.CAST, system=SYSTEM, user=user, meta={k: v for k, v in meta.items() if k != "identity_brief"}, provider=provider, max_tokens=1800, max_attempts=2, temperature=0.2)
        return apply(storyboard, add_linked(storyboard, list(res.data.get("people") or []), groups, drawn), known)
    except AgentError as e:
        if groups:
            return apply(storyboard, add_linked(storyboard, [], groups, drawn), known)
        log.warning("the looks of the characters could not be fixed: %s", e)
        return []


# ------------------------------------------------------------------ ماندن برای قسمت‌های بعد

def known(page) -> dict[str, str]:
    """ظاهرِ ثبت‌شدهٔ شخصیت‌های صفحه: {نام: جملهٔ انگلیسی}؛ لنگرِ فارسی یا خیلی کوتاه به کارِ مدلِ عکس نمی‌آید و نمی‌آید."""
    from instai.identity.models import CharacterLock

    rows = CharacterLock.objects.filter(character__page=page).exclude(anchor="").exclude(source="stick").select_related("character")
    return {r.character.name: look for r in rows for look in [clean_look(r.anchor)] if look}


#: یادداشتِ هویتی که خودِ استوری‌بورد ساخته؛ فقط همین‌ها بعداً خودکار برداشته می‌شوند
AUTO_NOTE = "ساختهٔ استوری‌بورد"


def drafts_of(ep) -> set[int]:
    """شناسهٔ شخصیت‌هایی که استوری‌بوردِ فعلیِ این قسمت دارد (پیش از نوشتنِ استوری‌بوردِ تازه گرفته می‌شود)."""
    from instai.pages.models import Character

    return set(Character.objects.filter(scenes__episode=ep).values_list("pk", flat=True))


def forget(ids: set[int]) -> int:
    """شخصیت‌های پیش‌نویسِ قبلی که در هیچ صحنه‌ای نمانده‌اند برداشته می‌شوند؛ هر استوری‌بوردِ تازه دو سه نامِ دیگر به فهرستِ «شخصیت‌ها» اضافه می‌کرد.

    فقط آنچه خودِ برنامه ساخته (AUTO_NOTE) و هیچ دستی به آن نخورده: قفل، تأیید، متن، صدا، عکس، برگه یا LoRA ندارد. خروجی: چند شخصیت رفت."""
    from instai.pages.models import Character

    gone = 0
    for c in Character.objects.filter(pk__in=ids, scenes__isnull=True, approved=False, lock__status="draft", lock__source="manual", lock__notes=AUTO_NOTE).select_related("lock"):
        chosen = {k: v for k, v in (c.voice or {}).items() if k != "auto"}               # صدایی که خودِ برنامه گذاشته (voices.suit) دست‌خوردگی نیست
        touched = c.appearance.strip() != c.lock.anchor.strip() or any((c.role, c.profile, c.personality, c.abilities, c.motivations, chosen)) or c.lock.refs or c.lock.stick
        if not touched and not any(getattr(c, rel).exists() for rel in ("references", "rigs", "voice_refs", "voice_casts", "loras", "design_sheets", "consistency_checks")):
            c.delete()
            gone += 1
    return gone


def remember(page, cast: list[dict]) -> None:
    """شخصیت‌های تازه را در صفحه می‌سازد و جملهٔ ظاهر را در هویتِ پیش‌نویسشان می‌گذارد؛ شخصیتِ آماده و هویتِ قفل‌شده دست نمی‌خورد."""
    from instai.identity.service import ensure_lock
    from instai.pages.models import Character
    from instai.production import voices

    for c in cast:
        row = Character.objects.filter(page=page, name=c["name"]).first()
        new = row is None
        row = row or Character.objects.create(page=page, name=c["name"], appearance=c["look"], is_original=True)
        lock = ensure_lock(row)
        if new and not lock.notes:
            lock.notes = AUTO_NOTE
            lock.save(update_fields=["notes", "updated_at"])
        if lock.status != "locked" and lock.source != "stick" and not clean_look(lock.anchor):
            lock.anchor = c["look"]
            lock.save(update_fields=["anchor", "updated_at"])
        if not c["name"].startswith(("مجری", "نقشِ فیلم")):                     # این دو با صدای راوی حرف می‌زنند یا اصلاً حرف نمی‌زنند
            voices.suit(row, c["look"], page)
