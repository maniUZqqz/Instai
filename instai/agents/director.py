"""کارگردانِ هنری: بعد از استوری‌بورد، یک پرسشِ جدا از مدلِ متن می‌پرسد «آدم‌های این فیلم چه کسانی‌اند، خودِ موضوع در یک عکس چه شکلی است، و برای هر جمله دوربین چه می‌بیند؟».

چرا: استوری‌بوردِ بلند هم‌زمان جمله، فن، دوربین، مدت و وصفِ عکس می‌خواهد و مدلِ محلیِ ۱۲ میلیاردی در وصفِ عکس کم می‌آورد؛ هر بار یک خرابیِ تازه: «همان زن» که هرگز نشان داده نشده بود، تابلو، کتابِ
نوشته‌دار، دو نفر در نمای یک‌نفره، منظرهٔ بی‌ربط (۱۴۰۵/۱۰/۰۸، قسمتِ «خوابیدن با دهان باز»، شش بار). همان مدل وقتی فقط همین را بپرسیم، درست جواب می‌دهد: سنجیده روی هفت فیلم‌نامه از هفت موضوع، ۱۵ تا
۴۰ ثانیه برای هر فیلم، آدم‌ها در همهٔ نماها یکی.
چطور: اول یک تا سه آدم با یک ظاهر و یک جای ثابت (P1 تا P3)، بعد «لحظه» (خودِ موضوع در حالِ رخ دادن)، بعد برای هر جمله یک عکسِ ساده. ``defects`` جواب را می‌سنجد و ایرادها با شمارهٔ عکس به مدل
برمی‌گردد؛ بهترین جواب نگه داشته می‌شود. سپس شناسه‌ها به «مرد» و «زن» برمی‌گردد، اندازهٔ قاب و جا افزوده می‌شود و ``cast.apply`` ظاهر را سرِ هر وصف می‌نویسد.
کجا دست نمی‌زند: موشن‌گرافیک، فیلمِ حرکت‌های ورزشی (راهنمای تن دارد)، سریالِ آدمکِ خطی.
که صدا می‌زند: ``roles.storyboarder``. نشد ⇐ None، و راهِ قبلی (``pictures.fill`` و ``cast.fix``) می‌ماند. همتای NM ندارد: آن‌جا صحنه‌ها را ``video_script`` از روی کالا می‌نویسد.

The art director: one separate question fixes the people of the film, the moment of its subject and one plain picture for every spoken line."""
from __future__ import annotations

import logging
import re

from . import schemas
from .cast import _BEARD, _FEMALE, _MALE, clean_look
from .runner import AgentError, call_json

log = logging.getLogger("instai.director")

#: بیشتر از این در یک پرسش جا نمی‌شود (پنجرهٔ مدل)؛ فیلمِ بلند تکه‌تکه پرسیده می‌شود و آدم‌ها همان می‌مانند
CHUNK = 16
TALKING = ("talking_video", "three_d")
_PERSIAN = re.compile("[\u0600-\u06ff]")
_ID = re.compile(r"\bP[1-3]\b")

SYSTEM = """You are the art director of a short film; every picture is a {frame} frame. The spoken lines are already written; you decide what the viewer sees while each line is spoken. A viewer who watches without sound must understand the film from your pictures.

Step 1, "people": the one to three people of the WHOLE film. Usually these are the host, who speaks to the viewer, and the person to whom the subject of the film happens; add another person only when a line speaks of one. Nobody else appears in the film. Only living beings that act are people: a plant, a thing, food or a place never gets an id. For each person write:
- id: P1, P2 or P3;
- {name_key}: the name the lines give this person, otherwise one or two {letters} words for the role;
- look: ONE English phrase that starts with "a man", "a woman", "a boy" or "a girl" (or with the animal, when the story is about an animal) and fixes this individual for the whole film: a concrete age, the face, the natural colour and length of the hair, for a man clean-shaven or the kind of beard, then every piece of clothing with its colour, down to the shoes. {people_rule};
- home: the ONE real place in which this person is seen through the film, with two ordinary things that stand there.

Step 2, "moment": one English sentence: what a camera sees when the subject of the film itself is happening to a person of the film. For a film about snoring: "P2 lies asleep on his back in bed with his mouth open".

Step 3, "pictures": exactly one entry for every line, in the same order:
- shot: the number of the line;
- means: what the line says, in plain English, at most 12 words;
- who: the ids of the people seen in this picture; nearly always exactly one; two only when the line itself is about two people together; empty only when a thing alone fills the picture;
- size: "wide", "waist" or "close"; never the same size three times in a row;
- place: empty when it is the home of the person; another real place only when the line itself needs it;
- picture: 12 to 30 English words. The person, called by the id, does ONE plain action that a single photograph can show. The hands hold or touch only a thing that the line speaks of; when there is no such thing the hands are free{caption_rule}.

How to choose the picture:
- a line in which the host greets, asks the viewer something at the end, or says goodbye: the host looks into the camera and makes one simple gesture. The host is seen only in such lines, in at most half of the pictures;
- a line that names the subject of the film or asks about it: the moment of step 2;
- a line that asks for something to be done: a person of the film doing exactly this with the right thing in the hands;
- a line that names a cause, a sign, a danger, a result or a piece of advice: the person of step 2 living through exactly this, so that it can be seen: a blocked nose is a person holding a handkerchief at the nose, a visit to the doctor is this person sitting in front of a doctor's desk;
- a name in brackets before a line is the character who says it: this character is seen;
- two pictures are never the same: another action, another thing in the hands;
- a picture of somebody in bed shows only this one person.

Never write in a picture: written words, signs, labels, book pages, screens, charts, icons, symbols, arrows, thought bubbles, floating, giant or imaginary things, a picture inside a picture, a bare organ of the body, two moments at once, a comparison, a feeling without a visible action, a disgusting detail, or the look and the clothes again."""

IRANIAN = "People are Iranians of today in ordinary modern clothes, unless the lines tell of another time, another country or a made-up world; every woman wears a neat headscarf with its colour; a man and a woman never touch each other"
ANYWHERE = "People wear ordinary modern clothes, unless the lines tell of another time or a made-up world"
CAPTION = """;
- persian: what is SEEN in this picture (never the spoken line again), told to the owner of the page in one short and simple Persian sentence without ids, for example «مجری با لبخند دست تکان می‌دهد»"""
#: گوینده‌ای که نامِ خودش نیست
GENERIC = frozenset(("", "راوی", "گوینده", "مجری", "میزبان", "نریتور", "narrator", "host", "presenter", "speaker", "voiceover", "voice over"))


# ------------------------------------------------------------------ وارسیِ جواب

