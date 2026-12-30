"""سازندهٔ قطعیِ «فیلم‌نامه ⇐ نما». جایگزینِ استوری‌بوردِ مدل وقتی استوری‌بوردِ مدل فیلم‌نامه را نمی‌پوشاند، و در ارائه‌دهندهٔ جعلی. پایتونِ ساده: بدونِ مدل و GPU.

Deterministic script -> shots builder. Used as the storyboard fallback when the model's storyboard does not cover the
script, and by the fake provider. Plain Python: no model, no GPU."""
from __future__ import annotations

import re

#: واژه در ثانیه با مکث‌ها. فارسی: ۲۲ جملهٔ واقعیِ گویندهٔ خودمان ۲٫۰۳ شد (۱۴۰۵/۱۰/۰۹)؛ با ۲٫۴ ِ قبلی فیلمِ «۴۵ ثانیه‌ای» ۶۸ ثانیه درمی‌آمد و نماها کوتاه‌تر از صدا برنامه می‌شدند
WORDS_PER_SECOND = {"fa": 2.1, "en": 2.6}
#: نمایی که بیش از این واژه دارد دو نما می‌شود (حدودِ هفت ثانیه): یک عکس بیش از این زنده نمی‌ماند
LONG_WORDS = 14
FORMAT_TECHNIQUES = {
    "anime_whatif": ["still_kenburns", "parallax_25d", "still_kenburns", "wan_i2v"],
    "recurring_character": ["puppet_2d", "puppet_2d", "still_kenburns"],
    "concept_explainer": ["motion_graphics", "still_kenburns", "motion_graphics", "parallax_25d"],
}
MOVES = ["zoom_in", "pan_right", "zoom_out", "pan_left", "pan_up", "pan_down"]
CHEAPEST_FIRST = ["motion_graphics", "still_kenburns", "puppet_2d", "parallax_25d", "three_d", "wan_flf", "wan_i2v", "talking_video", "action"]


def words(text: str) -> int:
    """تعدادِ کلماتِ یک متن."""
    return len((text or "").split())


def shots_from_script(script: dict, *, fmt: str, language: str, allowed: list[str] | None = None, style: str = "",
                      characters: list[str] | None = None, per_scene: int = 2) -> dict:
    """فیلم‌نامه را قطعی به نماها تبدیل می‌کند: هر بلوک یک یا چند نما با مدتِ برآوردی، فنِ مجازِ ارزان‌تر اول (از `allowed`) و حرکتِ دوربینِ متناوب."""
    allowed = allowed or []
    techs = [t for t in FORMAT_TECHNIQUES.get(fmt, ["still_kenburns"]) if not allowed or t in allowed]
    if not techs:
        techs = [t for t in CHEAPEST_FIRST if t in allowed][:1] or ["still_kenburns"]
    wps = WORDS_PER_SECOND.get(language[:2], 2.5)
    fa = language.startswith("fa")
    blocks = script.get("blocks") or []
    scenes = []
    for si in range(0, len(blocks), per_scene):
        grp = blocks[si: si + per_scene]
        shots = []
        for bi, b in enumerate(grp):
            idx = si + bi
            dur = round(max(3.0, min(12.0, words(b["text"]) / wps + 0.8)), 1)
            shots.append({
                "description": (f"نمای {idx + 1}: " if fa else f"Shot {idx + 1}: ") + b["text"][:60],
                "image_prompt": f"{style or 'illustration'}; {b['text'][:90]}; vertical 9:16, clean composition",
                "technique": techs[idx % len(techs)],
                "camera": {"move": MOVES[idx % len(MOVES)], "intensity": 0.5},
                "duration_sec": dur, "narration": b["text"], "speaker": b.get("speaker", ""), "sfx": "",
                "transition": "crossfade" if bi == len(grp) - 1 else "cut",
            })
        scenes.append({"title": (f"صحنه {si // per_scene + 1}" if fa else f"Scene {si // per_scene + 1}"),
                       "summary": grp[0]["text"][:90], "location": "", "characters": (characters or [])[:2], "shots": shots})
    return {"scenes": scenes}


#: حرکت‌هایی که سرِ آدم را از قاب بیرون نمی‌برند (بالا و پایین رفتن در نمای تمام‌قد می‌برد)
CALM_MOVES = ("zoom_in", "pan_right", "zoom_out", "pan_left")


_WRITING = re.compile(r"\b(?:logos?|signs?|signboards?|banners?|labels?|posters?|billboards?|captions?|calligraphy|lettering|handwriting|speech bubbles?|(?:text|words?|letters?) (?:reads?|says?|on|in|saying|reading)|"
                      r"(?:reads|says|reading|saying)(?= *['\"«“‘:]))\b", re.I)
