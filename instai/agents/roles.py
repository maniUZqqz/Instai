"""نقش‌های منطقیِ عامل (استراتژیست، معمارِ داستان، فیلم‌نامه‌نویس، پژوهشگر، استوری‌بوردر، مدیرِ پیوستگی). نقش مدلِ جدا نیست: یک `call_json` با پرامپت، schema و بازرسی‌های معنایی. همه دیکشنریِ اعتبارسنجی‌شده برمی‌گردانند؛ نوشتن در دیتابیس با `story/services.py`.

Logical agent roles (strategist, story architect, scriptwriter, researcher, storyboarder, continuity manager).

These are roles, not separate models: each is one validated call_json with its own prompt, schema and guard rails.
They return plain dicts and never touch the database; story/services.py persists the results.
"""
from __future__ import annotations

import json
from typing import Any

from . import cast, director, fights, motions, pictures, schemas
from .runner import AgentResult, call_json
from .spoken import clean_line
from .storyboard_builder import CHEAPEST_FIRST, WORDS_PER_SECOND, actors_in_pictures, let_people_move, natural, plain_picture, no_puppets, restore_lines, rhythm, share_lines, shots_from_script, split_long, spell_out, vary_framing, with_ending, without_technique, without_writing, words

LANG_NAME = {"fa": "Persian (Farsi, natural spoken style)", "en": "English"}

FORMAT_GUIDE = {
    "anime_whatif": ("Format: Anime 'What-If'. Retell a story as if one key event had gone differently (another decision, a swapped role, "
                     "a different battle outcome, an event that never happened). Always define premise, branch point, alternative timeline, "
                     "episode goals and cliffhangers. Prefer ORIGINAL characters and 'inspired-by' worlds; never copy franchise names, "
                     "characters or artwork unless the series is explicitly marked as fan content."),
    "recurring_character": ("Format: recurring 2D cartoon character in many scenarios (everyday comedy, activities, recurring jokes, short "
                            "stories). Keep personality, catchphrases and look consistent across episodes."),
    "concept_explainer": ("Format: concept explainer. Explain hard ideas in simple words with analogies and visual metaphors. Be neutral and "
                          "sourced: separate established facts from contested views and speculation, label contested claims, no propaganda, "
                          "no invented sources or statistics."),
    "custom": "Format: custom content page. Follow the owner's idea closely.",
    "mini_series_channel": ("Format: mini-series channel of short vertical episodes with recurring ORIGINAL characters (stick-figure genre). Hook in the first 2 seconds, one location and one goal "
                            "per episode, escalation, one twist, and an open cliffhanger in the last 3 seconds that the next episode answers. Never copy a real series, character or catchphrase."),
    "choice_story": "Format: interactive choice story posts. Each post is one short scene that ends on a decision.",
}


def _lang(meta: dict) -> str:
    """نامِ زبانِ کار (Persian/English/...) از متا."""
    return LANG_NAME.get((meta.get("language") or "fa")[:2], meta.get("language") or "Persian")


def _j(obj: Any) -> str:
    """ساختار را به JSONِ خوانا (ensure_ascii=False) می‌نویسد."""
    return json.dumps(obj, ensure_ascii=False, indent=1)


def _base_system(role: str, meta: dict) -> str:
    """پرامپتِ سیستمیِ پایهٔ همهٔ نقش‌ها (استودیوی ویدئوی انیمیشنیِ عمودی، زبان، قالب)."""
    return (f"You are the {role} of a content studio that produces short animated videos ({meta.get('frame') or 'vertical 9:16'}) for a social-media page.\n"
            f"{FORMAT_GUIDE.get(meta.get('format') or 'custom', '')}\n"
            f"Write every user-facing text in {_lang(meta)}. Keep JSON keys in English exactly as the schema says.")


# ------------------------------------------------------------------ strategist

def strategist(meta: dict, provider=None) -> AgentResult:
    """نقشِ استراتژیست: ایدهٔ مالک را به استراتژیِ محتوا (جایگاه، ستون‌ها، لحن، مخاطب، شخصیت‌ها) تبدیل می‌کند."""
    system = _base_system("strategist", meta) + ("\nTurn the owner's idea into a content strategy: positioning, audience insight, tone, "
                                                 "content pillars, 1-4 series ideas (with branch point for What-If), a realistic posting plan, "
                                                 "hashtags, risks, and (for story formats) 1-4 original characters.")
    user = "Page and idea:\n" + _j({k: meta.get(k) for k in ("page_name", "format", "language", "idea", "niche", "audience", "tone",
                                                            "episodes_count", "episode_length_sec") if meta.get(k) not in (None, "")})
    return call_json("strategy", schemas.STRATEGY, system=system, user=user, meta=meta, provider=provider, max_tokens=3000)