#: چیزی که در عکس کشیده نمی‌شود یا درهم درمی‌آید
_NOT_A_PHOTO = re.compile(r"\b(?:illustrat\w+|diagrams?|infographics?|icons?|symbols?|arrows?|charts?|graphs?|collages?|split[- ]screens?|(?:thought|speech) bubbles?|x-rays?|cross-sections?|label(?:l?ed|s)?|captions?|(?:signs?\b(?! of\b))|signboards?|"
                          r"posters?|banners?|logos?|imaginary|floating|gigantic|giant|oversized|superimposed|written|silhouetted?|(?:the )?words?|styli[sz]ed|animat(?:ed|ion)|abstract|symboli[sz]\w*|represent\w*|"
                          r"metaphor\w*|(?:image|picture)s? (?:of|showing|depicting|that shows?))\b", re.I)
#: چیزی که رویش نوشته است؛ مدلِ عکس خطِ درهم می‌کشد. جمله‌ای که خودش از آن می‌گوید («یادداشت کن») نگهش می‌دارد
_HAS_WRITING = re.compile(r"\b(?:notebooks?|notepads?|textbooks?|magazines?|newspapers?|documents?|certificates?|calendars?|(?:white|black|chalk)boards?)\b", re.I)
#: «…, showing signs of fatigue»: در عکس همان «خسته به نظر می‌رسد» است؛ ماندنِ واژهٔ sign کلِ جمله را از پاک‌سازیِ تابلوها می‌انداخت
_SIGNS_OF = re.compile(r",?\s*(?:and\s+)?(?:showing|with|displaying|revealing|shows|displays)\s+(?:[a-z]+\s+){0,2}signs?\s+of\s+[^,.]+", re.I)
#: کسی که از آدم‌های فیلم نیست
_SOMEONE = re.compile(r"\b(?:person|people|someone|somebody|man|woman|boy|girl|child|patient|doctor|character|figure)\b", re.I)
#: چیزِ بی‌ربطی که مدل وقتی کاری به ذهنش نمی‌رسد در دستِ آدم می‌گذارد
_ODD_PROP = re.compile(r",?\s*(?:and\s+)?(?:while\s+)?(?:gently\s+)?hold(?:s|ing)(?: up)?\s+an?\s+(?:[a-z-]+,?\s+){0,3}(?:stones?|pebbles?|rocks?|crystals?|orbs?|spheres?|feathers?|marbles?|cubes?)\b(?:\s+(?:in|with)\s+(?:his|her|their|one|both)\s+(?:[a-z]+\s+)?hands?)?", re.I)
_SMALL_WORDS = frozenset("a an the his her their its and or of in on at with into onto from to for as is are he she they it one while slightly gently carefully softly slowly small expression face looking looks".split())


def _words(text: str) -> set[str]:
    """واژه‌های پرمعنای یک وصفِ انگلیسی، بی ریشه‌یابیِ دقیق («gently pours water» ⇐ {pour, water})."""
    return {re.sub(r"(?:ing|ed|es|s)$", "", w) for w in re.findall(r"[a-z]{3,}|p[1-3]\b", (text or "").lower()) if w not in _SMALL_WORDS}


def alike(a: str, b: str) -> float:
    """شباهتِ دو وصف (۰ تا ۱): سهمِ واژه‌های مشترک."""
    one, two = _words(a), _words(b)
    return len(one & two) / len(one | two) if one and two else 0.0


def _in_bed(p: dict) -> bool:
    """آیا این عکس آدمِ خوابیده یا روی تخت را نشان می‌دهد؟ (``framing`` با واژه‌های آدم کار می‌کند، نه با شناسه)"""
    from instai.production import framing

    return framing.in_bed(_ID.sub("the man", f"{p.get('picture') or ''} {p.get('place') or ''}"))


def _alone(p: dict) -> None:
    """عکسِ تخت فقط آدمِ اول را نگه می‌دارد (درجا): تکه‌ای که از نفرِ دوم می‌گوید می‌رود («…, mimicking P2»)."""
    ids = list(dict.fromkeys(_ID.findall(str(p.get("picture") or ""))))
    if len(ids) > 1 and _in_bed(p):
        parts = re.split(r"\s*,\s*|\s+(?=and\s|while\s|next to\s|beside\s|with P)", str(p["picture"]).strip(" ."))
        kept = [x for x in parts if not any(i in x for i in ids[1:])]
        p.update(picture=re.sub(r"\s+(?:and|while)$", "", ", ".join(kept)) if kept and ids[0] in " ".join(kept) else f"{ids[0]} lies asleep in bed", who=ids[:1])


def host_of(pictures: list[dict]) -> str:
    """شناسهٔ مجری: آدمِ نمای اول، اگر تنها باشد؛ وگرنه آدمِ نمای آخر. نبود ⇐ خالی."""
    for p in (pictures[0], pictures[-1]) if pictures else ():
        if len(p.get("who") or []) == 1:
            return p["who"][0]
    return ""


def bad_pictures(pictures: list[dict]) -> dict[int, str]:
    """عکس‌هایی که نباید کشیده شوند: جایشان در فهرست ⇐ دلیل به انگلیسی (برای خودِ مدل)."""
    out = {}
    for i, p in enumerate(pictures):
        text = str(p.get("picture") or "")
        found = _NOT_A_PHOTO.search(text)
        paper = _HAS_WRITING.search(text)
        if _PERSIAN.search(text) or len(text.split()) < 6:
            out[i] = "is not a full English sentence"
        elif found:
            out[i] = f"asks for '{found.group(0)}', which a photograph of this film cannot show; show a person of the film in the situation of the line instead"
        elif paper and not _words(paper.group(0)) & _words(str(p.get("means") or "")) and not re.search(r"\b(?:writ|note|read|study|learn)\w*", str(p.get("means") or ""), re.I):
            out[i] = f"shows '{paper.group(0)}', a thing with writing on it that the line does not speak of; show a person of the film in the situation of the line instead"
    return out