_QUOTED = re.compile(r"\s*(?:(?:that |which )?(?:reads?|says?|reading|saying|with the (?:text|words?))\s*:?\s*)?(?:«[^»]*»|\"[^\"]*\"|“[^”]*”|(?<!\w)'[^']*[\u0600-\u06ff][^']*')")


def without_writing(prompt: str) -> str:
    """نوشته را از وصفِ عکس برمی‌دارد: مدلِ عکس خطِ فارسی و حتی انگلیسی را درهم می‌کشد (تابلویی با حروفِ بی‌معنا). متن کارِ زیرنویس و موشن‌گرافیک است.

    جمله‌ای که دربارهٔ تابلو یا خط است حذف می‌شود؛ اگر جملهٔ اصلیِ نما باشد فقط متنِ داخلِ گیومه می‌رود. ورودی و خروجی: پرامپتِ انگلیسی."""
    from .cast import MARK

    text = _LEFT_WRITING.sub("", _HELD_WRITING.sub("", _SHOWN_WRITING.sub("", _QUOTED.sub("", prompt or ""))))
    text = _DIAGRAM.sub(lambda m: "drawing" + m[1], _ON_WALL.sub("", text))
    parts = [p for p in re.split(r"(?<=[.!?])\s+", text) if p.strip(" .,!?'\"")]
    main = next((i for i, p in enumerate(parts) if not MARK.match(p) and not _FRAME_ONLY.fullmatch(p)), 0)
    kept = [p for i, p in enumerate(parts) if i == main or MARK.match(p) or not _WRITING.search(p)]
    return re.sub(r"\s+([.,])", r"\1", " ".join(kept)).strip()


#: «Wide shot.»، «A near view at eye level.»: فقط اندازهٔ قاب است؛ جملهٔ اصلیِ نما بعد از آن می‌آید و نباید به خاطرِ یک واژهٔ نوشته‌ای حذف شود
_FRAME_ONLY = re.compile(r"(?:an?\s+)?(?:very\s+)?(?:extreme\s+)?(?:wide|waist-up|close-up|near|medium|full|low|high|top)\b[^.!?]{0,40}[.!?]", re.I)
#: «… holding up a sign that …»: تابلو در دستِ آدمِ نمای اصلی؛ خودِ جمله می‌ماند و فقط همین تکه می‌رود
_HELD_WRITING = re.compile(r",?\s*(?:and\s+)?(?:(?:is|are)\s+)?(?:holding(?: up)?|carrying|raising|showing|pointing (?:at|to)|next to|beside|under|with)\s+(?:an?|the|some)\s+(?:[\w-]+\s+){0,2}"
                           r"(?:signs?|signboards?|banners?|posters?|placards?|billboards?|labels?|captions?)\b(?:\s*\([^)]*\))?(?:\s+(?:that|which|with|reading|saying)\b[^,.]*)?", re.I)
#: «a screen displaying the channel logo»: صفحه می‌ماند، نشانِ ساختگی نه
_SHOWN_WRITING = re.compile(r"\s+(?:displaying|showing|with|bearing)\s+(?:an?|the|its|his|her|their|some)\s+(?:[\w-]+\s+){0,3}(?:logos?|brand names?|text|writing|words|letters|titles?)\b", re.I)
#: چیزِ نوشته‌دارِ دیوار که فقط زمینه است («a chart with medical diagrams on the wall behind them»)
_ON_WALL = re.compile(r"[,;]?\s*(?:(?:and|with|while)\s+)*(?:an?|the|some|several|many)\s+(?:[\w-]+\s+){0,3}(?:charts?|diagrams?|posters?|certificates?|diplomas?|calendars?|maps?|(?:black|white|notice|bulletin)[- ]?boards?)\b"
                      r"(?:(?!\bwall\b)[^,.;])*\b(?:on|at|against|across)\s+(?:the|a|one|its|their|his|her)\s+(?:[\w-]+\s+){0,2}walls?\b[^,.;]*", re.I)
#: نموداری که می‌ماند «نقاشی» گفته می‌شود: از «diagram» مدل حروفِ بی‌معنا می‌ساخت
_DIAGRAM = re.compile(r"\b(?:diagram|chart|infographic|graph)(s?)\b", re.I)
_PUPPET = re.compile(r"\b(?:2d |cartoon |paper )?puppet(?: |-)?(?=(?:character|presenter|figure|man|woman|host)\b)|\b(cartoon |2d )?puppets?\b", re.I)


#: آنچه از تابلوی حذف‌شده می‌ماند («written on it in a playful font») و بندی که کارِ خودِ تابلو را می‌گوید (", the sign briefly rotates")
_LEFT_WRITING = re.compile(r",?\s*\b(?:(?:with\s+)?(?:the\s+)?(?:words?|title|letters?)\s+)?(?:written|printed|inscribed|lettered)\s+(?:on|across|over|in|above|below)\b[^,.]*"
                           r"|,\s*(?:and\s+)?(?:the|a|an)\s+(?:signs?|banners?|captions?|posters?|placards?|titles?)\s+(?:[a-z]+ly\s+)?[a-z]+s\b[^,.]*(?=[,.])", re.I)
