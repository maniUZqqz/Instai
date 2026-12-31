"""کارگردانِ هنری: بعد از استوری‌بورد، یک پرسشِ جدا از مدلِ متن می‌پرسد «آدم‌های این فیلم چه کسانی‌اند، خودِ موضوع در یک عکس چه شکلی است، و برای هر جمله دوربین چه می‌بیند؟».

چرا: استوری‌بوردِ بلند هم‌زمان جمله، فن، دوربین، مدت و وصفِ عکس می‌خواهد و مدلِ محلیِ ۱۲ میلیاردی در وصفِ عکس کم می‌آورد؛ هر بار یک خرابیِ تازه: «همان زن» که هرگز نشان داده نشده بود، تابلو، کتابِ
نوشته‌دار، دو نفر در نمای یک‌نفره، منظرهٔ بی‌ربط (۱۴۰۵/۱۰/۰۸، قسمتِ «خوابیدن با دهان باز»، شش بار). همان مدل وقتی فقط همین را بپرسیم، درست جواب می‌دهد: سنجیده روی هفت فیلم‌نامه از هفت موضوع، ۱۵ تا
۴۰ ثانیه برای هر فیلم، آدم‌ها در همهٔ نماها یکی.
چطور: اول یک تا سه آدم با یک ظاهر و یک جای ثابت (P1 تا P3)، بعد سه «لحظه» (خودِ موضوع، سه جورِ دیده‌شدنی)، بعد برای هر جمله یک عکسِ ساده. ``defects`` جواب را می‌سنجد و ایرادها با شمارهٔ عکس به مدل
برمی‌گردد؛ بهترین جواب نگه داشته می‌شود، و عکسی که باز هم فقط «آدمی که نگاه می‌کند» است جایش را به یکی از لحظه‌ها می‌دهد (``_show_the_subject``): در فیلمِ «خوابیدن با دهان باز» از نُه نما شش تا مردی بود که
فکر می‌کرد و خوابیده‌ای دیده نمی‌شد، چون لحظهٔ فیلم به نمایی افتاده بود که نمودار داشت (۱۴۰۵/۱۰/۰۸). سپس شناسه‌ها به «مرد» و «زن» برمی‌گردد، اندازهٔ قاب و جا افزوده می‌شود و ``cast.apply`` ظاهر را سرِ هر وصف می‌نویسد.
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

Step 1, "people": the one to three people of the WHOLE film. {who} Nobody else appears in the film. Only living beings that act are people: a plant, a thing, food or a place never gets an id. For each person write:
- id: P1, P2 or P3;
- {name_key}: the name the lines give this person, otherwise one or two {letters} words for the role;
- look: ONE English phrase that starts with "a man", "a woman", "a boy" or "a girl" ({beings}) and fixes this individual for the whole film: a concrete age, the face, the natural colour and length of the hair, for a man clean-shaven or the kind of beard, then every piece of clothing with its colour, down to the shoes. {people_rule};
- home: {home}.

Step 2, "moments": three English sentences. {moments}

Step 3, "pictures": exactly one entry for every line, in the same order:
- shot: the number of the line;
- means: what the line says, in plain English, at most 12 words;
- who: the ids of the people seen in this picture; nearly always exactly one; two only when the line itself is about two people together; empty only when a thing alone fills the picture;
- size: "wide", "waist" or "close"; never the same size three times in a row;
- place: empty when it is the home of the person; another real place only when the line itself needs it;
- picture: 12 to 30 English words. The person, called by the id, does ONE plain action that a single photograph can show. The hands hold or touch only a thing that the line speaks of; when there is no such thing the hands are free{caption_rule}.

How to choose the picture:
{voice}
- a line that names the subject of the film or asks about it: one of the moments of step 2, each of them only once. The three moments are all used in the film;
{advice}- a name in brackets before a line is the character who says it: this character is seen;
- a person who only stands, looks, thinks, nods, worries or rubs the chin tells the viewer nothing. {apart}he body and the hands of every person are busy with the thing the line speaks of;
- two pictures are never the same: another action, another thing in the hands;
- a picture of somebody in bed shows only this one person.

Never write in a picture: written words, signs, labels, book pages, screens, charts, icons, symbols, arrows, thought bubbles, {unreal}a picture inside a picture, a bare organ of the body, two moments at once, a comparison, a feeling without a visible action, a disgusting detail, or the look and the clothes again."""

#: فیلمی که چیزی را توضیح می‌دهد: مجری دارد و موضوع سرِ یک نفر می‌آید
FILM = dict(
    who="Usually these are the host, who speaks to the viewer, and the person to whom the subject of the film happens; add another person only when a line speaks of one.",
    beings="or with the animal, when the story is about an animal",
    moments="""Each is one photograph with a person of the film INSIDE the subject of the film, so that somebody who sees only this photograph can name the subject:
- the first: the subject itself happening, as clearly as possible;
- the second: the subject again, with another position of the body and another thing beside it;
- the third: what it makes this person do right afterwards.
For a film about snoring: "P2 lies asleep on his back in bed with his mouth wide open", "P2 sleeps on his side with his mouth open, one arm hanging out of the bed", "P2 sits on the edge of the bed in the morning and drinks a glass of water, one hand on his throat".""",
    voice="- a line in which the host greets, asks the viewer something at the end, or says goodbye: the host looks into the camera and makes one simple gesture. The host is seen only in such lines, in at most half of the pictures;",
    home="the ONE real place in which this person is seen through the film, with two ordinary things that stand there",
    advice="""- a line that asks for something to be done: a person of the film doing exactly this with the right thing in the hands;
- a line that names a cause, a sign, a danger, a result or a piece of advice: the person of step 2 living through exactly this, so that it can be seen: a blocked nose is a person holding a handkerchief at the nose, a visit to the doctor is this person sitting in front of a doctor's desk;
""",
    apart="Apart from the host in a greeting or a goodbye, t", unreal="floating, giant or imaginary things, ")