# ------------------------------------------------------------------ story architect

def story_architect(meta: dict, provider=None) -> AgentResult:
    """نقشِ معمارِ داستان: سریال را به قوس‌ها و قسمت‌ها (تعدادِ متا) تقسیم می‌کند."""
    n = int(meta.get("episodes_count") or 5)
    system = _base_system("story architect", meta) + (
        f"\nDesign a series plan with exactly {n} episodes numbered 1..{n}, grouped into arcs (field 'arc' = 1-based arc number). "
        "Each episode needs a title, logline, goal and (except the last) a cliffhanger that leads into the next one. Respect the content "
        "rules and the continuity memory; never contradict established facts.")
    user = "Series context:\n" + _j({k: meta.get(k) for k in ("title", "premise", "branch_point", "alternative_timeline", "characters",
                                                              "content_rules", "episode_length_sec", "idea", "memory", "is_fan_content", "bible")
                                    if meta.get(k) not in (None, "", [])})

    def semantic(d: dict) -> list[str]:
        """بازرسیِ معنایی: شماره‌های قسمت پیوسته و یکتا باشند."""
        nums = sorted(e["number"] for e in d["episodes"])
        errs = []
        if nums != list(range(1, len(nums) + 1)):
            errs.append("episode numbers must be consecutive starting at 1")
        arcs = len(d["arcs"])
        errs += [f"episode {e['number']}: arc {e['arc']} does not exist" for e in d["episodes"] if e.get("arc", 1) > arcs]
        if len(d["episodes"]) != n:
            errs.append(f"expected {n} episodes, got {len(d['episodes'])}")
        return errs

    def transform(d: dict) -> dict:
        """خروجی را پس‌پردازش می‌کند (پاک‌سازیِ قسمت‌ها)."""
        for e in d.get("episodes", []):
            e.setdefault("arc", 1)
            e.setdefault("duration_sec", int(meta.get("episode_length_sec") or 45))
        return d

    return call_json("series_plan", schemas.SERIES_PLAN, system=system, user=user, meta=meta, provider=provider, max_tokens=5000,
                     semantic=semantic, transform=transform)


# ------------------------------------------------------------------ scriptwriter

#: فیلم‌نامه‌ای کوتاه‌تر از این سهمِ زمانِ قسمت یک بار با توضیحِ روشن به مدل برمی‌گردد (قسمتِ ۴۵ ثانیه‌ای با ۵۱ واژه ساخته می‌شد؛ ۱۴۰۵/۱۰/۰۹)
SHORT_SCRIPT = 0.72


def reading_stats(script: dict, language: str, target_sec: int) -> dict:
    """آمارِ خواندن (تعدادِ کلمه، مدتِ تخمینی با `WORDS_PER_SECOND`) و تفاوت با مدتِ هدف."""
    wps = WORDS_PER_SECOND["fa" if language.startswith("fa") else "en"]
    text = " ".join([b.get("text", "") for b in script.get("blocks", [])] + [script.get("cta", "") or ""])
    n = words(text)
    est = round(n / wps, 1)
    warnings = []
    if script.get("hook") in (None, ""):
        warnings.append("missing_hook")
    if not script.get("cta"):
        warnings.append("missing_cta")
    if target_sec and est > target_sec * 1.25:
        warnings.append("too_long")
    if target_sec and est < target_sec * 0.6:
        warnings.append("too_short")
    if n / max(est, 1) > 3.2:
        warnings.append("reading_too_fast")
    return {"word_count": n, "est_duration_sec": est, "target_sec": target_sec, "wps": wps, "warnings": warnings, "ok": not warnings}