#: نامِ فن‌های خودِ برنامه و اثرِ تدوین؛ مدلِ عکس «Ken Burns» را نامِ یک آدم یا نوشته می‌فهمد
_TECHNIQUE = re.compile(r"^\s*(?:(?:still_kenburns|parallax_25d|puppet_2d|wan_i2v|wan_flf|motion_graphics|talking_head|whiteboard|action)\b\s*(?:shot|scene)?\s*[:\-–—,.]?\s*"
                        r"|(?:a\s+)?(?:still\s+|slow\s+|gentle\s+|subtle\s+)*(?:image\s+with\s+(?:a\s+)?)?ken\s*burns(?:\s+(?:effect|style|shot|pan|zoom|still|image))*\s*(?:on|of|over|across|showing|[:\-–—,])?\s*"
                        r"|motion[ -]graphics?(?:\s+(?:scene|shot|animation))?\s*[:\-–—]\s*)+", re.I)
_TECHNIQUE_IN = re.compile(r"[,;]?\s*(?:with|using|in)\s+(?:a\s+|the\s+)?(?:slow\s+|gentle\s+|subtle\s+)*ken\s*burns(?:\s+(?:effect|style|pan|zoom))*", re.I)


def without_technique(prompt: str) -> str:
    """وصفِ عکس بی نامِ فن: «Still Ken Burns effect on a vintage illustration …» ⇐ «A vintage illustration …». ورودی و خروجی: پرامپتِ انگلیسی؛ اگر جز نامِ فن چیزی نبوده همان می‌ماند."""
    text = _TECHNIQUE_IN.sub("", _TECHNIQUE.sub("", prompt or "")).strip()
    if len(text.split()) < 3:
        return prompt or ""
    return text[0].upper() + text[1:]


def no_puppets(prompt: str, script: dict | None = None) -> str:
    """«puppet» نامِ یک فن در این برنامه است، نه چیزی که باید کشیده شود: مدلِ متن آن را در وصفِ عکس می‌نوشت و مجری عروسکِ خیمه‌شب‌بازی می‌شد. داستانی که خودش دربارهٔ عروسک است دست نمی‌خورد."""
    story = " ".join(str(b.get("text") or "") for b in (script or {}).get("blocks") or []) + str((script or {}).get("title") or "")
    if re.search(r"عروسک|puppet", story, re.I):
        return prompt
    return re.sub(r"\bcartoon cartoon\b", "cartoon", _PUPPET.sub(lambda m: "cartoon " if m.group(0).endswith((" ", "-")) else "cartoon character", prompt or ""), flags=re.I)


#: رنگِ صفحه روی مو و پوستِ آدم («with pink hair»، «lavender skin»)
_UNREAL = r"(?:pink|lavender|lilac|mint(?:[- ]green)?|purple|violet|blue|green|turquoise|teal|magenta|coral|cyan)"
_ODD_BODY = re.compile(rf"\b(?:(?:bright|light|pale|soft|vivid|pastel|dark|deep)[ -])?{_UNREAL}(?:[- ](?:colou?red|tinted|hued))?((?:[ ,]+(?:short|long|curly|wavy|straight|messy|neat|flowing|tousled)){{0,3}})\s+(hair|curls|skin|beard|eyebrows)\b", re.I)
#: ترشحِ بدن؛ در هیچ عکسی خوشایند نیست
_FLUIDS = re.compile(r"\b(?:mucus|snot|phlegm|pus|vomit|saliva|drool\w*|blood(?:y|ied)?)\b", re.I)


def natural(prompt: str, script: dict | None = None) -> str:
    """وصفِ آدم، طبیعی: رنگِ صفحه از مو و پوست برداشته می‌شود و تکه‌ای که ترشحِ بدن را نشان می‌دهد می‌رود.

    چرا: به مدلِ متن رنگ‌های صفحه (صورتی، بنفشِ روشن، سبزِ نعنایی) گفته شده بود و او آدم را با موی صورتی و بینیِ پر از مایعِ بنفش وصف کرد (۱۴۰۵/۱۰/۰۸). داستانی که خودش از موی رنگی می‌گوید دست نمی‌خورد."""
    story = " ".join(str(b.get("text") or "") for b in (script or {}).get("blocks") or []) + str((script or {}).get("title") or "")
    text = prompt or ""
    if not re.search(r"مو\S{0,4}\s+(?:\S+\s+)?(?:صورتی|آبی|سبز|بنفش|رنگی|فیروزه|یاسی)|رنگِ? ?مو|پری|جادوگر|هیولا|(?:pink|blue|green|purple) hair", story, re.I):
        text = _ODD_BODY.sub(lambda m: ("natural " if m[2].lower() == "skin" else f"dark{m[1]} ") + m[2], text)
    if not _FLUIDS.search(text):
        return text
    kept = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        parts = [x for x in re.split(r"\s*[,;]\s+", sentence) if not _FLUIDS.search(x)]
        if parts:
            kept.append(", ".join(parts).rstrip(" .") + ".")
    clean = " ".join(kept)
    return clean if len(clean.split()) >= 5 else text