#: داستان: راوی فقط شنیده می‌شود. چرا: پایانِ یک انیمه مجریِ ناشناسی در آپارتمان بود و دیوی که راوی از آمدنش می‌گفت هیچ نمایی نداشت (۱۴۰۵/۱۰/۰۹)
TALE = dict(
    who="They are the hero of the story and whoever stands against the hero or beside the hero, also when that is a creature or a monster. The voice that tells the story is only heard: there is no host, no presenter and no narrator in any picture.",
    beings='or, for an animal or a creature, with what it is, for example "a gigantic demon made of black smoke with four glowing white eyes and long claws"',
    moments="""Each is one photograph of a turning point of the story, so that somebody who sees only these three photographs understands what happens:
- the first: the danger or the wish of the story appears;
- the second: the hero does the thing on which everything depends;
- the third: what has changed afterwards.
For a story about a lighthouse keeper in a storm: "P2 rises out of the black sea behind the lighthouse, water pouring from its shoulders", "P1 pushes the heavy iron lever of the lamp up with both hands", "P1 sits on the wet stairs at dawn, the lamp still burning above him".""",
    voice="""- a line of the voice shows the thing it tells, happening now: a creature that comes is seen coming, big in the picture; a light that stays on is seen shining on the wet street; a town is seen from above without anybody;
- a line that calls the hero by the name shows the hero in the middle of the danger, doing something;
- the last line, about what comes next: the hero in the place of the story noticing the next danger, or that danger alone. Nobody ever looks into the camera, greets or explains;""",
    home="the ONE place where the story happens, taken from the lines, with two things that stand there: exactly the same words for everybody, because they all meet in this place, for example \"a dark city street at night with one burning streetlight and wet asphalt\"",
    advice="""- a line that only hints at somebody (eyes in the dark, a shadow, a step) shows only this hint, for example "many pairs of glowing eyes open in the dark at the far end of the street", with who empty and without a new person;
""", apart="T", unreal="")
#: قالب‌هایی که داستان می‌گویند
TALES = frozenset(("anime_whatif",))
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
#: چیزی که جمله نامش را می‌آورد و با یک نگاه دیده می‌شود: در معنیِ جمله، در وصفِ عکس، کاری که نشانش می‌دهد، جا، شرحِ فارسی. چرا: «بهتر است با پزشک مشورت کنید» مردی شد که به دور خیره است (۱۴۰۵/۱۰/۰۸)
_NAMED_SIGHTS = (
    (re.compile(r"\b(?:doctors?|physicians?)\b", re.I), re.compile(r"\b(?:doctor|physician|clinic|stethoscope)", re.I), "sits in front of a doctor's desk while the doctor listens", "a doctor's office", "روبه‌روی پزشک نشسته است"),
    (re.compile(r"\bdentists?\b", re.I), re.compile(r"\bdent(?:ist|al)", re.I), "sits in a dentist's chair", "a dentist's office", "روی صندلیِ دندان‌پزشک نشسته است"),
    (re.compile(r"\b(?:pills?|medicines?|medications?)\b", re.I), re.compile(r"\b(?:pill|medicine|medication|tablet|capsule)", re.I), "looks at the medicine on the open palm", "", "به دارویی که در دستش است نگاه می‌کند"),
    (re.compile(r"\bdrink\w*\b[^.]{0,30}\bwater\b", re.I), re.compile(r"\bwater\b", re.I), "drinks a glass of water", "", "یک لیوان آب می‌نوشد"),
)
#: چشمک زدنِ مجری در صفحهٔ فارسی سبک به چشم می‌آید؛ لبخند همان پیام را دارد
_WINK = re.compile(r"\b(?:(gives?)|(giving))\s+(?:an?\s+)?(?:[a-z]+,?\s+){0,2}winks?\b|\b(?:(winks?)|(winking))\b", re.I)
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


_UNREAL = re.compile(r"\b(?:imaginary|floating|gigantic|giant|oversized)\b", re.I)
_TO_CAMERA = re.compile(r"\b(?:into|at|to|towards?|facing) the (?:camera|viewer|audience|lens)\b", re.I)


def bad_pictures(pictures: list[dict], tale: bool = False) -> dict[int, str]:
    """عکس‌هایی که نباید کشیده شوند: جایشان در فهرست ⇐ دلیل به انگلیسی (برای خودِ مدل). tale: داستان است؛ دیوِ غول‌پیکر عیب نیست، ولی نگاه به دوربین هست."""
    out = {}
    for i, p in enumerate(pictures):
        text = str(p.get("picture") or "")
        found = _NOT_A_PHOTO.search(_UNREAL.sub("", text) if tale else text)
        paper = _HAS_WRITING.search(text)
        if _PERSIAN.search(text) or len(text.split()) < 6:
            out[i] = "is not a full English sentence"
        elif tale and _TO_CAMERA.search(text):
            out[i] = "shows somebody who looks into the camera; in a story nobody knows about the camera, show what happens in the story instead"
        elif found:
            out[i] = f"asks for '{found.group(0)}', which a photograph of this film cannot show; show a person of the film in the situation of the line instead"
        elif paper and not _words(paper.group(0)) & _words(str(p.get("means") or "")) and not re.search(r"\b(?:writ|note|read|study|learn)\w*", str(p.get("means") or ""), re.I):
            out[i] = f"shows '{paper.group(0)}', a thing with writing on it that the line does not speak of; show a person of the film in the situation of the line instead"
    return out


_UNSEEN = "does not show what the line names"
_NOTHING = "shows only somebody who stands, looks or thinks"
_USE = "use these moments"


def unseen(p: dict) -> tuple | None:
    """ردیفِ ``_NAMED_SIGHTS`` که جمله از آن می‌گوید و عکس نشانش نمی‌دهد؛ نبود ⇐ None."""
    return next((row for row in _NAMED_SIGHTS if row[0].search(str(p.get("means") or "")) and not row[1].search(str(p.get("picture") or ""))), None)


def _show_named(data: dict) -> None:
    """آنچه جمله نامش را برده و مدل بعد از دو بار هم نکشیده، این‌جا نوشته می‌شود (درجا): همان آدمِ عکس (نه مجری، اگر کسِ دیگری هست) روبه‌روی پزشک می‌نشیند."""
    host, ids = host_of(data["pictures"]), [p["id"] for p in data["people"]]
    for p in data["pictures"]:
        row = unseen(p)
        who = next((w for w in [*(p.get("who") or []), *ids] if w != host), host)
        if row and who:
            p.update(picture=f"{who} {row[2]}", who=[who], place=row[3], size="waist")
            if "persian" in p:
                p["persian"] = f"{who} {row[4]}"


def _stems(text: str) -> frozenset:
    """ریشه‌های یک فهرستِ واژه، با همان بُرشِ ``_words``."""
    return frozenset(re.sub(r"(?:ing|ed|es|s)$", "", w) for w in text.split())