def _checked_moves(meta: dict, promised: int) -> list:
    """حرکت‌های آماده وقتی قسمت حرکتِ بدنی قول داده («سه حرکتِ کششی»)؛ وگرنه []. ورودی: متای نقش، تعدادِ قول؛ خروجی: list[moves.Tip]."""
    from instai.agents import moves

    if not (meta.get("language") or "fa").startswith("fa"):
        return []
    ep = meta.get("episode")
    title = " ".join(str(ep.get(k) or "") for k in ("title", "premise", "topic", "logline", "hook")) if isinstance(ep, dict) else str(ep or "")
    number = ep.get("number") if isinstance(ep, dict) else 0
    return moves.for_objective(title, promised or 3, f"{meta.get('series_title') or ''} {meta.get('premise') or ''}", seed=number if isinstance(number, int) else 0)


def _say_moves(script: dict, checked: list) -> None:
    """حرکتِ بدنی در فیلم‌نامه عیناً همان جملهٔ درستِ فهرست می‌شود (درجا)؛ اگر مدل آن‌ها را نگفته باشد، بینِ قلاب و پایان می‌نشینند. ورودی: فیلم‌نامه، حرکت‌ها."""
    from instai.ideabank.news import words_of

    blocks = script.get("blocks") or []
    if not checked or not blocks:
        return
    said = set()
    for b in blocks:
        heard = words_of(b.get("text"))
        share, tip = max(((len(words_of(t) & heard) / max(1, len(words_of(t))), t) for t in checked), key=lambda x: x[0])
        if share >= 0.55:
            b["text"] = str(tip)
            said.add(tip)
    if len(said) < len(checked):
        speaker = blocks[0].get("speaker") or ""
        middle = [{"speaker": speaker, "text": str(t)} for t in checked]
        script["blocks"] = [blocks[0], *middle, *(blocks[-1:] if len(blocks) > 1 else [])]
    script["points"] = [str(t) for t in checked]


def _show_what_is_said(storyboard: dict, style: str = "") -> int:
    """نما همان چیزی را نشان می‌دهد که گوینده می‌گوید (درجا): حرکتِ بدنیِ فهرست، و رشتهٔ ورزشیِ خبری که با نامِ منبع گفته می‌شود. خروجی: چند نما عوض شد."""
    from instai.agents import moves
    from instai.ideabank.news import picture_of, plain

    look, done = f", {style.strip()}" if (style or "").strip() else "", 0
    known = {plain(t): f"{moves._MAN} {p}" for _k, _parts, t, p, _guide in moves.MOVES}
    for scene in storyboard.get("scenes", []):
        for shot in scene.get("shots", []):
            said = plain(shot.get("narration"))
            picture = next((p for t, p in known.items() if said and (t.rstrip(".") in said or (len(said) > 25 and said.rstrip(".") in t))), "")
            if not picture and said.startswith("به گزارش"):
                picture = picture_of({"title": said}, shot.get("image_prompt") or "")
            if picture:
                shot["image_prompt"] = f"{picture}{look}, the whole subject in the frame, no text, no letters, no logos"
                shot["motion"] = moves.motion_in(picture)          # the checked movement's own steps; "" for a news picture
                done += 1
    return done