#: کاری که بی پا و زمین فهمیده نمی‌شود؛ قابِ نیم‌تنه برایش نه
_WHOLE_BODY = re.compile(r"\b(?:walk|run|jump|kneel|squat|crouch|danc|climb|ride|riding|cycl|exercis|stretch|lies|lying|lie down|asleep|sleep|feet|foot|legs?|shoes?|floor|whole body|bed)\w*", re.I)
_FACE_ONLY = re.compile(r"\b(?:wink|smil|frown|blink|laugh|nod|shakes? (?:his|her|their) head|expression|looks? (?:directly|concerned|worried|surprised|relieved|sad|happy|confused|at the (?:viewer|camera)))\w*", re.I)
_HANDS_BUSY = re.compile(r"\b(?:point|hold|gestur|wav|thumb|hand|pick|pour|touch|writ|carr|open|cut|show|next to|beside|in front of|behind|board|diagram|bubble|with (?:a|the) (?:man|woman|person|doctor))\w*", re.I)


def vary_framing(storyboard: dict) -> int:
    """نماهای آدم‌داری که اندازهٔ قاب نگفته‌اند یکی در میان نیم‌تنه یا چهره می‌شوند (درجا). خروجی: چند نما اندازه گرفت.

    چرا: از مدل خواسته شده بود قاب را نما به نما عوض کند و ننوشت؛ در یک فیلم هر نه نما تمام‌قد و وسطِ تصویر بود (۱۴۰۵/۱۰/۰۸). نمای اول و کاری که پا و زمین لازم دارد تمام‌قد می‌ماند."""
    from instai.production import framing

    from . import moves

    last, done = None, 0
    for shot in (sh for sc in storyboard.get("scenes", []) for sh in sc.get("shots", [])):
        text = shot.get("image_prompt") or ""
        if shot.get("technique") == "motion_graphics" or not framing._SOMEBODY.search(text) or moves.guide_for(text) is not None:
            continue
        said = framing.kind(text)
        if said or last is None or _WHOLE_BODY.search(text):
            last = said or "full"
            continue
        face = _FACE_ONLY.search(text) and not _HANDS_BUSY.search(text)
        new = "close" if face and last != "close" else "waist" if last not in ("waist", "close") else "full"
        if new != "full":
            shot["image_prompt"] = ("Close-up, head and shoulders. " if new == "close" else "Waist-up shot. ") + text
            done += 1
        last = new
    return done


_WHO = r"(?:character|man|woman|boy|girl|presenter|host|narrator|doctor|pharmacist|person|child|couple|family|farmer|gardener|teacher|student|customer|cat|kitten|dog|puppy|rabbit|bird|sparrow|fox|bear|lion|mouse|robot)"
_DOING = (r"(?:point|look|sit|stand|hold|smil|observ|walk|gestur|wink|demonstrat|lean|wav|nod|explain|talk|turn|tak|giv|reappear|drink|read|writ|sleep|lie|lying|breath|work|cook|eat|run)[a-z]*")
#: آدمی که در وصف کاری می‌کند: «the character points …» یا «… woman with … She holds …»
_ACTOR = re.compile(rf"\b{_WHO}\s+(?:is\s+|then\s+|[a-z]+ly\s+)?{_DOING}\b|\b{_WHO}\b[^.]*\b{_DOING}\b[^.]*\.\s*(?:she|he|they)\b|(?:^|[.]\s*)(?:she|he)\s+(?:is\s+|[a-z]+ly\s+)?{_DOING}\b", re.I)
#: همان، برای وصفِ یک عکس: هر فعلِ بعد از آدم کار است («peels»، «opens»، «is washing»)، جز پوشیدن و داشتن. در طرحِ گرافیکی به کار نمی‌آید («person icons»)
_ACTS = re.compile(rf"\b{_WHO}\s+(?:then\s+|[a-z]+ly\s+)?(?:(?:is|are)\s+(?:[a-z]+ly\s+)?(?!wearing|dressed|having)[a-z]+ing|(?!wears|has|is|was|appears|seems|eyes|hands|does)[a-z]{{2,}}s)\b", re.I)
#: چیزی که موتورِ موشن‌گرافیک واقعاً می‌کشد: نشانه، نمودار، فهرست، عدد، نوشته
_GRAPHIC = re.compile(r"\b(?:icons?|charts?|graphs?|diagrams?|infographics?|steps?|lists?|checklists?|bullet|timelines?|percent(?:age)?s?|numbers?|figures|counters?|arrows?|compar\w+|side[- ]by[- ]side|split[- ]screen|before and after|table of|"
                      r"formula|equation|flow ?chart|cycle|text|words?|titles?|typograph\w*|headline|quote|keywords?|bars?|pie|shapes?)\b", re.I)


