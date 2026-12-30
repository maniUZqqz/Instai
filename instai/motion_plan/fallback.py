"""برنامهٔ صحنهٔ قطعی: یک نمای موشن‌گرافیک فقط از روایتش (بدونِ مدل) برنامهٔ واقعی می‌گیرد: روایت در جمله/عبارت بریده، عددها و مرحله‌ها شناخته و مؤلفهٔ مناسب انتخاب می‌شود؛ زمان‌ها از تعدادِ کلمه‌ها. وقتی مدلِ متن در دسترس نیست و در آزمون‌ها استفاده می‌شود.

The deterministic scene plan: a motion-graphics shot gets a real plan from its NARRATION alone, with no model.

Used when no text model is reachable (and by the tests): the narration is cut into short chunks at sentence and clause ends; each chunk becomes the component
that fits it - a number => `stat`, a listing of three or more things => `list`, a sequence («first ... then ...») => `steps`, anything else => `kinetic_title` -
and the scenes share the shot's duration. The scene's `cues` (when each word is spoken) are estimated from the characters of the words inside the scene's
own span of the narration audio, exactly as InstAI times its subtitles.

Nothing is invented: every text on screen is a piece of the narration, and a number gets a `source` only when one of the episode's VERIFIED sources
contains it (otherwise specs.py marks the scene «example»).
"""
from __future__ import annotations

import re

from . import motionlib, said_numbers, specs, timeline

_DIG = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫٬", "01234567890123456789.,")
SENT_END = re.compile(r"(?<=[.!?؟…])\s+|\n+")
CLAUSE = re.compile(r"(?<=[،,؛;:])\s+")
NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*(%|٪|درصد|percent|per cent)?", re.I)
SEQ_FA = ("ابتدا", "اول", "سپس", "بعد", "پس از آن", "در نهایت", "آخر", "نهایتاً", "مرحله")
SEQ_EN = ("first", "then", "next", "after that", "finally", "step")
MAX_CHUNK_WORDS = 14
MIN_SCENE_S = 2.0


def _words(t: str) -> list:
    """متن را به کلمه‌ها تقسیم می‌کند."""
    return [w for w in re.split(r"\s+", t.strip()) if w]


def chunks(narration: str, *, max_words: int = MAX_CHUNK_WORDS) -> list:
    """تکه‌های کوتاهِ خواندنی.

    Short readable pieces: sentences first, a long sentence is cut after a comma, else at the word limit. A one-word tail is joined to the piece before."""
    text = re.sub(r"\s+", " ", (narration or "").replace("\r", "")).strip()
    if not text:
        return []
    out: list = []
    for sent in [s.strip() for s in SENT_END.split(text) if s.strip()]:
        parts = [sent]
        if len(_words(sent)) > max_words:
            parts = [p.strip() for p in CLAUSE.split(sent) if p.strip()]
        cur: list = []
        for p in parts:
            w = _words(p)
            if cur and len(cur) + len(w) > max_words:
                out.append(" ".join(cur))
                cur = []
            cur += w
            while len(cur) > max_words + 4:                 # a clause that is too long: cut at the word limit
                out.append(" ".join(cur[:max_words]))
                cur = cur[max_words:]
        if cur:
            if len(cur) == 1 and out:
                out[-1] += " " + cur[0]
            else:
                out.append(" ".join(cur))
    return out


def _clean(t: str, n: int) -> str:
    """متن را از فاصله و نشانه‌های انتهایی پاک و کوتاه می‌کند."""
    return re.sub(r"\s+", " ", t).strip(" \t\n.,،؛;:!؟?…")[:n]


def _is_year(num: str, unit: str) -> bool:
    """True اگر عدد یک سالِ چهاررقمیِ معقول است (نه یک مقدارِ آماری)."""
    return not unit and re.fullmatch(r"\d{4}", num) is not None and 1000 <= int(num) <= 2200


def _value(digits: str) -> str:
    """«30,000» ⇐ ‎30000‎ و «3,5» ⇐ ‎3.5‎."""
    return digits.replace(",", "" if re.fullmatch(r"\d{1,3}(,\d{3})+", digits) else ".")