def scriptwriter(meta: dict, provider=None) -> AgentResult:
    """نقشِ فیلم‌نامه‌نویس: بلوک‌های روایت با قلاب و پایان؛ بازرسیِ زمان با `reading_stats`."""
    from instai.agents.promise import promised_points, promises_one

    target = int(meta.get("duration_sec") or 45)
    lang = (meta.get("language") or "fa")
    wps = WORDS_PER_SECOND["fa" if lang.startswith("fa") else "en"]
    ep_info = meta.get("episode")
    said = " ".join(str(x) for x in ([ep_info.get(k) or "" for k in ("title", "premise", "topic", "logline", "hook")] if isinstance(ep_info, dict)
                                                         else [ep_info or "", meta.get("premise") or ""]))
    promised = promised_points(said)
    system = _base_system("scriptwriter", meta) + (
        f"\nWrite ONE episode script of about {target} seconds of narration (about {int(target * wps)} words total at {wps} words/second). "
        "Start with a strong hook in the first block, keep sentences short and speakable, end with the episode's cliffhanger/CTA. "
        "'blocks' are consecutive spoken lines; 'speaker' is a character name or the narrator. Stay consistent with the continuity memory "
        "and the content rules. For explainers use only the given research claims; when experts still disagree about one, say so inside the sentence in plain spoken words; "
        "do not invent facts or sources, and without research claims never say that research, studies or experts have shown something. "
        "'text' holds ONLY the words that are spoken aloud: no notes, no brackets, no stage directions, no speaker name.")
    if len(meta.get("characters") or []) > 1 and not meta.get("claims"):      # گفت‌وگو: فقط شنیده می‌شود، پس هر جمله باید خودش روشن باشد
        system += ("\nThis is a scene between people. A listener who sees nothing must understand it: name the concrete thing (what, when, how much was hard) instead of «این» or «اون», every line answers the "
                   "line before it, each person wants something, and the turn of the story is shown by one clear fact, not by praise. Natural spoken language, whole sentences, no slogans.")
    if promised:                       # «سه عادت» قول است: خودِ عادت‌ها گفته می‌شوند، نه فقط تعریف از صفحه
        system += (f"\nThe episode PROMISES {promised} items. Say every one of them in its own block, by name and with what to do (not «چند نکتهٔ مفید»; advice removes one concrete reason why people fail at exactly this subject, it is never something only good in general), and list "
                   f"exactly those {promised} items in 'points'.")
    elif promises_one((ep_info.get("title") or "") if isinstance(ep_info, dict) else ep_info):           # «یک عادتِ کوچک» یعنی همان یکی، کامل؛ نه سه عادتِ گذرا (کپشنِ ۱۰۱ چغر در NMarketing)
        system += ("\nThe episode is about exactly ONE habit or tip. Name it once, then use the other blocks for the everyday moment it helps in, how to do it the first time "
                   "(where, with what), what to do on a day it is forgotten, and what gets easier after a while. Never add a second habit or tip.")
    checked = _checked_moves(meta, promised)
    if checked:                        # دستورِ بدنی را مدل حدس نمی‌زند
        system += ("\nCHECKED MOVES (correct instructions; each one is its own block, word for word, and no other movement is taught):\n" + "\n".join(f"- {t}" for t in checked))
    user = "Episode context:\n" + _j({k: meta.get(k) for k in ("series_title", "premise", "branch_point", "alternative_timeline", "episode",
                                                               "characters", "content_rules", "memory", "claims", "duration_sec",
                                                               "previous_summaries", "bible", "channel", "beats") if meta.get(k) not in (None, "", [])})

    def semantic(d: dict) -> list[str]:
        """بازرسیِ معنایی: مدتِ خواندنِ فیلم‌نامه در محدودهٔ مدتِ هدف باشد."""
        st = reading_stats(d, lang, target)
        errs = []
        if st["est_duration_sec"] > target * 1.6:
            errs.append(f"script is far too long ({st['word_count']} words, about {st['est_duration_sec']} s; target {target} s)")
        short = st["est_duration_sec"] < target * SHORT_SCRIPT
        if st["est_duration_sec"] < target * 0.4 or (short and asked["length"] < 1):      # متنِ نصفه یک بار پس فرستاده می‌شود؛ بارِ دوم اگر خیلی کوتاه نباشد پذیرفته است
            asked["length"] += 1
            errs.append(f"the script is too short: {st['word_count']} words are about {st['est_duration_sec']} s, the episode is {target} s. Write about {int(target * wps)} words. Keep the story and "
                        "the good lines, and add what a listener still misses: the concrete situation at the start, what exactly changed, how it is done step by step, and a real ending. No repetition, no filler")
        named = [p for p in d.get("points") or [] if str(p).strip()]
        if promised and len(named) < promised and not asked["points"]:
            asked["points"] = True             # one more try only: a small local model must not fail the whole episode for this
            errs.append(f"the episode promises {promised} items but 'points' names {len(named)}: say each item in its own block and list all {promised} in 'points'")
        return errs

    asked = {"points": False, "length": 0}
    res = call_json("script", schemas.SCRIPT, system=system, user=user, meta=meta, provider=provider, max_tokens=4000, semantic=semantic)
    res.data.setdefault("language", lang[:2])
    _say_moves(res.data, checked)
    for b in res.data["blocks"]:                       # یادداشت و دستورِ صحنه گفته نمی‌شود (agents/spoken.py)
        b["text"] = clean_line(b.get("text"), str(b.get("speaker") or ""))
    res.data["blocks"] = [b for b in res.data["blocks"] if b["text"]] or res.data["blocks"][:1]
    if res.data.get("hook"):
        res.data["hook"] = clean_line(res.data["hook"])
    for i, b in enumerate(res.data["blocks"], 1):
        b["id"] = i
    return res


# ------------------------------------------------------------------ researcher (two small steps; sources come from a fetcher)