#: نموداری که از عدد ساخته می‌شود؛ فهرست، گام و نشانه نه
_NUMBERS_DRAWN = re.compile(r"\b(?:(?:line|bar|pie|donut|column)[- ](?:chart|graph)s?|(?<!flow )(?<!flow)charts?|graphs?|percent(?:age)?s?|statistics?|counters?|bars|pie)\b", re.I)
_LISTED = re.compile(r"\b(?:icons?|steps?|lists?|checklists?|bullet|timelines?|compar\w+|side[- ]by[- ]side|split[- ]screen|before and after|formula|equation|flow ?chart|cycle)\b", re.I)


def _empty_chart(shot: dict) -> bool:
    """آیا این نما نموداری می‌خواهد که گوینده هیچ عددی برایش نمی‌گوید؟ چنین نموداری ساختگی است و به‌جایش فقط یک جملهٔ خشک روی صفحه می‌آمد (۱۴۰۵/۱۰/۰۸)."""
    from instai.motion_plan import said_numbers

    text, line = shot.get("image_prompt") or "", shot.get("narration") or ""
    return bool(line.strip() and _NUMBERS_DRAWN.search(text) and not _LISTED.search(text) and not said_numbers.allowed(line))


def actors_in_pictures(storyboard: dict, allowed: list[str] | None = None) -> int:
    """نمای «موشن‌گرافیک» که در آن آدمی کاری می‌کند، اصلاً نمودار و نشانه‌ای ندارد، یا نمودارش عددی از گوینده ندارد، تصویر می‌شود (درجا). خروجی: چند نما.

    چرا: موتورِ موشن‌گرافیک نوشته، نشانه و نمودار می‌کشد، نه آدم؛ مدل نوشته بود «زن پشتِ میز نشسته» یا «نقاشیِ کسی که خوابیده» و به‌جای آن فقط یک جمله روی صفحه می‌آمد (۱۴۰۵/۱۰/۰۸)."""
    shots = [sh for sc in storyboard.get("scenes", []) for sh in sc.get("shots", [])]
    used = [s.get("technique") for s in shots if s.get("technique") and s.get("technique") != "motion_graphics"]
    can = list(dict.fromkeys([*sorted(set(used), key=used.count, reverse=True), *(x for x in allowed or [] if x != "motion_graphics")]))
    if not can:
        return 0
    moving = next((x for x in can if x in ("wan_i2v", "puppet_2d", "wan_flf")), can[0])
    done = 0
    for s in shots:
        text = s.get("image_prompt") or ""
        if s.get("technique") != "motion_graphics" or not text.strip():
            continue
        actor, drawn = _ACTOR.search(text), None if _empty_chart(s) else _GRAPHIC.search(text)
        if actor and drawn and drawn.start() < actor.start():                # «نمودارِ مجرای هوا، و پزشکی که نشانش می‌دهد»: موضوع خودِ نمودار است و در عکس نوشته‌اش درهم می‌شد
            continue
        if actor or not drawn:
            s["technique"] = moving if actor else can[0]
            done += 1
    return done


def let_people_move(storyboard: dict, allowed: list[str] | None = None) -> int:
    """نمای یک آدمِ در حالِ کار که فقط «عکس با حرکتِ دوربین» است ویدیو می‌شود، تا از هر سه نمای آدم‌دار دو تا زنده باشد؛ آخرین نمای آدم‌دار همیشه (درجا). خروجی: چند نما.

    چرا: مدلِ متن گاهی یک نما از هشت را ویدیو می‌کرد و بقیهٔ فیلم اسلایدِ آدم‌های خشک بود (۱۴۰۵/۱۰/۰۸). پیش‌نمایش همچنان عکس است و سریع؛ نمای چندنفره عکس می‌ماند، چون بدن‌ها در ویدیو به هم می‌روند."""
    from . import moves
    from .cast import _SEVERAL

    can = [x for x in ("puppet_2d", "wan_i2v") if x in (allowed or [])]
    if not can:
        return 0
    people = moving = done = 0
    busy = [(s, text) for sc in storyboard.get("scenes", []) for s in sc.get("shots", []) for text in [s.get("image_prompt") or ""]
            if s.get("technique") != "motion_graphics" and (_ACTOR.search(text) or _ACTS.search(text)) and moves.guide_for(text) is None]
    for s, text in busy:
        people += 1
        due = moving < people * 0.67 or s is busy[-1][0]                 # خداحافظی بلندترین نماست؛ آدمِ خشکِ هشت‌ثانیه‌ای فیلم را مرده تمام می‌کرد
        if s.get("technique") in ("still_kenburns", "parallax_25d") and due and not _SEVERAL.search(text):
            s["technique"] = can[0]
            done += 1
        moving += s.get("technique") not in ("still_kenburns", "parallax_25d")
    return done