#: واژه‌هایی که با هم فقط «آدمی که نگاه می‌کند» می‌سازند: نگاه و حالت و ایستادن، تنِ خودش، دوربین و دیوار. وصفی که جز این‌ها چیزی ندارد خبری از جمله نمی‌دهد
_IDLE = _stems("""look looks looking gaze gazes gazing stare stares staring glance glances see sees watch watches nod nods nodding shake shakes shaking smile smiles smiling grin grins frown frowns frowning furrow furrows furrowed furrowing raise raises raised
raising tilt tilts tilting turn turns turning stand stands standing sit sits sitting seated lean leans leaning rest rests resting think thinks thinking ponder ponders pondering consider considers considering contemplate contemplating listen listens listening
appear appears appearing seem seems seeming show shows showing express expresses wear wears wearing have has having feel feels feeling rub rubs rubbing scratch scratches scratching stroke strokes stroking touch touches touching cross crosses crossed crossing
fold folds folded shrug shrugs gesture gestures gesturing wave waves waving point points pointing speak speaks speaking talk talks talking explain explains explaining understand understands understanding pause pauses realize realizes
place places placing cup cups tap taps tapping clasp clasps clasped
camera viewer lens distance ceiling wall window floor horizon space air something nothing anything someone chin head heads hand hands brow brows eyebrow eyebrows forehead face eye eyes arm arms chest finger fingers palm palms lip lips cheek cheeks temple shoulder shoulders
hip hips hair beard body side front upward upwards downward forward ahead away chair armchair sofa couch room corner smile thought thoughts question concern worry confusion curiosity doubt gesture expression understanding agreement approval interest surprise
thoughtful thoughtfully pensive pensively contemplative contemplatively worried worriedly concerned curious curiously calm calmly relaxed confident confidently warm warmly friendly gentle gently slow slowly serious seriously surprised relieved puzzled puzzledly
confused confusedly reassuring reassuringly knowing knowingly attentive attentively interested open opened both free direct directly straight deep deeply uncertain hopeful hopefully satisfied playful playfully quiet quietly subtle subtly faint faintly
wide widened wider bright brightly soft neutral determined focused intently intent kind kindly polite politely slightly lightly sincere sincerely encouraging encouragingly inviting invitingly welcoming towards back over above below down up out off
before after again still then there here this that these those very more most own who which when where between about around across""")


#: «open» هم حالتِ چشم است و هم کار؛ باز و بسته کردنِ چیزی کار است
_OPENS = re.compile(r"\b(?:open|clos|shut)(?:s|es|ing|ting)\s+(?!(?:(?:the|his|her|their|both)\s+){0,2}(?:eyes?|mouth|lips?|hands?|arms?|palms?|fingers?)\b)(?:up\s+)?(?:the|an?|his|her|their)\s", re.I)


def idle(p: dict) -> bool:
    """آیا این عکس فقط آدمی است که نگاه می‌کند، فکر می‌کند یا سر تکان می‌دهد؟ چیزی که خودِ جمله هم از آن می‌گوید («سر تکان بده»، «نفسِ عمیق») کارِ عکس است، نه بی‌کاری."""
    text = str(p.get("picture") or "")
    if (not _ID.search(text) and not p.get("who")) or _OPENS.search(text):
        return False
    left = {w for w in _words(_ID.sub(" ", text)) if w not in _IDLE and not re.fullmatch(r"p[1-3]", w)}
    left -= _words(str(p.get("place") or ""))
    told = {w for w in _words(str(p.get("means") or "")) & _words(text) if w not in ("look", "see", "think", "understand", "know", "consider", "question", "show", "feel", "about", "more", "when", "have", "this", "that")}
    return not left and not told


def _of_the_subject(p: dict, moments: list[str]) -> bool:
    """آیا این عکس یکی از لحظه‌های خودِ موضوع است؟"""
    return any(alike(m, str(p.get("picture") or "")) >= 0.45 for m in moments)


def _greets(pictures: list[dict], i: int, host: str) -> bool:
    """سلام و خداحافظیِ مجری: نمای اول و آخر، وقتی مجری تنهاست."""
    return i in (0, len(pictures) - 1) and (pictures[i].get("who") or []) in ([host], [])


def moments_of(data: dict) -> list[str]:
    """لحظه‌های کشیدنیِ جوابِ مدل: انگلیسی، با شناسهٔ آدم، بی تابلو و نمودار، و بی کسی که فقط نگاه می‌کند. جوابِ شکلِ قدیم یک لحظه دارد."""
    said = [str(m or "").strip(" .") for m in data.get("moments") or [data.get("moment")]]
    known = {str(p.get("id")) for p in data.get("people") or []}
    return [m for n, m in enumerate(said) if m and _ID.search(m) and set(_ID.findall(m)) <= known and not _PERSIAN.search(m) and not _NOT_A_PHOTO.search(m) and not idle({"picture": m, "who": ["P1"]}) and all(alike(m, x) < 0.72 for x in said[:n])]


def defects(pictures: list[dict], people: list[dict], moments: list[str] = (), talk: bool = False, tale: bool = False) -> list[str]:
    """ایرادهای جوابِ مدل، جمله به جمله و با شمارهٔ عکس (به انگلیسی، چون به خودِ مدل برمی‌گردد). خالی یعنی پذیرفته. talk: گفت‌وگوی دو شخصیت است و نگاهِ دو نفر به هم خودش ماجراست. tale: داستان است و مجری ندارد."""
    known = {str(p.get("id")) for p in people}
    nouns = {str(p.get("id")): short_of(str(p.get("look") or "")).removeprefix("the ") for p in people}
    out = [f"picture {pictures[i].get('shot') or i + 1} {why}" for i, why in bad_pictures(pictures, tale).items()]
    for i, p in enumerate(pictures):
        n, text = p.get("shot") or i + 1, str(p.get("picture") or "")
        odd = _ODD_PROP.search(text)
        if odd and not _words(odd.group(0)) & _words(str(p.get("means") or "")) - {"hold"}:
            out.append(f"in picture {n} the hands hold something the line does not speak of ('{odd.group(0).strip(' ,')}'); leave the hands free")
        missed = unseen(p)
        if missed:
            out.append(f"picture {n} {_UNSEEN}; show this person who {missed[2]}")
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
    host = "" if tale else host_of(pictures)
    if len(pictures) >= 4 and not talk:
        empty = [i for i, p in enumerate(pictures) if not _greets(pictures, i, host) and idle(p)]
        out += [f"picture {pictures[i].get('shot') or i + 1} {_NOTHING}; put this person in the middle of what the line says, with the body and the hands busy" for i in empty]
        seen = sum(_of_the_subject(p, moments) for p in pictures)
        if len(moments) > 1 and seen < 2:
            out.append(f"the subject of the film is seen in only {seen} of {len(pictures)} pictures; {_USE} in the lines that speak of it: " + "; ".join(moments))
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
    return {"type": "object", "required": ["people", "moments", "pictures"], "properties": {
        "people": schemas._arr({"type": "object", "required": ["id", name_key, "look", "home"], "properties": {"id": who, name_key: schemas._s(), "look": schemas._s(), "home": schemas._s()}}, minItems=1, maxItems=3),
        "moments": schemas._arr(schemas._s(), minItems=3, maxItems=3),
        "pictures": schemas._arr({"type": "object", "required": ["shot", "means", "who", "size", "place", "picture", *caption], "properties": {
            "shot": {"type": "integer"}, "means": text, "who": schemas._arr(who, maxItems=2), "size": {"type": "string", "enum": ["wide", "waist", "close"]}, "place": text, "picture": schemas._s(), **caption}},
            minItems=count, maxItems=count)}}