def researcher_queries(meta: dict, provider=None) -> AgentResult:
    """نقشِ پژوهشگر: تا ۶ عبارتِ جست‌وجوی دانشنامه‌ای."""
    system = _base_system("researcher", meta) + "\nList up to 6 short search queries (encyclopedia style) to ground an explainer episode, and the key points it must cover."
    user = "Topic context:\n" + _j({k: meta.get(k) for k in ("topic", "series_title", "premise", "episode") if meta.get(k)})
    return call_json("research_queries", schemas.RESEARCH_QUERIES, system=system, user=user, meta=meta, provider=provider, max_tokens=800)


def researcher_claims(meta: dict, provider=None) -> AgentResult:
    """نقشِ راستی‌آزما: از روی منبع‌های شماره‌دار ادعاها و تشبیه‌ها را فقط با ارجاع به همان منبع‌ها می‌نویسد."""
    system = _base_system("researcher and fact-checker", meta) + (
        "\nFrom ONLY the numbered source extracts given, write the claims the episode may state. Mark each claim 'established' (clearly "
        "supported), 'contested' (sources disagree or it is a debated interpretation) or 'speculative'. List the supporting source ids. "
        "A claim without any source id must not be 'established'. Also give simple analogies and visual metaphors.")
    user = "Sources:\n" + _j(meta.get("sources") or []) + "\nTopic: " + str(meta.get("topic") or "")

    def transform(d: dict) -> dict:
        """ادعاهایی را که به منبعِ ناموجود ارجاع دارند «بی‌منبع» علامت می‌زند."""
        valid = {s["id"] for s in meta.get("sources") or []}
        for c in d.get("claims", []):
            c["source_ids"] = [i for i in c.get("source_ids", []) if i in valid]
            if not c["source_ids"] and c.get("stance") == "established":
                c["stance"] = "speculative"
        return d

    return call_json("research_claims", schemas.RESEARCH_CLAIMS, system=system, user=user, meta=meta, provider=provider, max_tokens=3000,
                     transform=transform)


# ------------------------------------------------------------------ storyboarder

def _norm(s: str) -> list[str]:
    """متن را به فهرستِ کلمه‌های ساده می‌کند."""
    return [w for w in (s or "").replace("،", " ").replace(".", " ").split() if w]


def coverage(script: dict, storyboard: dict) -> float:
    """چند درصد از کلماتِ گفته‌شدهٔ فیلم‌نامه در متنِ نماهای استوری‌بورد پوشش داده شده است."""
    spoken = _norm(" ".join(clean_line(b.get("text"), str(b.get("speaker") or "")) for b in script.get("blocks", [])))     # فیلم‌نامهٔ قدیمی شاید هنوز یادداشت داشته باشد
    if not spoken:
        return 1.0
    sb = _norm(" ".join(sh.get("narration", "") for sc in storyboard.get("scenes", []) for sh in sc.get("shots", [])))
    pool: dict[str, int] = {}
    for w in sb:
        pool[w] = pool.get(w, 0) + 1
    hit = 0
    for w in spoken:
        if pool.get(w, 0) > 0:
            pool[w] -= 1
            hit += 1
    return hit / len(spoken)


def normalize_storyboard(sb: dict, allowed: list[str]) -> dict:
    """حفاظ‌ها: تکنیک‌های بیرون از فهرستِ مجازِ صفحه با ارزان‌ترین تکنیکِ مجاز عوض می‌شوند.

    Guard rails: techniques outside the page's allowed list are replaced by the cheapest allowed one; durations clamped."""
    fallback = next((t for t in CHEAPEST_FIRST if t in allowed), "still_kenburns") if allowed else None
    for sc in sb.get("scenes", []):
        sc.setdefault("characters", [])
        for sh in sc.get("shots", []):
            if allowed and sh.get("technique") not in allowed:
                sh["technique"] = fallback
            sh["duration_sec"] = max(1.0, min(20.0, float(sh.get("duration_sec") or 4)))
            sh.setdefault("camera", {"move": "zoom_in", "intensity": 0.5})
            if "move" not in sh["camera"]:
                sh["camera"]["move"] = "zoom_in"
            sh.setdefault("speaker", "")
            sh["narration"] = clean_line(sh.get("narration"), str(sh.get("speaker") or ""))
    return sb