#: خط و پیکان و نشانه‌ای که دورِ آدم خواسته شده؛ در عکس خطِ بی‌معنی می‌شود
_DRAWN_LINES = re.compile(r",?\s*\bwith\s+(?:[a-z-]+\s+){0,2}(?:lines|arrows|labels|symbols)\b[^.]*", re.I)


def plain_picture(prompt: str, style: str = "") -> str:
    """وصفِ عکس بی خط و پیکان و بی واژه‌های سبک که مدل از ورودی کپی کرده (سبک جدا افزوده می‌شود)."""
    known = {p.strip(" .").lower() for p in re.split(r"[,.]", style or "") if len(p.strip(" .")) > 3}
    text = _DRAWN_LINES.sub("", prompt or "")
    out = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        parts = [p for p in re.split(r"\s*,\s*", sentence) if p.strip(" .").lower() not in known]
        if parts:
            out.append(", ".join(parts))
    text = " ".join(out).strip()
    return text if len(text.split()) >= 5 else (prompt or "")


_SAME = re.compile(r"^\s*(?:the\s+|exactly\s+)?same\s+(?:as\s+(?:above|before|(?:in\s+)?(?:the\s+)?(?:previous|last|first)\b[^.]*)|(?:scene|picture|shot|image|setting)(?:\s+as\s+(?:above|before|(?:the\s+)?previous\b[^.]*))?)\s*[.,;:]?\s*", re.I)


def spell_out(storyboard: dict) -> int:
    """«Same as above.» به‌جای وصفِ عکس: وصفِ نمای پیش سرِ آن نوشته می‌شود (درجا)، چون هر عکس جدا کشیده می‌شود و مدل نمای پیش را نمی‌بیند. خروجی: چند نما."""
    before, done = "", 0
    for s in (sh for sc in storyboard.get("scenes", []) for sh in sc.get("shots", [])):
        text = s.get("image_prompt") or ""
        if before and _SAME.match(text):
            rest = _SAME.sub("", text, count=1).strip()
            s["image_prompt"] = f"{before} {rest[0].upper() + rest[1:]}" if rest else before
            s["same_as_before"] = not rest
            done += 1
        before = s.get("image_prompt") or before
    return done


def _word_set(text: str) -> set[str]:
    """واژه‌های یک جمله برای مقایسه: بی نشانه، بی اعراب و با یک شکلِ «ی» و «ک»."""
    plain = re.sub(r"[\u064b-\u0652\u0670\u200c\u200f]", "", (text or "").replace("ي", "ی").replace("ك", "ک"))
    return set(re.findall(r"\w+", plain.lower()))


def with_ending(script: dict) -> dict:
    """فیلم‌نامه با دعوتِ آخر (`cta`) به‌عنوانِ بلوکِ پایانی، اگر هیچ بلوکی آن را نگفته باشد. ورودی دست نمی‌خورد.

    چرا: صاحبِ صفحه دعوت را در فیلم‌نامه می‌بیند و تأیید می‌کند، ولی گفتنش به میلِ مدلِ متن بود؛ از سه استوری‌بوردِ یک فیلم‌نامه یکی بی پایان تمام شد (۱۴۰۵/۱۰/۰۸)."""
    blocks, last = list((script or {}).get("blocks") or []), str((script or {}).get("cta") or "").strip()
    mine = _word_set(last)
    if not blocks or len(mine) < 3 or any(len(mine & _word_set(str(b.get("text") or ""))) >= 0.6 * len(mine) for b in blocks):
        return script
    return {**script, "blocks": [*blocks, {"speaker": blocks[-1].get("speaker") or "", "text": last}]}