def _no_wink(p: dict) -> None:
    """در صفحهٔ فارسی چشمک لبخند می‌شود (درجا)، هم در وصفِ عکس هم در شرحِ فارسی‌اش."""
    if "persian" not in p or not (_WINK.search(str(p.get("picture") or "")) or "چشمک" in str(p.get("persian") or "")):
        return
    text = _WINK.sub(lambda m: "smiles warmly" if m[1] or m[3] else "smiling warmly", str(p.get("picture") or ""), count=1)
    p["picture"] = re.sub(r"(smil(?:es|ing) warmly)\s+(?:playfully\s+)?(?:to|toward|towards)\s+the\s+(camera|viewer)", r"\1 at the \2", text)
    p["persian"] = re.sub(r"چشمک(?:ی)?\s+می[\u200c ]?زند", "لبخند می‌زند", re.sub(r"\s*(?:و\s+)?با (?:شیطنت|شوخی|لبخند)(?=\s)", "", str(p.get("persian") or ""))).strip()


#: خط‌های سرعت و برقِ ضربه را موتورِ اکشن می‌کشد؛ مدل از وصفِ سبک در هر عکسی می‌نوشتشان، و «Speed» را نامِ کسی می‌گرفتیم («The demon lines surround it»)
_DRAWN_LINES = re.compile(r"(?:(?<=[.!?])\s*|^)[^.!?]*\b(?:speed|motion|action)[- ]lines?\b[^.!?]*[.!?]?", re.I)


def _tidy(data: dict) -> dict:
    """جوابِ خام، پیش از وارسی: آدمِ تکراری می‌رود، و «چه کسی» از خودِ وصف کامل می‌شود (مدل گاهی P2 را در متن می‌نویسد و در who نه)."""
    seen, people = set(), []
    for p in data.get("people") or []:
        if isinstance(p, dict) and p.get("id") not in seen:
            seen.add(p.get("id"))
            people.append(p)
    data["people"] = people
    for p in (p for p in data.get("pictures") or [] if isinstance(p, dict)):
        p["picture"] = _DRAWN_LINES.sub("", str(p.get("picture") or "")).strip() or str(p.get("picture") or "")
    names = _names([p for p in data.get("pictures") or [] if isinstance(p, dict)], people)
    for i, p in enumerate(data.get("pictures") or []):
        if isinstance(p, dict):
            for name, pid in names.items():                                   # «Pashmak sits …» ⇐ «P1 sits …»
                p["picture"] = re.sub(rf"\b{name}\b", pid, str(p.get("picture") or ""))
            p["picture"] = re.sub(r"\bcartoon(?:ish)?\s+(?=[a-z])", "", str(p.get("picture") or ""), flags=re.I)      # «a cartoon sun»؛ سبک جدا گفته می‌شود
            said = list(dict.fromkeys([*_ID.findall(str(p.get("picture") or "")), *(w for w in p.get("who") or [] if isinstance(w, str))]))
            p["who"] = [w for w in said if w in seen][:2]
            p.setdefault("place", "")
            _no_wink(p)
    return data


_TITLES = r"(?:آقای?|خانوم|خانم|دکتر|استاد|عمو|خاله|دایی|عمه|ننه|بابا|مامان|مادربزرگ|پدربزرگ|حاج|سید|شاهزاده|پادشاه|ملکه)"


_HE = re.compile(r"^(?:آقای?|عمو|دایی|بابا|پدر|پدربزرگ|پسر|پادشاه)(?:\s|$)")
_SHE = re.compile(r"^(?:خانوم|خانم|خاله|عمه|ننه|مامان|مادر|مادربزرگ|دختر|ملکه)(?:\s|$)")


def misnamed(name: str, look: str) -> bool:
    """آیا لقبِ این نام با ظاهرش نمی‌خواند؟ مدل «آقا مرتضی» را زن کشید؛ لقبی که زن و مرد ندارد («دکتر») یا ظاهرِ نامعلوم ⇐ خیر."""
    male, female = bool(_MALE.search(look) or _BEARD.search(look)), bool(_FEMALE.search(look))
    return male != female and bool((_SHE if male else _HE).search(name.strip()))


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
    own = str(meta.get("host_name") or "")                                  # گویندهٔ نام‌دار نامِ خودش را در جمله‌ها نمی‌گوید؛ «نگار» بی این خط با چهرهٔ تازه کشیده شد
    named = [n for n in people if n and (n == own or re.search(rf"(?<!\w){re.escape(n)}(?!\w)", said) and real_name(n, lines, meta.get("speakers") or ()))]
    named.sort(key=lambda n: n != own)
    hosts = [n for n in known if n not in named and n.startswith("مجری") and fits_voice(known[n], meta)]
    roles = [n for n in known if n.startswith(ROLE)]
    return {n: people[n] for n in [*named, *hosts[:1], *roles[:2]][:3]}


def _own_look(name: str, meta: dict) -> str:
    """ظاهری که صاحبِ صفحه خودش برای این شخصیت به انگلیسی نوشته و هنوز در فیلمی نیامده؛ وصفِ فارسی یا خیلی کوتاه ⇐ خالی (مدل آن را ترجمه می‌کند)."""
    text = clean_look(str((meta.get("page_people") or {}).get(name) or ""))
    return text if short_of(text) != "the character" else ""


def fits_voice(look: str, meta: dict) -> bool:
    """آیا این ظاهر با صدای راوی هم‌جنس است؟ صدا معلوم نیست ⇐ بله."""
    voice = meta.get("narrator_gender")
    male, female = bool(_MALE.search(look) or _BEARD.search(look)), bool(_FEMALE.search(look))
    return male == female or voice not in ("male", "female") or (voice == "male") == male