def storyboarder(meta: dict, provider=None) -> tuple[AgentResult, dict]:
    """`(نتیجهٔ عامل، info)` استوری‌بوردنویس.

    Returns (agent result, info). If the model's storyboard does not cover the script after retries, a deterministic
    storyboard is built from the script instead (info['fallback'] = True) so the pipeline never stalls on a weak model."""
    script = meta.get("script") or {}
    allowed = meta.get("allowed_techniques") or []
    system = _base_system("storyboarder", meta) + (
        "\nTurn the approved script into scenes and shots. Every spoken word of the script must appear in some shot's 'narration', in order. "
        "For each shot choose the CHEAPEST technique that looks right: still_kenburns (image + camera move), parallax_25d, puppet_2d "
        "(recurring character / cartoon presenter), motion_graphics (diagrams for explainers), wan_i2v (only for a few hero moments), "
        "wan_flf (transitions), talking_video (one real person looks into the camera and SPEAKS this shot's narration with their own mouth: for a greeting, a promise or the "
        "call to action, at most two per episode; image_prompt first says who the person is, then the place), three_d (the same talking presenter as a stylised 3D "
        "character), action (a fight, a chase or a hit in a drawn or anime film: the program itself draws the hero and the rival in fighting poses and adds speed lines, impact, lightning and "
        "camera; image_prompt says who fights whom, what they look like and where; 4 to 10 seconds). "
        f"The other shots are 2-8 seconds; image_prompt describes ONE {meta.get('frame') or 'vertical 9:16'} frame, "
        "in English, consistent with the visual style and the character appearance. It draws exactly what this line TALKS ABOUT: the person, the thing and the action that the line names, "
        "in the place where that happens in real life, so that somebody who watches without sound understands the line; never scenery, a city sight or a public place that the line does not "
        "talk about. Start it with the framing and change the framing from shot to shot (wide shot, waist-up, "
        "over the shoulder, close-up of hands or of the one object the line talks about), and always name a real place with two or three things in it; never a plain or "
        "simple background; every picture is drawn on its own by a painter who sees no other picture, so never write \"same as above\" or \"the same room\": describe the person and the place again; never signs, labels, posters or any written words in the picture, and never a book page, a document, a chart or a screen as the subject (its writing comes out as gibberish): show the thing itself. Do not write the name of a technique or an editing effect in the description. A person in the picture does ONE plain action that a single still photo can show: say what the hand holds and which thing it touches or points at; never an action that needs two containers, happens under or behind something, or only makes sense as a change over time. People look like real people: the colours of the page belong to clothes, objects and light, never to hair or skin. Show people, things and places, not a bare organ of the body unless the line itself is about that organ, and nothing disgusting. "
        "For every puppet_2d, wan_i2v or wan_flf shot also write 'motion': 12 to 35 "
        "English words that say what MOVES, starting from that picture: first the one action step by step, then a small living detail (breath, cloth, "
        "leaves, steam), last one gentle camera move. Do not describe the picture again in it.")
    if allowed:
        system += f"\nAllowed techniques for this page: {allowed}."
    script = with_ending(script)                         # دعوتِ آخر هم گفته می‌شود
    if script.get("blocks"):                             # یادداشت و دستورِ صحنه به استوری‌بوردنویس هم داده نمی‌شود
        script = {**script, "blocks": [{**b, "text": line} for b in script["blocks"] for line in [clean_line(b.get("text"), str(b.get("speaker") or ""))] if line]}
        meta = {**meta, "script": script}
    user = "Storyboard input:\n" + _j({k: meta.get(k) for k in ("script", "characters", "visual_style", "format", "duration_sec") if meta.get(k)})

    def semantic(d: dict) -> list[str]:
        """بازرسیِ معنایی: پوششِ فیلم‌نامه توسطِ استوری‌بورد کافی باشد."""
        cov = coverage(script, d)
        return [f"the shots' narration covers only {int(cov * 100)}% of the script; every script line must be spoken in some shot"] if cov < 0.85 else []

    info = {"fallback": False}
    try:
        res = call_json("storyboard", schemas.STORYBOARD, system=system, user=user, meta=meta, provider=provider, max_tokens=6000,
                        semantic=semantic, transform=lambda d: normalize_storyboard(d, allowed))
    except Exception as e:  # noqa: BLE001 - only AgentError means "weak output"; provider errors must propagate
        from .runner import AgentError

        if not isinstance(e, AgentError):
            raise
        data = shots_from_script(script, fmt=meta.get("format") or "custom", language=meta.get("language") or "fa", allowed=allowed,
                                 style=meta.get("visual_style") or "", characters=meta.get("characters") or [])
        res = AgentResult(data=normalize_storyboard(data, allowed), attempts=0, notes=["fallback: deterministic storyboard from the script"])
        info["fallback"] = True
        info["errors"] = e.errors
    info["spelled_out"] = spell_out(res.data)                            # «Same as above» وصفِ عکس نیست
    info["lines_back"] = restore_lines(res.data, script, meta.get("language") or "fa")      # جمله‌ای که مدل جا انداخته
    info["split"] = split_long(res.data)                                          # نمای پرحرف دو نما می‌شود؛ هر جمله تصویرِ خودش
    info["lines"] = share_lines(res.data, meta.get("language") or "fa")            # نمای بی‌گفتارِ وسطِ فیلم جملهٔ دومِ نمای پیش را می‌گیرد
    if (meta.get("language") or "fa").startswith("fa"):
        info["pictures_from_narration"] = _show_what_is_said(res.data, str(meta.get("visual_style") or ""))
    info["actors"] = actors_in_pictures(res.data, allowed)            # موشن‌گرافیک آدم نمی‌کشد
    people = director.direct(res.data, meta, provider)                # آدم‌های فیلم و یک عکسِ ساده برای هر جمله
    info["directed"] = people is not None
    if people is None:                                                # موشن‌گرافیک، حرکتِ ورزشی، آدمکِ خطی، یا مدل جواب نداد
        info["pictures_written"] = pictures.fill(res.data, meta, provider)             # وصفِ فارسیِ عکس (استوری‌بوردِ یدکی) را مدلِ عکس نمی‌فهمد
    for sc in res.data.get("scenes", []):
        for sh in sc.get("shots", []):
            sh["image_prompt"] = without_technique(sh.get("image_prompt") or "")
            if sh.get("motion"):
                sh["motion"] = no_puppets(without_writing(sh["motion"]), script)
            if sh.get("technique") != "motion_graphics":
                sh["image_prompt"] = plain_picture(natural(no_puppets(without_writing(sh.get("image_prompt") or ""), script), script), str(meta.get("visual_style") or ""))      # تابلو و خط در عکس همیشه درهم درمی‌آید
    info["alive"] = let_people_move(res.data, allowed)             # آدمِ در حالِ کار ویدیو می‌شود، نه عکسِ خشک
    info["framed"] = vary_framing(res.data)                        # تمام‌قد، نیم‌تنه، چهره؛ نه نُه قابِ یک‌شکل
    info["cast"] = cast.fix(res.data, meta, provider) if people is None else director.settle_cast(res.data, people, meta)             # همان شخصیت، همان ظاهر در همهٔ نماها
    if (meta.get("language") or "fa").startswith("fa"):
        for sh in (sh for sc in res.data.get("scenes", []) for sh in sc.get("shots", []) if sh.get("technique") != "motion_graphics"):
            sh["image_prompt"] = cast.extras(sh.get("image_prompt") or "")       # «a doctor» زنِ بی‌روسری کشیده نشود
    info["action"] = fights.settle(res.data, allowed)            # نبرد با موتورِ اکشن ساخته می‌شود، نه با مدلِ ویدیو
    info["rhythm"] = rhythm(res.data, meta.get("language") or "fa")
    info["motions"] = motions.fill(res.data, meta, provider)      # آنچه در هر نمای ویدیویی تکان می‌خورد
    return res, info


# ------------------------------------------------------------------ continuity manager

def continuity_manager(meta: dict, provider=None) -> AgentResult:
    """نقشِ مدیرِ پیوستگی: از فیلم‌نامه ورودی‌های حافظهٔ داستان (حقیقت، حالتِ شخصیت، رشتهٔ باز...) را بیرون می‌کشد."""
    system = _base_system("continuity manager", meta) + (
        "\nRead the finished episode script and the current story memory. Extract ONLY what the episode newly established: a one-paragraph "
        "episode summary, new facts, changed character states, relationship changes, timeline events, open threads (new, or "
        "status 'resolved' for threads this episode closes) and future goals. Do not repeat facts already in memory.")
    user = "Input:\n" + _j({k: meta.get(k) for k in ("episode", "script", "memory", "characters") if meta.get(k)})
    return call_json("continuity", schemas.CONTINUITY, system=system, user=user, meta=meta, provider=provider, max_tokens=2500)