def defects(pictures: list[dict], people: list[dict]) -> list[str]:
    """ایرادهای جوابِ مدل، جمله به جمله و با شمارهٔ عکس (به انگلیسی، چون به خودِ مدل برمی‌گردد). خالی یعنی پذیرفته."""
    known = {str(p.get("id")) for p in people}
    nouns = {str(p.get("id")): short_of(str(p.get("look") or "")).removeprefix("the ") for p in people}
    out = [f"picture {pictures[i].get('shot') or i + 1} {why}" for i, why in bad_pictures(pictures).items()]
    for i, p in enumerate(pictures):
        n, text = p.get("shot") or i + 1, str(p.get("picture") or "")
        odd = _ODD_PROP.search(text)
        if odd and not _words(odd.group(0)) & _words(str(p.get("means") or "")) - {"hold"}:
            out.append(f"in picture {n} the hands hold something the line does not speak of ('{odd.group(0).strip(' ,')}'); leave the hands free")
        if set(_ID.findall(text)) - known:
            out.append(f"picture {n} names somebody who is not in people")
        elif p.get("who") and not _ID.search(text) and not any(nouns.get(w) and re.search(rf"\b{nouns[w]}\b", text, re.I) for w in p["who"]):
            out.append(f"picture {n} must call the person by the id ({', '.join(p['who'])}), not by a name or a role")
        elif not p.get("who") and not _ID.search(text) and _SOMEONE.search(text):
            out.append(f"picture {n} shows somebody who is none of the people of the film; show one of {', '.join(sorted(known))} by the id")
        if len(set(_ID.findall(text))) > 1 and _in_bed(p):
            out.append(f"picture {n} shows two people in a bed; show only one")
        twin = next((j for j in range(i) if alike(text, str(pictures[j].get("picture") or "")) >= 0.72), None)
        if twin is not None:
            out.append(f"pictures {pictures[twin].get('shot') or twin + 1} and {n} are the same; give picture {n} another action")
    host = host_of(pictures)
    if host and len(people) > 1 and len(pictures) >= 5:
        mine = [p.get("shot") or i + 1 for i, p in enumerate(pictures) if (p.get("who") or []) == [host]]
        if len(mine) > 0.6 * len(pictures):
            other = next((p["id"] for p in people if p.get("id") != host), "the other person")
            out.append(f"{host} is seen in {len(mine)} of {len(pictures)} pictures; in the pictures {', '.join(map(str, mine[1:-1]))} show {other} living through what the line says")
    return out


# ------------------------------------------------------------------ پرسش

def _schema(count: int, name_key: str) -> dict:
    """طرحِ جواب برای همین شمار نما؛ صفحهٔ فارسی برای هر عکس یک شرحِ فارسی هم می‌خواهد (صاحبِ صفحه همان را در استوری‌بورد می‌خواند)."""
    who = {"type": "string", "enum": ["P1", "P2", "P3"]}
    text = {"type": "string"}
    caption = {"persian": text} if name_key == "persian_name" else {}
    return {"type": "object", "required": ["people", "moment", "pictures"], "properties": {
        "people": schemas._arr({"type": "object", "required": ["id", name_key, "look", "home"], "properties": {"id": who, name_key: schemas._s(), "look": schemas._s(), "home": schemas._s()}}, minItems=1, maxItems=3),
        "moment": text,
        "pictures": schemas._arr({"type": "object", "required": ["shot", "means", "who", "size", "place", "picture", *caption], "properties": {
            "shot": {"type": "integer"}, "means": text, "who": schemas._arr(who, maxItems=2), "size": {"type": "string", "enum": ["wide", "waist", "close"]}, "place": text, "picture": schemas._s(), **caption}},
            minItems=count, maxItems=count)}}


def _tidy(data: dict) -> dict:
    """جوابِ خام، پیش از وارسی: آدمِ تکراری می‌رود، و «چه کسی» از خودِ وصف کامل می‌شود (مدل گاهی P2 را در متن می‌نویسد و در who نه)."""
    seen, people = set(), []
    for p in data.get("people") or []:
        if isinstance(p, dict) and p.get("id") not in seen:
            seen.add(p.get("id"))
            people.append(p)
    data["people"] = people
    names = _names([p for p in data.get("pictures") or [] if isinstance(p, dict)], people)
    for i, p in enumerate(data.get("pictures") or []):
        if isinstance(p, dict):
            for name, pid in names.items():                                   # «Pashmak sits …» ⇐ «P1 sits …»
                p["picture"] = re.sub(rf"\b{name}\b", pid, str(p.get("picture") or ""))
            p["picture"] = re.sub(r"\bcartoon(?:ish)?\s+(?=[a-z])", "", str(p.get("picture") or ""), flags=re.I)      # «a cartoon sun»؛ سبک جدا گفته می‌شود
            said = list(dict.fromkeys([*_ID.findall(str(p.get("picture") or "")), *(w for w in p.get("who") or [] if isinstance(w, str))]))
            p["who"] = [w for w in said if w in seen][:2]
            p.setdefault("place", "")
    return data


_TITLES = r"(?:آقای?|خانوم|خانم|دکتر|استاد|عمو|خاله|دایی|عمه|ننه|بابا|مامان|مادربزرگ|پدربزرگ|حاج|سید|شاهزاده|پادشاه|ملکه)"


def real_name(name: str, lines: list[str], speakers=()) -> bool:
    """آیا این نامِ خودِ یک شخصیت است («آقا مرتضی»، «پشمک») یا فقط واژه‌ای از فیلم‌نامه («گل»، «جوان»)؟

    چرا: نامِ شخصیت در صفحه می‌ماند و در قسمتِ بعد هر جا همان واژه بیاید همان آدم آورده می‌شود؛ «گل» در صفحهٔ گل‌فروشی نامِ کسی نیست."""
    name, said = name.strip(), "\n".join(lines).replace("ي", "ی").replace("ك", "ک")
    if not name or name.lower() in GENERIC:
        return False
    if name in speakers or re.match(rf"{_TITLES}\s+\S", name):
        return name in speakers or name in said
    word = re.escape(name)
    if re.search(rf"(?:به نامِ?|به اسمِ?|اسمش|نامش)\s+{word}(?!\w)", said):
        return True
    common = re.search(rf"(?:این|آن|اون|یک|یه|هر|چند|همان|همین)\s+{word}(?!\w)|(?<!\w){word}(?:\u200c?ها|\u200cهای|\u200cتان|\u200cتون|\u200cدان)", said)
    return not common and len(re.findall(rf"(?:^|[\n.!؟?،؛:»«\"]\s*){word}(?!\w)", said)) >= 1


#: نامِ آدمی که فیلم‌نامه نامی برایش ندارد؛ در قسمت‌های بعد هم همان آدمِ همیشگیِ صفحه است
ROLE = "نقشِ فیلم"
_KINDS_FA = {"man": "آقا", "woman": "خانم", "boy": "پسر", "girl": "دختر", "cat": "گربه", "kitten": "بچه‌گربه", "dog": "سگ", "puppy": "توله‌سگ", "sparrow": "گنجشک", "bird": "پرنده", "rabbit": "خرگوش"}