def _question(meta: dict, lines: list[str], first: int, fixed: list[dict], name_key: str) -> str:
    """متنِ پرسش برای نماهای ``first`` به بعد. fixed: آدم‌های تکهٔ پیشِ همین فیلم. جمله‌ای که روی نمودار گفته می‌شود شماره نمی‌گیرد و فقط برای فهمیدنِ داستان می‌آید (``meta["asides"]``)."""
    script = meta.get("script") or {}
    about = str(script.get("title") or meta.get("episode_title") or "").strip()
    out = [f"Subject of the film: {about}"] if about else []
    if meta.get("visual_style"):
        out.append(f"Look of the pictures: {meta['visual_style']}")
    host, tale = str(meta.get("host_name") or ""), meta.get("format") in TALES
    if tale:
        out.append("This film is a story; the voice that tells it is never seen.")
    elif host:
        out.append(f"The host of the film is called {host}.")
    elif meta.get("narrator_gender") in ("male", "female"):
        out.append(f"The host speaks with a {'man' if meta['narrator_gender'] == 'male' else 'woman'}'s voice, so the host is a {'man' if meta['narrator_gender'] == 'male' else 'woman'}.")
    if fixed:
        out.append("The people of this film are already fixed, repeat them: " + "; ".join(f"{p['id']} = {p[name_key]}: {p['look']}; home: {p['home']}" for p in fixed))
    else:
        regular = _regulars(meta, meta.get("said") or lines)
        if regular:
            out.append("People this page already has; use the ones that fit, with exactly this name and this look (in English): " + "; ".join(f"{n} = {look}" for n, look in regular.items()))
    asides = meta.get("asides") or {}
    return "\n".join([*out, "Lines:", *(f"{asides.get((first + n - 1, 'before'), '')}{n}. {line}{asides.get((first + n - 1, 'after'), '')}" for n, line in enumerate(lines[first:first + CHUNK], 1))])


def _fought(meta: dict) -> bool:
    """آیا این فیلم نمای نبردِ جدا دارد؟"""
    return any("(a fight is on the screen" in str(note) for note in (meta.get("asides") or {}).values())


def _again(p: dict) -> bool:
    """آیا این عکس دوباره همان نبرد را نشان می‌دهد؟"""
    from . import fights

    return fights.is_fight(str(p.get("picture") or ""))


def _ask(meta: dict, lines: list[str], first: int, fixed: list[dict], provider) -> dict | None:
    """یک تکه از فیلم را می‌پرسد. خروجی: جوابی که ایرادش از همه کمتر است، یا None."""
    persian, tale = (meta.get("language") or "fa").startswith("fa"), meta.get("format") in TALES
    name_key = "persian_name" if persian else "name"
    count, best = len(lines[first:first + CHUNK]), []

    def judge(data: dict) -> list[str]:
        """ایرادهای این جواب؛ هر جواب با شمارِ ایرادش کنار گذاشته می‌شود تا بهترین بماند."""
        wrong = defects(data["pictures"], data["people"], moments_of(data), len(meta.get("speakers") or ()) > 1, tale)
        wrong += [f"{p['id']} is called {p.get(name_key)}, but the look describes somebody of the other sex; if the voice says this name about itself, it is the name of the host" for p in data["people"] if misnamed(str(p.get(name_key) or ""), str(p.get("look") or ""))]
        if fought:
            wrong += [f"picture {p.get('shot') or i + 1} shows the fight again, but the fight is already on the screen in its own shots; show only what this line tells" for i, p in enumerate(data["pictures"]) if _again(p)]
        if tale and not one_place(data["people"], data["pictures"]):                # دو خانهٔ نایکسان که یکی‌شان به عکس‌ها می‌خورد را خودِ برنامه یکی می‌کند
            wrong.append("the story happens in one place; write exactly the same home for everybody, the place the lines tell of")
        best.append((len(wrong), len(best), data))
        empty, mended = sum(_NOTHING in w for w in wrong), sum(_UNSEEN in w or _USE in w for w in wrong)
        return [] if len(best) > 1 and empty < 3 and len(wrong) - empty - mended < 2 else wrong      # یک ایرادِ مانده، چیزِ نشان‌داده‌نشده و دو عکسِ بی‌کار را خودِ برنامه درست می‌کند؛ هر پرسش نیم دقیقه است

    fought = tale and _fought(meta)
    system = SYSTEM.format(frame=meta.get("frame") or "vertical 9:16", name_key=name_key, letters="Persian" if persian else "short", people_rule=IRANIAN if persian else ANYWHERE, caption_rule=CAPTION if persian else "", **(TALE if tale else FILM))
    try:
        call_json("director", _schema(count, name_key), system=system, user=_question(meta, lines, first, fixed, name_key), meta={**meta, "director_shots": count}, provider=provider,
                  max_tokens=900 + 220 * count, max_attempts=3, temperature=0.4, transform=_tidy, semantic=judge)
    except AgentError as e:
        if not best:
            log.warning("the art director did not answer: %s", e)
            return None
    data = min(best)[2]
    _show_named(data)
    for p in data["people"]:
        p["name"] = str(p.pop(name_key, "") or "").strip()
    return data


# ------------------------------------------------------------------ از جواب تا وصفِ عکس

_ANIMAL = re.compile(r"\b(cat|kitten|dog|puppy|sparrow|bird|rabbit|fox|bear|lion|tiger|mouse|horse|cow|sheep|goat|fish|duck|hen|rooster|chicken|turtle|elephant|monkey|parrot|pigeon|owl|wolf|bee|butterfly|ant|snake|frog|camel|donkey|deer|robot|fairy|dragon|demon|monster|ghost|golem|beast|spirit|creature)\b", re.I)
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
_NOT_NAMES = frozenset("The Close Wide Waist Two One Three Persian Iranian His Her Its With While Both Then After Before Outdoors Inside Outside Sunlight Morning Evening Near Very From Under Over There This That These Those Some Several Action Speed Motion Debris Dust Smoke Sparks Shockwave Shockwaves Impact Energy Light Lightning Fire Flames Rain Wind Rubble Glass Shards".split())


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


_NOWHERE = re.compile(r"^(?:empty|none|n/?a|unknown|nowhere|anywhere|-*)$", re.I)


def one_place(people: list[dict], pictures: list[dict]) -> str:
    """جای داستان: همه در همان یک جا دیده می‌شوند. از میانِ «خانه» هایی که مدل نوشته، همانی که عکس‌ها از آن می‌گویند؛ هیچ‌کدام نخواند ⇒ خالی (جایی گفته نمی‌شود).

    چرا: قصه در خیابانِ شب می‌گذشت، ولی قهرمان وسطِ نبرد در «آپارتمان با فرش» بود و چشم‌های تهِ خیابان در «برجِ سنگی» (قسمتِ «آخرین چراغ»، ۱۴۰۵/۱۰/۰۹)."""
    homes = [h for h in (str(p.get("home") or "").strip(" .").split(". ")[0] for p in people) if not _NOWHERE.match(h)]
    seen = [_words(str(p.get("picture") or "")) for p in pictures]
    score = {h: sum(len(_words(h) & w) for w in seen) for h in homes}
    best = max(homes, key=lambda h: score[h], default="")
    return best if best and (score[best] >= 2 or len(set(homes)) == 1) else ""


#: دو نفر که از دور حرف می‌زنند هر کدام جای خودشان می‌مانند
_FROM_AFAR = re.compile(r"تلفن|گوشی|تماس|زنگ (?:می|بز|زد)|ویدیو ?کال|\b(?:phone|video) ?call", re.I)
#: «خانه»‌ای که خودش چیزِ کوچکی در یک جاست (گلدانِ گل، قفسِ پرنده)
_HOLDER = re.compile(r"\b(?:pot|vase|bowl|cage|box|basket|tank|aquarium|jar|shelf|nest)\b", re.I)