def restore_lines(storyboard: dict, script: dict, language: str = "fa") -> int:
    """جملهٔ فیلم‌نامه که در هیچ نمایی نیست برمی‌گردد (درجا): جملهٔ کوتاه به نمای کنارش می‌چسبد، جملهٔ کامل نمای خودش را می‌گیرد (عکسش را `pictures.fill` می‌نویسد). خروجی: چند جمله برگشت.

    چرا: بازرسیِ پوشش تا ۱۵ در صد افتادگی را می‌پذیرد و مدل درست همان معرفیِ موضوع و دعوتِ آخر را جا می‌انداخت؛ متنی که صاحبِ صفحه تأیید کرده باید کامل گفته شود."""
    wps = WORDS_PER_SECOND.get((language or "fa")[:2], 2.5)
    where = [(sc, sh) for sc in storyboard.get("scenes", []) for sh in sc.get("shots", [])]
    if not where:
        return 0
    heard = [_word_set(sh.get("narration") or "") for _sc, sh in where]
    at, back = -1, 0                                                        # at: آخرین نمایی که جملهٔ قبلیِ فیلم‌نامه در آن گفته شد
    for block in script.get("blocks") or []:
        for line in re.split(r"(?<=[.!?؟…])\s+", str(block.get("text") or "").strip()):
            mine = _word_set(line)
            if not mine:
                continue
            best = max(range(len(where)), key=lambda n: (len(mine & heard[n]), -abs(n - at)))
            if len(mine & heard[best]) >= 0.6 * len(mine):
                at = max(at, best)
                continue
            back += 1
            near = max(at, 0)
            scene, shot = where[near]
            if len(mine) < 4 and (shot.get("narration") or "").strip():
                shot["narration"] = f"{shot['narration'].strip()} {line}" if at >= 0 else f"{line} {shot['narration'].strip()}"
                heard[near] |= mine
                at = near
                continue
            new = {"description": line[:60], "image_prompt": "", "technique": "still_kenburns" if shot.get("technique") == "motion_graphics" else shot.get("technique") or "still_kenburns",
                   "camera": {"move": "zoom_in", "intensity": 0.5}, "duration_sec": round(max(2.5, words(line) / wps + 0.8), 1), "narration": line,
                   "speaker": str(block.get("speaker") or shot.get("speaker") or ""), "sfx": "", "transition": "cut"}
            spot = scene["shots"].index(shot) + (1 if at >= 0 else 0)
            scene["shots"].insert(spot, new)
            at = near + 1 if at >= 0 else 0
            where.insert(at, (scene, new))
            heard.insert(at, mine)
    return back


def share_lines(storyboard: dict, language: str = "fa") -> dict:
    """نمای بی‌گفتارِ وسطِ یک فیلمِ گوینده‌دار (درجا): جملهٔ آخرِ نمای پیش از خود را می‌گیرد؛ نمای بی‌گفتارِ آخرِ فیلم برداشته می‌شود. خروجی: {"shared": چند نما گفتار گرفت، "dropped": چند نما رفت}.

    چرا: مدل دو جمله را در یک نما می‌نوشت و نمای بعد را خالی می‌گذاشت؛ یازده ثانیه یک عکس می‌ماند و بعد سه ثانیه سکوت بود. فیلمی که کمتر از چهار نمای گفتاردار دارد (تیزرِ بی‌کلام) و حرکتِ ورزشیِ فهرست دست نمی‌خورد."""
    from . import moves

    done = {"shared": 0, "dropped": 0}
    shots = [sh for sc in storyboard.get("scenes", []) for sh in sc.get("shots", [])]
    if sum(1 for s in shots if (s.get("narration") or "").strip()) < 4:
        return done
    wps = WORDS_PER_SECOND.get((language or "fa")[:2], 2.5)
    quiet: list[dict] = []                                  # نمای بی‌گفتاری که جمله‌ای برایش نبود
    for before, shot in zip(shots, shots[1:]):
        if (shot.get("narration") or "").strip() or moves.guide_for(shot.get("image_prompt") or "") or moves.guide_for(before.get("image_prompt") or ""):
            continue
        lines = [x for x in re.split(r"(?<=[.!?؟…])\s+", (before.get("narration") or "").strip()) if words(x)]
        if len(lines) < 2 or words(before["narration"]) < 12:
            quiet.append(shot)
            continue
        cut = min(range(1, len(lines)), key=lambda n: abs(words(" ".join(lines[:n])) - words(" ".join(lines[n:]))))
        if words(" ".join(lines[cut:])) < 3:
            quiet.append(shot)
            continue
        before["narration"], shot["narration"] = " ".join(lines[:cut]), " ".join(lines[cut:])
        shot["speaker"] = before.get("speaker") or shot.get("speaker") or ""
        for s in (before, shot):
            s["duration_sec"] = round(max(2.5, words(s["narration"]) / wps + 0.8), 1)
        done["shared"] += 1
    for shot in quiet:                                          # همان تصویرِ پیش بی گفتار: برداشته می‌شود؛ تصویرِ دیگر: یک نفسِ کوتاه
        if shot.get("same_as_before") and len(shots) > 4:
            shots = [s for s in shots if s is not shot]
            for sc in storyboard["scenes"]:
                sc["shots"] = [s for s in sc.get("shots", []) if s is not shot]
            done["dropped"] += 1
        else:
            shot["duration_sec"] = min(float(shot.get("duration_sec") or 2.0), 2.0)
    while len(shots) > 4 and not (shots[-1].get("narration") or "").strip() and moves.guide_for(shots[-1].get("image_prompt") or "") is None:
        last = shots.pop()
        for sc in storyboard["scenes"]:
            sc["shots"] = [s for s in sc.get("shots", []) if s is not last]
        done["dropped"] += 1
    storyboard["scenes"] = [sc for sc in storyboard["scenes"] if sc.get("shots")]
    return done