#: واحدی که عددِ واژه‌ای را عددِ واقعی می‌کند: «ده ست» بله، «سه دلیل» نه
_UNITS = "ست تکرار دقیقه ثانیه ساعت روز هفته ماه سال نفر بار درصد کیلو کیلوگرم گرم لیتر لیوان قدم جلسه کالری".split()
_WORD_NUM = re.compile(r"(?<!\w)(" + "|".join(sorted((w for w, n in said_numbers._FA.items() if n >= 3), key=len, reverse=True)) + r")\s+(?=(?:" + "|".join(_UNITS) + r")(?!\w))")
_FA_NUM = re.compile(r"(?<!\w)(?:" + "|".join(said_numbers._FA) + r")(?!\w)")
_THOUSAND = re.compile(r"^\s*(?:هزار|thousand)(?!\w)", re.I)
_OVER = re.compile(r"(?:^|\s)(?:با\s+|و\s+|with\s+|and\s+)?(?:بیش\s+از|بیشتر\s+از|بالای|more\s+than|over)\s*$", re.I)
_JOIN = re.compile(r"^(?:با|و|از|with|and|from|of)?\s*$", re.I)
_RANGE = re.compile(r"\d\s*(?:تا|الی|to|-|–)\s*\d|(?:از\s+هر|out\s+of|of\s+every)\s+\d", re.I)
_PRONOUN = re.compile(r"^(?:اونا|اون‌ها|آن‌ها|آنها|این|اون|آن|ما|they|it|we|this)$", re.I)


def _facts(chunk: str) -> list[dict]:
    """عددهای یک جمله با آنچه پیش و پس از هر کدام گفته می‌شود: [{value, pct, plus, before, after}].

    The numbers of a sentence in reading order, each with its own words, so the card reads as the sentence: «برای حجم بیشتر، حداقل» / 10 / «ست در هفته».
    A range («۸ تا ۱۲») or a share («از هر ۱۰ نفر ۸ نفر») is not a big number: []."""
    text = chunk.translate(_DIG)
    if _RANGE.search(text):
        return []
    found = [(m.start(), m.end(), _value(m.group(1)), bool(m.group(2))) for m in NUM.finditer(text) if not _is_year(_value(m.group(1)), m.group(2) or "")]
    if not found:
        words = _WORD_NUM.findall(text)
        if len(words) != 1 or len(_FA_NUM.findall(text)) != 1:
            return []
        m = _WORD_NUM.search(text)
        found = [(m.start(1), m.end(1), str(said_numbers._FA[m[1]]), False)]
    out = []
    for i, (a, b, value, pct) in enumerate(found):
        rest = text[b:found[i + 1][0] if i + 1 < len(found) else len(text)]
        thousand = _THOUSAND.match(rest)
        if thousand and "." not in value:
            value, rest = str(int(value) * 1000), rest[thousand.end():]
        out.append({"value": value, "pct": pct, "plus": False, "before": text[:a] if i == 0 else "", "after": re.sub(r"^\s*(?:تا|عدد)\s+", "", rest)})
    for i, f in enumerate(out):
        lead = f["before"]
        if i:                                                                                 # «… بررسی کردن، با بیش از | ۳۰ هزار نفر»
            said = re.split(r"[،,؛;:]", out[i - 1]["after"])
            over = _OVER.search(out[i - 1]["after"])
            if over:
                out[i - 1]["after"], lead = out[i - 1]["after"][:over.start()], over[0]
            elif len(said) > 1 and _JOIN.match(said[-1].strip()):
                out[i - 1]["after"] = " ".join(said[:-1])
        if _OVER.search(lead):
            f["plus"] = True
            f["before"] = _OVER.sub("", f["before"])
    for i, f in enumerate(out):
        f["after"], f["before"] = _clean(re.sub(r"\s+(?:و|and)\s*$", "", f["after"]), 160), "" if i else _clean(f["before"], 160)
    return out


def _number_scene(chunk: str, sources) -> dict | None:
    """کارتِ عددِ یک جمله: یک عدد ⇒ عددِ بزرگ میانِ واژه‌های پیش و پسش؛ دو یا سه عدد ⇒ شمارنده. جمله‌ای که کارتش گنگ می‌شود ⇒ None.

    Before 1405/10/09 the whole sentence stood under its own number, so the viewer read the number twice and heard it once more."""
    facts = _facts(chunk)
    if not facts or len(facts) > 3:
        return None
    seen = [f["value"] for f in facts]
    if len(facts) == 1:
        f = facts[0]
        before = "" if _PRONOUN.match(f["before"]) else f["before"]
        if len(before) > 60 or not (f["after"] or before):
            return {"type": "stat", "value": f["value"][:24], "label": _clean(chunk, 160), **({"suffix": "%"} if f["pct"] else {})}
        sc = {"type": "stat", "value": f["value"][:24], "label": f["after"] or before}
        if before and f["after"]:
            sc["kicker"] = before
        if f["pct"] or f["plus"]:
            sc["suffix"] = "%" if f["pct"] else "+"
    else:
        labels = [f["after"] for f in facts]
        if len(set(labels)) < len(labels) or not all(labels) or max(map(len, labels)) > 60 or len(facts[0]["before"]) > 60:
            return None
        sc = {"type": "counter", "items": [{"value": f["value"][:24], "label": f["after"], **({"unit": "%" if f["pct"] else "+"} if f["pct"] or f["plus"] else {})} for f in facts]}
        if facts[0]["before"] and not _PRONOUN.match(facts[0]["before"]):
            sc["kicker"] = facts[0]["before"]
    src = {_source_for(v, sources) for v in seen}
    if len(src) == 1 and "" not in src:
        sc["source"] = src.pop()
    return sc