def meet(cast: dict[str, dict], pictures: list[dict], lines: list[str]) -> str:
    """گفت‌وگوی چند شخصیت در یک جا می‌گذرد: «خانه»ی آدمی که بیشتر از همه دیده می‌شود خانهٔ آدم‌های دیگر هم می‌شود (درجا) و گلدان و قفس هم همان‌جاست.
    خروجی: آن جا، یا خالی وقتی چیزی عوض نشد (یک آدم، یا حرف زدن از پشتِ تلفن).

    چرا: «خانم سارا» وسطِ گفت‌وگوی انباریِ باغ داد می‌زد «گل‌ناز پژمرده شد!» و خودش در آشپزخانه بود (قسمتِ «گل رز»، ۱۴۰۵/۱۰/۱۰)."""
    human = [w for w, c in cast.items() if c.get("home") and not _NOWHERE.match(c["home"]) and (_MALE.search(c["look"]) or _FEMALE.search(c["look"]))]
    if not human or len(cast) < 2 or _FROM_AFAR.search(" ".join(lines)):
        return ""
    stage = cast[max(human, key=lambda w: sum(w in (p.get("who") or []) for p in pictures))]["home"]
    old = [_words(cast[w]["home"]) for w in human if cast[w]["home"] != stage]
    for p in pictures:                                                     # جایی که مدل در خودِ عکس نوشته و همان خانهٔ کنارگذاشته است
        if any(_words(str(p.get("place") or "")) and _words(str(p["place"])) <= h for h in old):
            p["place"] = ""
    for w, c in cast.items():
        if w in human:
            c["home"] = stage
        elif _HOLDER.search(c.get("home") or "") and not _INSIDE.search(c["home"]):
            c["home"] = f"{c['home']} in {stage.split(' with ')[0]}"
    return stage


def his_or_her(text: str, who: list[str], cast: dict[str, dict]) -> str:
    """ضمیرِ عکسِ یک‌نفره با خودِ همان آدم می‌خواند: «The man … a warm smile on her face» نیمی مرد و نیمی زن کشیده می‌شود. دو نفر در عکس ⇒ دست نمی‌خورد."""
    look = cast[who[0]]["look"] if len(who) == 1 else ""
    man, woman = bool(_MALE.search(look)), bool(_FEMALE.search(look))
    if man == woman:
        return text
    swap = {"her": "his", "hers": "his", "she": "he", "herself": "himself"} if man else {"his": "her", "he": "she", "him": "her", "himself": "herself"}
    return re.sub(r"\b(" + "|".join(sorted(swap, key=len, reverse=True)) + r")\b", lambda m: swap[m[1].lower()].capitalize() if m[1][0].isupper() else swap[m[1].lower()], text, flags=re.I)


def _place(p: dict, people: dict[str, dict]) -> str:
    """جملهٔ جا: خانهٔ آدمِ عکس، مگر جمله جای دیگری بخواهد. «balcony» وقتی خانه‌اش بالکن است همان خانه است، تا اتاق در همهٔ نماها یکی بماند."""
    home = next((people[w]["home"] for w in p.get("who") or [] if w in people), "")
    said = re.sub(r"\bP[1-3](?:['’]s)?\s*", "", str(p.get("place") or "")).strip(" .,")
    said = re.sub(r"^(?:(?:in|on|at|inside)\s+)?(?:the\s+same\s+)?", "", said, flags=re.I)
    said = "" if _NOWHERE.match(said) else said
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
    said = said if re.match(r"(?:an?|the|his|her|their)\s", said, re.I) else f"{'an' if said[:1].lower() in 'aeiou' else 'a'} {said}"
    return f"{'On' if _ON.search(said.split(' with ')[0]) else 'In'} {said[0].lower()}{said[1:]}."


_FRAME = {"wide": "Wide shot. ", "waist": "Waist-up shot. ", "close": "Close-up, head and shoulders. "}
#: جانور کمر و شانه ندارد و «تمام‌قدِ آدم» یک آدم کنارش می‌کشد
_FRAME_ANIMAL = {"wide": "A wide view. ", "waist": "A near view at eye level. ", "close": "A very near view at eye level. "}
#: کاری که چیزی در دست دارد: قابِ سر و شانه آن را نشان نمی‌دهد
_WITH_THING = re.compile(r"\b(?:spray|wip|wash|clean|dig|plant|feed|stir|knead|typ|sew|paint|fix|repair|tie|mix|measur|fill|squeez|peel|press|pull|push|lift|put|plac|tak|examin|pet|us)(?:e?s|ing)\b|\bwith (?:his|her|both) (?:\w+ )?(?:hands?|fingers?|fingertips|thumb)|"
                         r"\b(?:looks?|looking|peers?|gaz\w+|star\w+|smil\w+) (?:\w+ly )?(?:at|into|over) (?!(?:the )?(?:camera|viewer|lens|distance|ceiling)\b)|\bwatch(?:es|ing) (?!(?:the )?(?:camera|viewer|lens)\b)", re.I)


#: آنچه فقط در چهره دیده می‌شود؛ در نیم‌تنه همهٔ این‌ها «مردی ایستاده» بود و چهار نما پشتِ هم یک‌شکل می‌شد (فیلمِ آزمایشیِ ۱۴۰۵/۱۰/۰۸)
_IN_THE_FACE = re.compile(r"\b(?:look(?:s|ing)?|star(?:es|ing)|gaz(?:es|ing)|smil(?:es|ing)|grin(?:s|ning)|frown(?:s|ing)|nod(?:s|ding)|wink(?:s|ing)|blink(?:s|ing)|breath(?:es|ing)|yawn(?:s|ing)|listen(?:s|ing)|think(?:s|ing)|laugh(?:s|ing)|cr(?:ies|ying)|sigh(?:s|ing)|"
                          r"worr(?:ied|ies)|surprised|relieved|concerned|puzzled|thoughtful(?:ly)?|open mouth|eyes (?:closed|wide))\b", re.I)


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
    elif size == "waist" and count == 1 and not hands and before[-1:] != ["close"] and _IN_THE_FACE.search(text):
        size = "close"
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