def _regulars(meta: dict, lines: list[str]) -> dict[str, str]:
    """آدم‌های ثابتِ همین صفحه که به این فیلم می‌خورند: نامشان در فیلم‌نامه هست، یا مجریِ صفحه‌اند. نام ⇐ ظاهرِ ثبت‌شده، یا همان وصفی که صاحبِ صفحه نوشته (شاید فارسی). حداکثر سه نفر."""
    known, said = meta.get("known_looks") or {}, " ".join(lines)
    people = {**{n: str(v).strip()[:240] for n, v in (meta.get("page_people") or {}).items() if str(v).strip()}, **known}
    named = [n for n in people if n and re.search(rf"(?<!\w){re.escape(n)}(?!\w)", said) and real_name(n, lines, meta.get("speakers") or ())]
    hosts = [n for n in known if n not in named and n.startswith("مجری") and fits_voice(known[n], meta)]
    roles = [n for n in known if n.startswith(ROLE)]
    return {n: people[n] for n in [*named, *hosts[:1], *roles[:2]][:3]}


def fits_voice(look: str, meta: dict) -> bool:
    """آیا این ظاهر با صدای راوی هم‌جنس است؟ صدا معلوم نیست ⇐ بله."""
    voice = meta.get("narrator_gender")
    male, female = bool(_MALE.search(look) or _BEARD.search(look)), bool(_FEMALE.search(look))
    return male == female or voice not in ("male", "female") or (voice == "male") == male


def _question(meta: dict, lines: list[str], first: int, fixed: list[dict], name_key: str) -> str:
    """متنِ پرسش برای نماهای ``first`` به بعد. fixed: آدم‌های تکهٔ پیشِ همین فیلم."""
    script = meta.get("script") or {}
    about = str(script.get("title") or meta.get("episode_title") or "").strip()
    out = [f"Subject of the film: {about}"] if about else []
    if meta.get("visual_style"):
        out.append(f"Look of the pictures: {meta['visual_style']}")
    host = str(meta.get("host_name") or "")
    if host:
        out.append(f"The host of the film is called {host}.")
    elif meta.get("narrator_gender") in ("male", "female"):
        out.append(f"The host speaks with a {'man' if meta['narrator_gender'] == 'male' else 'woman'}'s voice, so the host is a {'man' if meta['narrator_gender'] == 'male' else 'woman'}.")
    if fixed:
        out.append("The people of this film are already fixed, repeat them: " + "; ".join(f"{p['id']} = {p[name_key]}: {p['look']}; home: {p['home']}" for p in fixed))
    else:
        regular = _regulars(meta, lines)
        if regular:
            out.append("People this page already has; use the ones that fit, with exactly this name and this look (in English): " + "; ".join(f"{n} = {look}" for n, look in regular.items()))
    return "\n".join([*out, "Lines:", *(f"{n}. {line}" for n, line in enumerate(lines[first:first + CHUNK], 1))])


def _ask(meta: dict, lines: list[str], first: int, fixed: list[dict], provider) -> dict | None:
    """یک تکه از فیلم را می‌پرسد. خروجی: جوابی که ایرادش از همه کمتر است، یا None."""
    persian = (meta.get("language") or "fa").startswith("fa")
    name_key = "persian_name" if persian else "name"
    count, best = len(lines[first:first + CHUNK]), []

    def judge(data: dict) -> list[str]:
        """ایرادهای این جواب؛ هر جواب با شمارِ ایرادش کنار گذاشته می‌شود تا بهترین بماند."""
        wrong = defects(data["pictures"], data["people"])
        best.append((len(wrong), len(best), data))
        return [] if len(best) > 1 and len(wrong) < 2 else wrong              # یک ایرادِ مانده را خودِ برنامه درست می‌کند؛ هر پرسش نیم دقیقه است

    system = SYSTEM.format(frame=meta.get("frame") or "vertical 9:16", name_key=name_key, letters="Persian" if persian else "short", people_rule=IRANIAN if persian else ANYWHERE, caption_rule=CAPTION if persian else "")
    try:
        call_json("director", _schema(count, name_key), system=system, user=_question(meta, lines, first, fixed, name_key), meta={**meta, "director_shots": count}, provider=provider,
                  max_tokens=900 + 220 * count, max_attempts=3, temperature=0.4, transform=_tidy, semantic=judge)
    except AgentError as e:
        if not best:
            log.warning("the art director did not answer: %s", e)
            return None
    data = min(best)[2]
    for p in data["people"]:
        p["name"] = str(p.pop(name_key, "") or "").strip()
    return data


# ------------------------------------------------------------------ از جواب تا وصفِ عکس

_ANIMAL = re.compile(r"\b(cat|kitten|dog|puppy|sparrow|bird|rabbit|fox|bear|lion|tiger|mouse|horse|cow|sheep|goat|fish|duck|hen|rooster|chicken|turtle|elephant|monkey|parrot|pigeon|owl|wolf|bee|butterfly|ant|snake|frog|camel|donkey|deer|robot|fairy|dragon)\b", re.I)
_NO_SCARF = re.compile(r"\b(?:head ?scarf|scarf|hijab|shawl|veil|chador|maghnaeh)\b", re.I)
_HAIR_OUT = re.compile(r"^\s*(?:with\s+)?(?:[a-z-]+,?\s+){0,6}hair\b(?:\s+(?:pulled|tied|styled|partially|partly|half|falling|flowing|reaching)[^,]*)?$", re.I)
#: این جاها در انگلیسی «on» می‌گیرند
_ON = re.compile(r"\b(?:balcony|terrace|street|roof(?:top)?|hill|beach|sidewalk|pavement|bridge|farm|road|path)\b", re.I)


def short_of(look: str) -> str:
    """عبارتِ کوتاهِ یک آدم: «the man»، «the girl»، «the cat»؛ شناخته نشد ⇐ «the character»."""
    m = re.match(r"\s*(?:an?\s+)?(?:[a-z-]+,?\s+){0,5}?(man|woman|boy|girl)\b", look or "", re.I) or _ANIMAL.search(look or "")
    return f"the {m[1].lower()}" if m else "the character"


_AGE = re.compile(r"\b(?:\d+|teen\w*|twenties|thirties|forties|fifties|sixties|seventies|eighties|years?[- ]old|young|middle-aged|elderly|old|little)\b", re.I)