def _items(chunk: str):
    """«A، B و C» => [A, B, C] when there are 3 to 6 short items; else None."""
    t = _clean(chunk, 600)
    parts = re.split(r"\s*[،,;؛]\s*|\s+(?:و|and)\s+", t)
    parts = [_clean(p, 120) for p in parts if _clean(p, 120)]
    if 3 <= len(parts) <= 6 and all(len(_words(p)) <= 6 for p in parts) and max(len(_words(p)) for p in parts) >= 1:
        return parts
    return None


def _is_sequence(chunk: str, lang: str) -> bool:
    """True اگر تکه یک توالیِ مرحله‌ای (سپس، بعد، ...) است."""
    low = chunk.lower()
    marks = SEQ_FA if lang == "fa" else SEQ_EN
    return sum(1 for m in marks if m in low) >= 2


def _steps(chunk: str, lang: str):
    """مرحله‌ها را از یک توالی جدا می‌کند."""
    seps = r"(?:سپس|بعد از آن|بعد|در نهایت|و آخر)" if lang == "fa" else r"(?:then|next|after that|finally)"
    parts = [_clean(p, 60) for p in re.split(seps, chunk, flags=re.I)]
    parts = [re.sub(r"^(?:ابتدا|اول|first)\s*", "", p, flags=re.I).strip() for p in parts if p]
    parts = [p for p in parts if p]
    return [{"title": p} for p in parts[:5]] if 2 <= len(parts) <= 5 else None


def estimate_cues(text: str, span: float, *, start: float = 0.05) -> list:
    """زمان‌بندیِ واژه‌ها درونِ یک صحنه، به ثانیهٔ محلیِ صحنه.

    Word timings inside a scene, scene-local seconds: the words are said from `start` on, for `span` seconds, and characters weigh the time a word takes
    (the way InstAI times its subtitles)."""
    words = _words(text)
    if not words or span <= 0:
        return []
    usable = max(0.2, span * 0.92)
    weights = [len(w) + 1 for w in words]
    total = float(sum(weights))
    t, out = max(0.0, start), []
    for w, k in zip(words, weights):
        d = usable * k / total
        out.append({"w": w[:40], "s": round(t, 3), "e": round(t + d, 3)})
        t += d
    return out


def _source_for(num: str, sources) -> str:
    """عنوانِ یک منبعِ راستی‌آزمایی‌شده که متنش خودِ این عدد را دارد (وگرنه «»).

    The title of a VERIFIED source whose own text contains this number (else ''): the only way a number on screen is not an example."""
    for s in sources or []:
        body = re.sub(r"(?<=\d)[, ](?=\d{3}(?!\d))", "", str(s.get("extract") or "").translate(_DIG))
        if num and re.search(rf"(?<![\d.]){re.escape(num)}(?![\d])", body):
            return str(s.get("title") or "")[:160]
    return ""


def _scene_for(chunk: str, idx: int, count: int, *, lang: str, prev: str, sources) -> dict:
    """برای یک تکهٔ روایت مؤلفهٔ مناسب (عدد، مراحل، فهرست، عنوان ...) را انتخاب و صحنه را می‌سازد."""
    text = _clean(chunk, 140)
    number = _number_scene(chunk, sources) if len(_words(chunk)) <= 18 and prev not in ("stat", "counter") else None
    if number:
        return number
    if _is_sequence(chunk, lang):
        st = _steps(chunk, lang)
        if st:
            return {"type": "steps", "steps": st}
    items = _items(chunk)
    if items and prev != "list":
        return {"type": "list", "items": items, "numbered": False}
    sc = {"type": "kinetic_title", "text": text}
    if idx == 0 and count > 1:
        sc["camera"] = {"move": "push-in", "amount": 0.35}
    return sc