def split_long(storyboard: dict) -> int:
    """نمای پرحرف را (درجا) دو نما می‌کند تا هر جمله تصویرِ خودش را داشته باشد؛ عکسِ نمای تازه را `director.direct` یا `pictures.fill` می‌نویسد. خروجی: چند نما تازه شد.

    چرا: در فیلمِ «خوابیدن با دهان باز» یک عکس چهارده ثانیه ماند و یک کلیپِ سه‌ثانیه‌ای زیرِ ده ثانیه حرف رفت و یخ زد. جای برش: پایانِ جمله، وگرنه ویرگول؛
    هر دو تکه دستِ‌کم چهار واژه. حرکتِ ورزشیِ فهرست (که باید نگه داشته شود) و موشن‌گرافیک دست نمی‌خورد."""
    from . import moves

    made = 0
    for sc in storyboard.get("scenes", []):
        out = []
        for shot in sc.get("shots", []):
            out.append(shot)
            while words(out[-1].get("narration") or "") > LONG_WORDS and out[-1].get("technique") != "motion_graphics" and moves.guide_for(out[-1].get("image_prompt") or "") is None:
                said = out[-1]["narration"].strip()
                for mark in (r"(?<=[.!?؟…])\s+", r"(?<=[،؛,;:])\s+"):
                    bits = re.split(mark, said)
                    cuts = [n for n in range(1, len(bits)) if min(words(" ".join(bits[:n])), words(" ".join(bits[n:]))) >= 4]
                    if cuts:
                        break
                else:
                    break
                cut = min(cuts, key=lambda n: abs(words(" ".join(bits[:n])) - words(" ".join(bits[n:]))))
                first, rest = " ".join(bits[:cut]), " ".join(bits[cut:])
                before = out[-1]
                before["narration"] = first
                out.append({"description": rest[:60], "image_prompt": "", "technique": before.get("technique") or "still_kenburns", "camera": {"move": "zoom_in", "intensity": 0.5},
                            "duration_sec": 4.0, "narration": rest, "speaker": before.get("speaker") or "", "sfx": "", "transition": before.get("transition") or "cut"})
                before["transition"] = "cut"
                made += 1
        sc["shots"] = out
    return made


def rhythm(storyboard: dict, language: str = "fa") -> dict:
    """ضربِ فیلم (درجا): دو نمای پشتِ سرِ هم یک حرکتِ دوربین ندارند و مدتِ نما با گفتارش جور است. خروجی: {"moves": چند حرکت عوض شد، "shorter": چند نما کوتاه شد، "longer": چند نما بلند شد}.

    چرا: مدلِ متن برای هر هشت نما «zoom_in» و مدتِ حدسی می‌نوشت؛ فیلم یک‌نواخت بود و آخرش نزدیکِ چهار ثانیه سکوت داشت. نمای بی‌گفتار و حرکتِ ورزشیِ فهرست (که باید نگه داشته شود) کوتاه نمی‌شود."""
    from . import moves

    done, last, turn = {"moves": 0, "shorter": 0, "longer": 0}, "", 0
    wps = WORDS_PER_SECOND.get((language or "fa")[:2], 2.5)
    for sc in storyboard.get("scenes", []):
        for sh in sc.get("shots", []):
            cam = sh.setdefault("camera", {"move": "zoom_in", "intensity": 0.5})
            if cam.get("move", "zoom_in") == last and last != "static":
                while CALM_MOVES[turn % len(CALM_MOVES)] == last:
                    turn += 1
                cam["move"] = CALM_MOVES[turn % len(CALM_MOVES)]
                turn += 1
                done["moves"] += 1
            last = cam.get("move", "zoom_in")
            said = words(sh.get("narration") or "")
            fits = round(max(2.5, said / wps + 1.0), 1)
            if said and float(sh.get("duration_sec") or 0) > fits + 0.5 and moves.guide_for(sh.get("image_prompt") or "") is None:
                sh["duration_sec"] = fits
                done["shorter"] += 1
            elif said and float(sh.get("duration_sec") or 0) < said / wps:           # مدلِ متن «۳ ثانیه» می‌نوشت برای ده ثانیه حرف
                sh["duration_sec"] = fits
                done["longer"] += 1
    return done