def dressed(look: str, persian: bool = True) -> str:
    """ظاهرِ یک آدم، یک‌دست: سنِ نگفته گذاشته می‌شود (بی سن، مدل در هر نما سنِ دیگری می‌کشد)؛ زن ریش و «clean-shaven» نمی‌گیرد و در صفحهٔ فارسی روسری دارد (مدل گاهی می‌نوشت و گاهی نه، و در نماها کم و زیاد می‌شد)؛ دامنِ کوتاه بلند می‌شود."""
    text = clean_look(re.sub(r"\s*,\s*(?:and\s+)?(?:always\s+|usually\s+|often\s+)?(?:(?:standing|sitting|seated|perched|lying|kneeling|leaning|holding|looking|smiling)\b[^,]*|(?:with\s+)?an?\s+(?:[a-z-]+,?\s+){0,2}(?:expression|smile|gaze|look)\b[^,]*)", "", look or "", flags=re.I))
    if text and not _AGE.search(text):
        text = re.sub(r"^(an?\s+(?:[a-z-]+,?\s+){0,3}?(man|woman|boy|girl))\b,?", lambda m: f"{m[1]} about {9 if m[2].lower() in ('boy', 'girl') else 35} years old,", text, count=1, flags=re.I)
    if not _FEMALE.search(text) or _MALE.search(text):
        return text
    parts = [p for p in re.split(r"\s*,\s*", text) if p and not re.fullmatch(r"(?:and\s+)?(?:clean-shaven|.*\bbeard\b.*)", p, re.I)]
    if persian:
        parts = [re.sub(r"\b(?:mini|midi|short|knee-length|pencil)[- ]skirt\b", "long skirt", re.sub(r"\bleggings\b", "loose trousers", p, flags=re.I), flags=re.I) for p in parts]
        if not _NO_SCARF.search(text):
            at = next((i for i, p in enumerate(parts) if _HAIR_OUT.match(p)), None)
            scarf = "a neat cream headscarf over the hair"
            parts = [*parts[:at + 1], scarf, *parts[at + 1:]] if at is not None else [parts[0], scarf, *parts[1:]]
    return ", ".join(parts)


#: واژهٔ بزرگ‌نویسی که نامِ کسی نیست
_NOT_NAMES = frozenset("The Close Wide Waist Two One Three Persian Iranian His Her Its With While Both Then After Before Outdoors Inside Outside Sunlight Morning Evening Near Very From Under Over There This That These Those Some Several".split())


#: حرفِ فارسی ⇐ صامتِ لاتین؛ بزرگ‌ها دوحرفی‌اند: C چ، S ش، K خ، G ق و غ، Z ژ. واو و ی گاهی صامت و گاهی مصوت‌اند و شمرده نمی‌شوند
_LETTERS = dict(zip("پبتطثسصجچحهخدذزضظژرشغقفکكگلمن", "pbttsssjChhKdzzzzZrSGGfkkglmn"))


def _bones(name: str) -> str:
    """صامت‌های یک نام، فارسی یا لاتین، تا «پشمک» با «Pashmak» و «Poshmak» یکی شود."""
    if _PERSIAN.search(name):
        return "".join(_LETTERS.get(c, "") for c in name)
    text = re.sub(r"(?<=[aeiou])h$", "", name.lower())                          # «Sarah» همان ساراست
    for latin, one in (("ch", "C"), ("sh", "S"), ("kh", "K"), ("gh", "G"), ("zh", "Z"), ("q", "G"), ("ck", "k"), ("c", "k"), ("x", "ks")):
        text = text.replace(latin, one)
    return re.sub(r"[^a-zA-Z]|[aeiouvwy]", "", text)


def _acts(word: str, text: str) -> bool:
    """آیا این واژهٔ بزرگ‌نویس مثلِ نامِ یک نفر به کار رفته («Pashmak sits …»، «looks at Pashmak.»)؟ «a Turkish coffee pot» و «fresh Arabica beans» نامِ کسی نیست."""
    return bool(re.search(rf"(?:^|[.!?,]\s+|\b(?:and|while|as|where|when|then)\s+){word}(?:['’]s\b|,|\s+(?:is|and|[a-z]+ly|[a-z]+s)\b)", text)
                or re.search(rf"\b(?:at|to|towards?|with|beside|behind|near|by|of|from|for|and|[a-z]+(?:s|ing))\s+{word}(?:['’]s\b|[,.;]|$|\s+(?:and|with|in|on|at|while|as|who|is|from|by|to|near|beside|under|[a-z]+ly)\b)", text))


def _names(pictures: list[dict], people: list[dict] = ()) -> dict[str, str]:
    """نام‌های لاتینی که مدل به‌جای شناسه نوشته («Pashmak sits …») ⇐ شناسهٔ همان آدم: همان حرف‌های نامِ فارسی، یا «Poshmak, the white cat»، وگرنه کسی که بیش از همه در همان عکس‌هاست."""
    called = {str(p.get("id")): [_bones(w) for w in str(p.get("persian_name") or p.get("name") or "").split()] for p in people}
    nouns = {str(p.get("id")): short_of(str(p.get("look") or "")).removeprefix("the ") for p in people}
    score: dict[str, dict[str, int]] = {}
    for p in pictures:
        text = str(p.get("picture") or "")
        for w in set(re.findall(r"\b[A-Z][a-z]{2,}\b", text)) - _NOT_NAMES:
            says = next((i for i, bones in called.items() if len(_bones(w)) > 1 and _bones(w) in bones), "") or next((i for i, n in nouns.items() if n and re.search(rf"\b{w},? the (?:[a-z-]+ ){{0,3}}{n}\b", text)), "")
            if not (says or _acts(w, text)):
                continue
            row = score.setdefault(w, {})
            if says:
                row[says] = row.get(says, 0) + 5
            for i in p.get("who") or []:
                row[i] = row.get(i, 0) + 1
    out = {}
    for w, row in score.items():
        best = sorted(row, key=lambda i: -row[i])
        if best and (len(best) == 1 or row[best[0]] > row[best[1]]):
            out[w] = best[0]
    return out


def _called(text: str, who: list[str], people: dict[str, dict]) -> str:
    """شناسه‌ها ⇐ «the man»؛ دو هم‌جنس در یک عکس ⇐ «the first man» و «the second man»."""
    short = {pid: people[pid]["short"] for pid in who if pid in people}
    if len(short) == 2 and len(set(short.values())) == 1:
        a, b = short
        short = {a: short[a].replace("the ", "the first ", 1), b: short[b].replace("the ", "the second ", 1)}
    text = _ID.sub(lambda m: short.get(m[0]) or (people[m[0]]["short"] if m[0] in people else "the person"), text)
    text = re.sub(r"\b(the (?:first |second )?([a-z]+)),\s+the\s+(?:[a-z-]+\s+){0,4}\2\s*,", r"\1", text, flags=re.I)                       # «The cat, the fluffy white cat, sits»
    text = re.sub(r"\b(the (?:first |second )?[a-z]+),?\s+the\s+[a-z]+\b(?=\s+[a-z]+s\b)", r"\1", re.sub(r"\b(the [a-z]+)(?:,?\s+\1\b)+", r"\1", text, flags=re.I), flags=re.I)      # «Pashmak the cat sits» ⇐ «The cat sits»
    return re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m[1] + m[2].upper(), re.sub(r"\s+", " ", text).strip())