def _show_the_subject(pictures: list[dict], lines: list[str], moments: list[str], title: str) -> None:
    """لحظه‌هایی که هنوز در فیلم نیستند به عکس‌های بی‌کار داده می‌شود، و اگر خودِ موضوع باز هم کمتر از دو بار دیده می‌شود، به جمله‌ای که از موضوع می‌گوید (درجا).

    جمله‌هایی که نامِ موضوع را دارند اول‌اند؛ لحظه‌ها به همان ترتیبِ خودشان می‌آیند («بعدش چه می‌شود» پیش از «خودِ ماجرا» نیست)؛ دو عکسِ یک‌شکل کنارِ هم نمی‌نشیند؛ سلام، خداحافظی و پزشک دست نمی‌خورد."""
    if len(pictures) < 4 or not moments:
        return
    host, words = host_of(pictures), _title_words(title)
    names = lambda i: bool(words) and len(words & _title_words(lines[i])) >= 0.6 * len(words)      # noqa: E731
    free = [i for i in range(len(pictures)) if not _greets(pictures, i, host) and not any(row[0].search(str(pictures[i].get("means") or "")) and row[1].search(str(pictures[i].get("picture") or "")) for row in _NAMED_SIGHTS)]
    seen = sum(_of_the_subject(p, moments) for p in pictures)
    left = [m for m in moments if not any(alike(m, str(p.get("picture") or "")) >= 0.45 for p in pictures)]
    wanted = sorted((i for i in free if idle(pictures[i])), key=lambda i: (not names(i), i))
    if seen + len(wanted) < 2:
        wanted += sorted((i for i in free if names(i) and i not in wanted and not _of_the_subject(pictures[i], moments)), key=lambda i: (pictures[i].get("who") != [host], i))[:2 - seen - len(wanted)]
    for i in sorted(wanted[:len(left)]):
        near = [str(pictures[j].get("picture") or "") for j in (i - 1, i + 1) if 0 <= j < len(pictures)]
        fit = next((m for m in left if all(alike(m, x) < 0.6 for x in near)), None)
        if fit:
            left.remove(fit)
            _give_moment(pictures[i], fit, list(dict.fromkeys(_ID.findall(fit))), title)


def direct(storyboard: dict, meta: dict, provider=None) -> list[dict] | None:
    """وصفِ عکسِ نماها را (درجا) از نو می‌نویسد. خروجی: آدم‌های فیلم به همان شکلی که ``cast.apply`` می‌خواهد (name، called، short، look، shots)، یا None وقتی این فیلم کارِ او نیست یا مدل جواب نداد."""
    from . import fights, moves

    shots = [sh for sc in storyboard.get("scenes", []) for sh in sc.get("shots", [])]
    fight = {i for i, s in enumerate(shots) if s.get("technique") == "action" or ("action" in (meta.get("allowed_techniques") or []) and fights.is_fight(s.get("image_prompt") or ""))}      # وصفِ نبرد همان که هست می‌ماند
    mine = [i for i, s in enumerate(shots) if s.get("technique") != "motion_graphics" and i not in fight]
    if len(mine) < 2 or meta.get("format") == "mini_series_channel" or re.search(r"\bstick[- ]?(?:figures?|man|men)\b", str(meta.get("visual_style") or ""), re.I):
        return None
    if any(moves.guide_for(shots[i].get("image_prompt") or "") for i in mine):
        return None
    speakers = list(dict.fromkeys(str(s.get("speaker") or "").strip() for s in shots if str(s.get("narration") or "").strip()))
    named = [n for n in speakers if n.lower() not in GENERIC]
    meta = {**meta, "speakers": named}
    if len(speakers) == 1 and named and meta.get("format") not in TALES:                                        # همهٔ فیلم را یک نفرِ نام‌دار می‌گوید: مجری اوست
        meta["host_name"] = named[0]
    every, asides, waiting = [], {}, ""
    for i, s in enumerate(shots):
        said, speaker = str(s.get("narration") or "").strip(), str(s.get("speaker") or "").strip()
        every.append((f"[{speaker}] " if len(speakers) > 1 and speaker in named else "") + said if said else f"(nobody speaks) {str(s.get('description') or '').strip()[:160]}")
        if i not in mine:                                                  # نمودار عکس نمی‌خواهد؛ عکسی که برایش نوشته می‌شد دور ریخته می‌شد و «لحظهٔ فیلم» با آن می‌رفت
            note = f"({'a fight' if i in fight else 'a drawn graphic'} is on the screen while the voice says: {every[-1]})"
            before = sum(k < i for k in mine)
            if before:
                asides[before - 1, "after"] = asides.get((before - 1, "after"), "") + f"\n   {note}"
            else:
                waiting += f"{note}\n"
    if waiting:
        asides[0, "before"] = waiting
    lines = [every[i] for i in mine]
    meta.update(said=every, asides=asides)
    people, pictures, moments = [], [], []
    for first in range(0, len(lines), CHUNK):
        got = _ask(meta, lines, first, [{**p, "persian_name": p["name"]} for p in people], provider)
        if got is None:
            return None
        if not people:
            people = got["people"]
        moments += [m for m in moments_of(got) if all(alike(m, x) < 0.72 for x in moments)]
        pictures += got["pictures"]
    done = _write([shots[i] for i in mine], mine, lines, people, pictures, moments, meta)
    if done and meta.get("format") in TALES:
        _fights_there({i + 1: shots[i] for i in sorted(fight)}, people, str(people[0].get("home") or ""), done)
    return done


#: لقبِ حریف که با حرفِ بزرگ می‌آید («Shadow Demon») نامِ قهرمان نیست
_CREATURE = re.compile(r"(?:shadow|dark|black|white|great|king|queen|lord|evil|giant|enemy|villain|rival|warrior|knight|d[ie]e?v)", re.I)
#: گوشهٔ بی‌ربطی که مدل کنارِ نبرد می‌نویسد («near a fountain with a single, wilting rose»)
_BESIDE = re.compile(r",?\s*\b(?:near|beside|next to|illuminating)\s+(?:an?|the)\s+[^.;]*?(?=[.;]|$)", re.I)


def _fights_there(shots: dict[int, dict], people: list[dict], stage: str, cast: list[dict]) -> None:
    """نماهای نبردِ داستان (درجا) در همان جای داستان‌اند و هر که می‌جنگد همان آدمِ نماهای دیگر است. shots: شمارهٔ نما ⇐ نما. cast: آدم‌های فیلم؛ شمارهٔ این نماها به هر کدام که در نبرد است اضافه می‌شود.

    نامی که مدلِ عکس نمی‌شناسد («Kaave») به «the man» برمی‌گردد؛ نامِ ناشناس نامِ قهرمان است، یعنی نخستین آدم."""
    from . import fights

    short = {p["id"]: short_of(str(p.get("look") or "")) for p in people}
    for n, s in shots.items():
        text = _BESIDE.sub("", str(s.get("image_prompt") or "")).strip(" ,.")
        names = _names([{"picture": text, "who": [people[0]["id"]]}], people)
        names.update({w: people[0]["id"] for w in re.findall(r"(?:^|[.!?]\s+)([A-Z][a-z]{2,})(?=\s+[a-z]+ing\b)", text) if w not in names and w not in _NOT_NAMES and not re.search(r"(?:ing|ed|s)$", w)})
        text = re.sub(r"\bD(?:iv|eev|ev)\b", "the demon", text)                      # «دیو» که مدل به لاتین نوشته
        for name, pid in names.items():
            if not (_ANIMAL.fullmatch(name) or _CREATURE.fullmatch(name)):
                text = re.sub(rf"\b{name}\b", short.get(pid) or name, text)
        text = text[:1].upper() + text[1:]
        s["image_prompt"] = f"{text}. The place is {stage}." if stage and not fights.place(text) else f"{text}."
        for c in cast:
            if re.search(rf"\b{re.escape(c['short'].removeprefix('the '))}\b", text, re.I):
                c["shots"] = sorted({*c["shots"], n})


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