def _allocate(chunk_list: list, total: float) -> list:
    """ثانیه‌های هر صحنه، به نسبتِ مدتِ گفتنِ واژه‌هایش.

    The seconds of each scene, in proportion to how long its words take to say; at least MIN_SCENE_S each (fewer scenes when the shot is too short)."""
    w = [max(1, sum(len(x) + 1 for x in _words(c))) for c in chunk_list]
    s = float(sum(w))
    return [max(MIN_SCENE_S, total * x / s) for x in w]


def _merge_to_fit(chunk_list: list, total: float) -> list:
    """وقتی شات نمی‌تواند به هر تکه MIN_SCENE_S ثانیه بدهد صحنه‌ها کمتر می‌شوند.

    Fewer scenes when the shot cannot give every chunk MIN_SCENE_S seconds."""
    cl = list(chunk_list)
    while len(cl) > 1 and total / len(cl) < MIN_SCENE_S + 0.25:
        i = min(range(len(cl) - 1), key=lambda k: len(cl[k]) + len(cl[k + 1]))
        cl[i:i + 2] = [cl[i] + " " + cl[i + 1]]
    return cl


def make_plan(narration: str, duration: float, *, lang: str = "fa", style: str = "", theme: str = "", size: str = "vertical", series: dict | None = None,
              platform: str = "", sources=None, fps: int = 30, kit: dict | None = None, captions: bool = False, allowed_sources=None) -> dict:
    """یک طرحِ معتبر که مجموعِ طولش `duration` ثانیه (طولِ واقعیِ شات) است و متن‌هایش تکه‌هایی از روایت‌اند.

    A validated plan whose total length is `duration` seconds (the shot's real length) and whose texts are pieces of `narration`.
    An empty narration gives one `kinetic_title` of the episode title (or the series name); nothing at all => SpecError."""
    kit = kit or timeline.kit_of({"style": style, "theme": theme})
    cl = chunks(narration)
    duration = max(1.0, float(duration or 4.0))
    ser = series or {}
    if not cl:
        text = _clean(str(ser.get("episode_title") or ser.get("title") or ""), 140)
        if not text:
            raise specs.SpecError("برای ساختن طرح، گفتار یا عنوانی لازم است.", "A narration or a title is needed to make a plan.")
        raw = [{"type": "kinetic_title", "text": text, "duration": duration}]
        return specs.normalize_spec({"style": style, "theme": theme, "size": size, "lang": lang, "fps": fps, "series": ser, "platform": platform, "scenes": raw},
                                    max_total=max(duration + 1, specs.MAX_TOTAL_S), allowed_sources=allowed_sources, kit=kit)
    cl = _merge_to_fit(cl, duration)[: specs.MAX_SCENES]
    scenes, prev = [], ""
    for i, c in enumerate(cl):
        sc = _scene_for(c, i, len(cl), lang=lang, prev=prev, sources=sources)
        sc["narration"] = c[: specs.MAX_NARRATION]
        scenes.append(sc)
        prev = sc["type"]
    # the plan's total = the shot's duration: the transitions overlap, so the scenes are a little longer than the shot; iterate the factor
    secs = _allocate(cl, duration)
    spec = {"style": style, "theme": theme, "size": size, "lang": lang, "fps": fps, "series": ser, "platform": platform}
    if captions:
        spec["captions"] = {"on": True, "position": "lower"}
    for _ in range(4):
        for sc, d in zip(scenes, secs):
            sc["duration"] = round(max(specs.MIN_SCENE_S - 1.0, d), 2)
        tot = timeline.total_seconds({**spec, "scenes": scenes}, kit)
        if abs(tot - duration) < 0.06:
            break
        secs = [max(MIN_SCENE_S, d * duration / max(0.1, tot)) for d in secs]
    # word timings: each scene owns the span of the narration audio that its words take (the same proportion as the allocation)
    tl = timeline.compute({**spec, "scenes": scenes}, kit=kit)
    fps_ = tl["fps"]
    weights = [max(1, sum(len(x) + 1 for x in _words(c))) for c in cl]
    tot_w = float(sum(weights))
    spoken = 0.0
    for sc, c, w, fr, st in zip(scenes, cl, weights, tl["frames"], tl["starts"]):
        span = duration * w / tot_w
        local = spoken - st / fps_                                  # when this piece starts being said, counted from the start of ITS scene
        sc["cues"] = estimate_cues(c, min(span, fr / fps_), start=max(0.05, local + 0.05))
        spoken += span
    return specs.normalize_spec({**spec, "scenes": scenes}, max_total=max(duration + 2, specs.MAX_TOTAL_S), allowed_sources=allowed_sources, kit=kit)


__all__ = ["make_plan", "chunks", "estimate_cues", "motionlib"]