#: وصف خودش می‌گوید کجاست؛ خانهٔ آدم دیگر گفته نمی‌شود
_ELSEWHERE = re.compile(r"\b(?:in|at|inside|outside|through|along|near|by|in front of)\s+(?:an?|the|his|her)\s+(?:[a-z-]+\s+){0,3}?(shop|store|market|supermarket|street|park|clinic|hospital|school|classroom|restaurant|cafe|café|pharmacy|bank|bus|car|train|mall|gym|field|farm|forest|"
                        r"beach|river|mountains?|road|sidewalk|doctor['’]s (?:desk|office)|waiting room|garage|workshop|stadium)\b", re.I)
_SKY = re.compile(r"\b(?:the|an?)\s+(?:[a-z-]+\s+){0,3}(?:sky|sun|sunset|sunrise|stars|clouds)\b", re.I)
_WINDOW = re.compile(r"\bwindow(?:s|sills?|[ -]ledge)?\b", re.I)
_FLIES = re.compile(r"\b(?:fl(?:y|ies|ying)|soar(?:s|ing)?|glid(?:es|ing))\b", re.I)
_INSIDE = re.compile(r"\b(?:room|kitchen|bedroom|office|studio|shop|store|clinic|library|hall|classroom|apartment|house)\b", re.I)


def _place(p: dict, people: dict[str, dict]) -> str:
    """جملهٔ جا: خانهٔ آدمِ عکس، مگر جمله جای دیگری بخواهد. «balcony» وقتی خانه‌اش بالکن است همان خانه است، تا اتاق در همهٔ نماها یکی بماند."""
    home = next((people[w]["home"] for w in p.get("who") or [] if w in people), "")
    said = re.sub(r"\bP[1-3](?:['’]s)?\s*", "", str(p.get("place") or "")).strip(" .,")
    said = re.sub(r"^(?:(?:in|on|at|inside)\s+)?(?:the\s+same\s+)?", "", said, flags=re.I)
    away = _ELSEWHERE.search(str(p.get("picture") or ""))
    if away and not said and away[1].lower() not in home.lower():
        return ""
    said = home if not said or _words(said) <= _words(home) else said
    if re.fullmatch(r"(?:the\s+)?(?:outdoors?|outside|open air|nature)", said, re.I):
        return "Outdoors in soft daylight."
    if not said or _PERSIAN.search(said) or len(_words(said) & _words(str(p.get("picture") or ""))) >= max(2, 0.7 * len(_words(said))):
        return ""
    seen = str(p.get("picture") or "")
    if _WINDOW.search(seen) and not _INSIDE.search(said):                   # گنجشک روی لبهٔ پنجره است، نه روی درختِ خودش: اتاقِ آن یکی
        said = next((c["home"] for c in people.values() if _INSIDE.search(c["home"])), "")
        if not said:
            return ""
        for w in p.get("who") or []:                                        # از این به بعد هم همان‌جاست
            people.get(w, {}).update(home=said)
    if (_SKY.search(seen) and _INSIDE.search(said) or said == home and _FLIES.search(seen)) and not _WINDOW.search(seen):
        return "Outdoors under the open sky."                               # آسمان از وسطِ اتاق دیده نمی‌شود، و پرنده در هواست، نه در لانه
    said = re.sub(r"^(?:in|on|at)\s+", "", said.strip(" ."), flags=re.I)
    said = said if re.match(r"(?:an?|the|his|her|their)\s", said, re.I) else f"a {said}"
    return f"{'On' if _ON.search(said.split(' with ')[0]) else 'In'} {said[0].lower()}{said[1:]}."


_FRAME = {"wide": "Wide shot. ", "waist": "Waist-up shot. ", "close": "Close-up, head and shoulders. "}
#: جانور کمر و شانه ندارد و «تمام‌قدِ آدم» یک آدم کنارش می‌کشد
_FRAME_ANIMAL = {"wide": "A wide view. ", "waist": "A near view at eye level. ", "close": "A very near view at eye level. "}
#: کاری که چیزی در دست دارد: قابِ سر و شانه آن را نشان نمی‌دهد
_WITH_THING = re.compile(r"\b(?:spray|wip|wash|clean|dig|plant|feed|stir|knead|typ|sew|paint|fix|repair|tie|mix|measur|fill|squeez|peel|press|pull|push|lift|put|plac|tak|examin|pet|us)(?:e?s|ing)\b|\bwith (?:his|her|both) (?:\w+ )?(?:hands?|fingers?|fingertips|thumb)|"
                         r"\b(?:looks?|looking|peers?|gaz\w+|star\w+|smil\w+) (?:\w+ly )?(?:at|into|over) (?!(?:the )?(?:camera|viewer|lens|distance)\b)|\bwatch(?:es|ing) (?!(?:the )?(?:camera|viewer|lens)\b)", re.I)


def _framed(text: str, place: str, size: str, count: int, before: list[str], animal: bool = False) -> tuple[str, str]:
    """اندازهٔ قاب سرِ وصف (آدمِ خوابیده اندازه نمی‌گیرد، قابِ خودش را دارد): کاری که پا و زمین می‌خواهد تمام‌قد، کارِ دست نیم‌تنه، و سه قابِ یک‌اندازه پشتِ هم نه. خروجی: (وصف، اندازه)."""
    from instai.production import framing

    from .storyboard_builder import _FACE_ONLY, _HANDS_BUSY, _WHOLE_BODY

    if framing.in_bed(f"{text} {place}"):
        return text, "bed"
    if not count:                                                          # چیزِ تنها: «A close-up of …» را خودش گفته
        return (text if framing.kind(text) or size != "close" else f"Close-up. {text}"), "thing"
    text = re.sub(r"^(?:an?\s+)?(?:close[- ]up|wide|waist[- ]up|medium)(?:\s+(?:shot|view))?(?:\s+of)?\s+(?=\w)", "", text, flags=re.I)
    text = text[:1].upper() + text[1:]
    if animal:
        size = size if before[-2:] != [size, size] else "waist" if size != "waist" else "wide"
        return _FRAME_ANIMAL[size] + text, size
    whole, hands = bool(_WHOLE_BODY.search(text)), bool(_HANDS_BUSY.search(text) or _WITH_THING.search(text))
    if whole:
        size = "wide"
    elif size == "close" and (hands or count > 1):
        size = "waist"
    if before[-2:] == [size, size]:
        size = {"wide": "wide" if whole else "waist", "waist": "wide" if hands or not _FACE_ONLY.search(text) or count > 1 else "close", "close": "waist"}[size]
    return _FRAME[size] + text, size