def _write(shots: list[dict], mine: list[int], lines: list[str], people: list[dict], pictures: list[dict], moments: list[str], meta: dict) -> list[dict] | None:
    """جوابِ سنجیده را در نماها می‌نویسد (درجا) و فهرستِ آدم‌ها را می‌سازد. shots، lines و pictures هم‌ردیف‌اند (بی نمودارها)؛ mine: جای هر کدام در کلِ فیلم."""
    from .storyboard_builder import no_puppets

    from instai.production import framing

    persian = (meta.get("language") or "fa").startswith("fa")
    known, script = meta.get("known_looks") or {}, meta.get("script") or {}
    tale = meta.get("format") in TALES
    host, cast, taken = "" if tale else host_of(pictures), {}, set()
    for p in people:
        name = said_as = p["name"][:60]
        look = dressed(str(p.get("look") or ""), persian)
        if not look:
            continue
        if p["id"] == host and meta.get("host_name"):
            name = str(meta["host_name"])[:60]
        elif persian and (misnamed(name, look) or not real_name(name, meta.get("said") or lines, meta.get("speakers") or ())):
            name = _role_name(p["id"] == host, look, known, taken)
        name = name or f"character {p['id'][1:]}"
        taken.add(name)
        if name in known and fits_voice(known[name], meta if p["id"] == host and name != meta.get("host_name") else {}):
            look = no_puppets(known[name], script)
        elif name not in known and _own_look(name, meta):
            look = no_puppets(_own_look(name, meta), script)
        plain = "مجری" if p["id"] == host else {"man": "مرد", "woman": "زن"}.get(short_of(look).removeprefix("the "), _KINDS_FA.get(short_of(look).removeprefix("the "), "شخصیت"))
        cast[p["id"]] = {"name": name, "alias": said_as if said_as and said_as != name else "", "alias_is_word": said_as in " ".join(meta.get("said") or lines), "plain": plain if name.startswith(("مجری", ROLE)) else name, "look": look, "home": str(p.get("home") or "").strip(" .").split(". ")[0], "short": short_of(look), "shots": []}
    if not cast:
        return None
    if tale:
        stage = one_place(people, pictures)
        for c in cast.values():
            c["home"] = stage
        for p in people:                                                   # نماهای نبرد هم همان‌جا کشیده می‌شوند (``_fights_there``)
            p["home"] = stage
        if _fought(meta):                                                  # جملهٔ بعد از نبرد نتیجه‌اش را نشان می‌دهد، نه یک مشتِ دیگر
            for p in pictures:
                calm = [m for m in moments if not _again({"picture": m}) and all(alike(m, q["picture"]) < 0.6 for q in pictures)] if _again(p) else []
                after = moments[-1] if moments and moments[-1] in calm else next(iter(calm), "")      # «آنچه بعد عوض شده»
                if after:
                    _give_moment(p, after, [w for w in dict.fromkeys(_ID.findall(after)) if w in cast], "")
    elif len(meta.get("speakers") or ()) > 1:
        meet(cast, pictures, meta.get("said") or lines)
    title = str(script.get("title") or meta.get("episode_title") or "").strip()
    if len(meta.get("speakers") or ()) < 2 and not tale:                                 # در گفت‌وگوی دو شخصیت، نگاه و لبخند خودش ماجراست
        _show_the_subject(pictures, lines, moments, title)
    for i in bad_pictures(pictures, tale):                                        # آنچه بعد از سه بار پرسیدن هنوز کشیدنی نیست
        near = [pictures[j]["picture"] for j in (i - 1, i + 1) if 0 <= j < len(pictures)]
        moment = next((m for m in sorted(moments, key=lambda m: max((alike(m, p["picture"]) for p in pictures), default=0)) if all(alike(m, x) < 0.6 for x in near)), "")
        if moment:
            _give_moment(pictures[i], moment, [w for w in dict.fromkeys(_ID.findall(moment)) if w in cast], title)
        elif host in cast:
            pictures[i].update(picture=f"{host} looks into the camera and explains something to the viewer, both open hands in front of the belly, palms up", who=[host], size="waist", place="", persian="مجری رو به دوربین توضیح می‌دهد")
    sizes = []
    for i, p in enumerate(pictures[:len(shots)]):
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
        text, place = framing.touching(his_or_her(_called(text, who, cast), who, cast)).rstrip(" .") + ".", _place({**p, "who": who}, cast)
        animal = bool(who) and any(not (_MALE.search(cast[w]["look"]) or _FEMALE.search(cast[w]["look"])) for w in who)
        text, size = _framed(text, place, p.get("size") if p.get("size") in _FRAME else "waist", len(who), sizes, animal)
        sizes.append(size)
        s["image_prompt"] = f"{text} {place}".strip()
        s["description"] = _caption(p, lines[i], cast, persian) or s.get("description") or ""
        s.pop("same_as_before", None)
        for w in who:
            cast[w]["shots"].append(mine[i] + 1)
    return [{"name": c["name"], "called": [], "short": c["short"], "look": c["look"], "shots": c["shots"]} for c in cast.values() if c["shots"]]


def settle_cast(storyboard: dict, people: list[dict], meta: dict) -> list[dict]:
    """ظاهرِ آدم‌ها را سرِ وصفِ نماهایشان می‌نویسد. خروجی: آن‌ها که باید برای قسمتِ بعد بمانند (در دو نما یا بیشتر، یا از پیش ثبت‌شده)."""
    from . import cast

    known = {p["name"]: p["look"] for p in people if p["name"] in (meta.get("known_looks") or {})}
    talk = {str(sh.get("speaker") or "").strip() for sc in storyboard.get("scenes", []) for sh in sc.get("shots", [])}      # کسی که حرف می‌زند صدای خودش را می‌خواهد، حتی با یک نما
    put = cast.apply(storyboard, people, known, least=1)
    return [c for c in put if len(c["shots"]) > 1 or c["name"] in known or c["name"] in talk or c["name"].startswith("مجری")]