def _title_words(text: str) -> set[str]:
    """واژه‌های پرمعنای یک متنِ فارسی یا انگلیسی، بی اعراب و نیم‌فاصله."""
    said = re.sub("[\u064b-\u0652\u0670]", "", (text or "").replace("\u200c", " ").replace("ي", "ی").replace("ك", "ک"))
    return {w for w in re.findall(r"[\w]{3,}", said) if w not in ("است", "برای", "چرا", "آیا", "این", "the", "and", "why", "how", "که", "شما", "می‌شود")}


def _give_moment(p: dict, moment: str, who: list[str], title: str) -> None:
    """این نما «لحظهٔ فیلم» را نشان می‌دهد (درجا)، با شرحِ فارسیِ خودش."""
    p.update(picture=moment, who=who[:2], place="", persian=f"لحظهٔ اصلیِ فیلم: {title}" if title else "لحظهٔ اصلیِ فیلم")


def _show_the_moment(pictures: list[dict], lines: list[str], moment: str, title: str) -> None:
    """اگر هیچ عکسی خودِ موضوع را نشان نمی‌دهد، جمله‌ای که از موضوع می‌پرسد و فقط مجری را دارد «لحظه» را می‌گیرد (درجا)."""
    host, words = host_of(pictures), _title_words(title)
    who = _ID.findall(moment)
    if len(pictures) < 5 or not host or not who or who == [host] or not words or _NOT_A_PHOTO.search(moment) or any(alike(moment, p["picture"]) >= 0.4 for p in pictures):
        return
    for i in range(1, len(pictures) - 1):
        if pictures[i]["who"] == [host] and len(words & _title_words(lines[i])) >= 0.6 * len(words):
            _give_moment(pictures[i], moment, who, title)
            return


def direct(storyboard: dict, meta: dict, provider=None) -> list[dict] | None:
    """وصفِ عکسِ نماها را (درجا) از نو می‌نویسد. خروجی: آدم‌های فیلم به همان شکلی که ``cast.apply`` می‌خواهد (name، called، short، look، shots)، یا None وقتی این فیلم کارِ او نیست یا مدل جواب نداد."""
    from . import moves

    shots = [sh for sc in storyboard.get("scenes", []) for sh in sc.get("shots", [])]
    mine = [i for i, s in enumerate(shots) if s.get("technique") != "motion_graphics"]
    if len(mine) < 2 or meta.get("format") == "mini_series_channel" or re.search(r"\bstick[- ]?(?:figures?|man|men)\b", str(meta.get("visual_style") or ""), re.I):
        return None
    if any(moves.guide_for(shots[i].get("image_prompt") or "") for i in mine):
        return None
    speakers = list(dict.fromkeys(str(s.get("speaker") or "").strip() for s in shots if str(s.get("narration") or "").strip()))
    named = [n for n in speakers if n.lower() not in GENERIC]
    meta = {**meta, "speakers": named}
    if len(speakers) == 1 and named:                                        # همهٔ فیلم را یک نفرِ نام‌دار می‌گوید: مجری اوست
        meta["host_name"] = named[0]
    lines = []
    for s in shots:
        said, speaker = str(s.get("narration") or "").strip(), str(s.get("speaker") or "").strip()
        lines.append((f"[{speaker}] " if len(speakers) > 1 and speaker in named else "") + said if said else f"(nobody speaks) {str(s.get('description') or '').strip()[:160]}")
    people, pictures, moment = [], [], ""
    for first in range(0, len(lines), CHUNK):
        got = _ask(meta, lines, first, [{**p, "persian_name": p["name"]} for p in people], provider)
        if got is None:
            return None
        if not people:
            people, moment = got["people"], str(got.get("moment") or "").strip()
        pictures += got["pictures"]
    return _write(shots, mine, lines, people, pictures, moment, meta)


def _role_name(host: bool, look: str, known: dict[str, str], taken: set) -> str:
    """نامِ ثابتِ آدمی که فیلم‌نامه نامی برایش ندارد: «مجری (آقا)» یا «نقشِ فیلم (خانم)»؛ زن و مرد جدا، چون مجری با صدای راوی عوض می‌شود.

    نامِ ثبت‌شده فقط وقتی دوباره داده می‌شود که همان ظاهر باشد (مجری همیشه)، وگرنه آدمِ تازه شمارهٔ بعدی را می‌گیرد: پیرمردِ این قسمت نباید چهرهٔ جوانِ قسمتِ پیش را بگیرد."""
    noun = short_of(look).removeprefix("the ")
    base = f"{'مجری' if host else ROLE} ({_KINDS_FA.get(noun, 'شخصیت')})"
    for n in range(1, 40):
        name = base if n == 1 else f"{base} {str(n).translate(str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹'))}"
        if name not in taken and (name not in known or host or alike(known[name], look) >= 0.55):
            return name
    return base


#: دستی که به پای خودِ آدم می‌رسد؛ آدمِ ایستاده یا در حالِ راه رفتن نمی‌تواند، و مدل بدنِ تاخورده می‌کشید
_AT_FOOT = re.compile(r"\b(?:rub|touch|hold|massag|grab|grip|clutch|press|squeez|scratch|reach)\w*\s+(?:at\s+|for\s+)?(?:his|her|their)\s+(?:[a-z]+\s+){0,2}(?:heels?|foot|feet|ankles?|toes?|shins?|cal(?:f|ves))\b", re.I)
_ON_FEET = re.compile(r"\b(?:(stands?|walks?)|(standing|walking))\b(?:\s+(?:a\s+few|two|three|several|some)\s+steps)?", re.I)


def _feasible(text: str) -> str:
    """حالتی که با تنِ آدم جور درمی‌آید: کسی که پاشنه‌اش را می‌مالد نشسته است."""
    return _ON_FEET.sub(lambda m: "sits on a low bench" if m[1] else "sitting on a low bench", text, count=1) if _AT_FOOT.search(text) else text


def _also_seen(text: str, who: list[str], cast: dict[str, dict], talking: bool) -> tuple[str, list[str]]:
    """آدمی که وصف به‌جای شناسه «a man» یا «the sparrow» خوانده و در فیلم فقط یکی از او هست، شناسه می‌گیرد تا چهرهٔ خودش را داشته باشد، نه یک غریبه. خروجی: (وصف، شناسه‌ها، حداکثر دو).

    فقط در گفت‌وگوی دو شخصیتِ نام‌دار (talking) یا برای جانور: در فیلمِ مجری‌دار «a man» شاید پزشک باشد."""
    for pid, c in cast.items():
        noun = c["short"].removeprefix("the ")
        alone = sum(x["short"] == c["short"] for x in cast.values()) == 1
        if re.search(rf"\b{pid}\b", text) or not alone or not (talking or _ANIMAL.fullmatch(noun)):
            continue
        named = re.compile(rf"\bthe\s+{noun}\b|\ban?\s+{noun}\b(?!\s+(?:in|with|wearing)\b)", re.I)
        if named.search(text) and (pid in who or len(who) < 2):
            text, who = named.sub(pid, text), who if pid in who else [*who, pid]
    return text, who


def _caption(p: dict, line: str, cast: dict, persian: bool) -> str:
    """شرحِ یک نما برای صاحبِ صفحه: جملهٔ فارسیِ مدل با نامِ آدم‌ها به‌جای شناسه؛ نبود ⇐ خودِ جملهٔ گفتنی. صفحهٔ غیرفارسی ⇐ معنیِ جمله."""
    if not persian:
        return str(p.get("means") or "").strip()
    text = re.sub(r"\(?\bP[1-3]\b\)?", lambda m: cast.get(re.sub(r"\W", "", m[0]), {}).get("plain", ""), str(p.get("persian") or "")).strip(" .")
    for c in cast.values():                                                 # نامی که مدل از خودش ساخته («علی») در شخصیت‌های صفحه نیست؛ «گل» جز اولِ جمله همان گل است
        if c["alias"]:
            text = re.sub(rf"{'^' if c['alias_is_word'] else '(?<!' + chr(92) + 'w)'}{re.escape(c['alias'])}(?!\w)", c["plain"], text)
    return text if len(_PERSIAN.findall(text)) >= 8 else line


def _write(shots: list[dict], mine: list[int], lines: list[str], people: list[dict], pictures: list[dict], moment: str, meta: dict) -> list[dict] | None:
    """جوابِ سنجیده را در نماها می‌نویسد (درجا) و فهرستِ آدم‌ها را می‌سازد."""
    from .storyboard_builder import no_puppets

    persian = (meta.get("language") or "fa").startswith("fa")
    known, script = meta.get("known_looks") or {}, meta.get("script") or {}
    host, cast, taken = host_of(pictures), {}, set()
    for p in people:
        name = said_as = p["name"][:60]
        look = dressed(str(p.get("look") or ""), persian)
        if not look:
            continue
        if p["id"] == host and meta.get("host_name"):
            name = str(meta["host_name"])[:60]
        elif persian and not real_name(name, lines, meta.get("speakers") or ()):
            name = _role_name(p["id"] == host, look, known, taken)
        name = name or f"character {p['id'][1:]}"
        taken.add(name)
        if name in known and fits_voice(known[name], meta if p["id"] == host else {}):
            look = no_puppets(known[name], script)
        plain = "مجری" if p["id"] == host else {"man": "مرد", "woman": "زن"}.get(short_of(look).removeprefix("the "), _KINDS_FA.get(short_of(look).removeprefix("the "), "شخصیت"))
        cast[p["id"]] = {"name": name, "alias": said_as if said_as and said_as != name else "", "alias_is_word": said_as in " ".join(lines), "plain": plain if name.startswith(("مجری", ROLE)) else name, "look": look, "home": str(p.get("home") or "").strip(" .").split(". ")[0], "short": short_of(look), "shots": []}
    if not cast:
        return None
    title = str(script.get("title") or meta.get("episode_title") or "").strip()
    _show_the_moment(pictures, lines, moment, title)
    for i in bad_pictures(pictures):                                        # آنچه بعد از سه بار پرسیدن هنوز کشیدنی نیست
        near = [pictures[j]["picture"] for j in (i - 1, i + 1) if 0 <= j < len(pictures)]
        if moment and _ID.search(moment) and not _NOT_A_PHOTO.search(moment) and all(alike(moment, x) < 0.6 for x in near):
            _give_moment(pictures[i], moment, [w for w in dict.fromkeys(_ID.findall(moment)) if w in cast], title)
        elif host in cast:
            pictures[i].update(picture=f"{host} looks into the camera and explains something to the viewer, one open hand raised", who=[host], size="waist", place="", persian="مجری رو به دوربین توضیح می‌دهد")
    sizes = []
    for i, p in enumerate(pictures[:len(shots)]):
        if i not in mine:
            continue
        _alone(p)
        s, who = shots[i], [w for w in p["who"] if w in cast]
        text = _ODD_PROP.sub("", str(p["picture"])).strip(" .")
        text = re.sub(r"\bsigns?\s+of\b", "visible", next((x for x in (_SIGNS_OF.sub("", text),) if len(x.split()) >= 5), text), flags=re.I)
        text, who = _also_seen(_feasible(text), who, cast, len(meta.get("speakers") or ()) > 1)
        if s.get("technique") in TALKING:
            who = [host] if host in cast and (not who or host in who) else (who[:1] or [next(iter(cast))])
            text, p["size"] = f"{who[0]} looks straight into the camera and talks to the viewer, both hands relaxed", "waist"
        if len(who) == 1 and re.search(r"\bglasses\b", text, re.I) and "glasses" not in cast[who[0]]["look"]:
            text = re.sub(r"\b(?:adjusts?|adjusting|takes? off|taking off|puts? on|putting on|pushes up)\s+(?:his|her|their)\s+(?:reading\s+)?(?:eye)?glasses\b", "nods slowly", text, flags=re.I)      # عینکی که در نماهای دیگر نیست
        text, place = _called(text, who, cast).rstrip(" .") + ".", _place({**p, "who": who}, cast)
        animal = bool(who) and any(not (_MALE.search(cast[w]["look"]) or _FEMALE.search(cast[w]["look"])) for w in who)
        text, size = _framed(text, place, p.get("size") if p.get("size") in _FRAME else "waist", len(who), sizes, animal)
        sizes.append(size)
        s["image_prompt"] = f"{text} {place}".strip()
        s["description"] = _caption(p, lines[i], cast, persian) or s.get("description") or ""
        s.pop("same_as_before", None)
        for w in who:
            cast[w]["shots"].append(i + 1)
    return [{"name": c["name"], "called": [], "short": c["short"], "look": c["look"], "shots": c["shots"]} for c in cast.values() if c["shots"]]


def settle_cast(storyboard: dict, people: list[dict], meta: dict) -> list[dict]:
    """ظاهرِ آدم‌ها را سرِ وصفِ نماهایشان می‌نویسد. خروجی: آن‌ها که باید برای قسمتِ بعد بمانند (در دو نما یا بیشتر، یا از پیش ثبت‌شده)."""
    from . import cast

    known = {p["name"]: p["look"] for p in people if p["name"] in (meta.get("known_looks") or {})}
    talk = {str(sh.get("speaker") or "").strip() for sc in storyboard.get("scenes", []) for sh in sc.get("shots", [])}      # کسی که حرف می‌زند صدای خودش را می‌خواهد، حتی با یک نما
    put = cast.apply(storyboard, people, known, least=1)
    return [c for c in put if len(c["shots"]) > 1 or c["name"] in known or c["name"] in talk or c["name"].startswith("مجری")]
