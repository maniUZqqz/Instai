"""شکلِ داده‌ی «هویتِ کانال» و نرمال‌سازیِ آن: همیشه کامل، با نوع‌های درست و در بازهٔ مجاز؛ کلیدِ ناشناخته می‌افتد. `DEFAULTS` پیش‌فرض، `normalize(data)` نرمال‌سازی، و فهرستِ گزینه‌ها (نوعِ هدف، ریتم، قاعدهٔ شخصیت‌ها، نوعِ «هرگز نکن»، سخت‌گیریِ محافظ) با برچسبِ فارسی/انگلیسی برای رابط.

The shape of the channel-identity data and its normalisation: always complete, correctly typed and in range; unknown keys are dropped.
"""
from __future__ import annotations

import copy
import re
from typing import Any

from instai.voicetone import catalog as tone_catalog
from instai.production import shape

# (key, fa, en) option lists shown on the screen
GOAL_TYPES = [("grow", "رشدِ مخاطب", "Grow the audience"), ("educate", "آموزش", "Educate"), ("entertain", "سرگرمی", "Entertain"),
              ("inspire", "الهام و انگیزه", "Inspire"), ("sell", "فروش / معرفیِ محصول", "Sell / promote"), ("community", "ساختنِ جامعه", "Build a community"),
              ("brand", "ساختنِ برند", "Build a brand")]
PACES = [("slow", "آرام", "Slow"), ("medium", "متوسط", "Medium"), ("fast", "تند", "Fast")]
CHAR_RULES = [("only_cast", "فقط شخصیت‌های همین فهرست", "Only the characters in this list"), ("mostly", "بیشترِ وقت همین‌ها", "Mostly these"), ("free", "آزاد", "Free")]
NEVER_KINDS = [("topic", "موضوع", "Topic"), ("word", "واژه یا عبارت", "Word or phrase"), ("visual", "تصویر و سبک", "Visual"), ("claim", "ادعا", "Claim"),
               ("format", "قالب", "Format")]
STRICTNESS = [("warn", "فقط هشدار بده", "Warn only"), ("block", "تأییدِ قسمتِ متخلف را نگیر", "Do not allow approving an item that breaks a rule")]
WEEKDAYS = ["sat", "sun", "mon", "tue", "wed", "thu", "fri"]

DEFAULTS: dict[str, Any] = {
    "goal": {"type": "grow", "statement": "", "success": ""},
    "niche": {"statement": "", "topics_in": [], "topics_out": [], "keywords": []},
    "audience": {"who": "", "age": "", "level": "", "needs": ""},
    "pillars": [],
    "visual": {"style_key": "", "realism": "", "palette": [], "aspect_ratio": "9:16", "motifs": [], "avoid": []},
    "animation": {"techniques": [], "pace": "medium", "hook_sec": 3, "notes": ""},
    "characters": {"cast": [], "rule": "mostly", "narrator": ""},
    "voice": {"emotion": "neutral", "intensity": 0.6, "allowed": [], "speed": 1.0, "follow_script": False, "sync": True},
    "rhythm": {"per_week": 3, "days": [], "time": "", "length_min": 15, "length_max": 60, "tolerance_days": 1},
    "never": [],
    "language": {"primary": "fa", "languages": ["fa"]},
    "cta": {"required": False, "text": ""},
    "hashtags": {"max": 8, "required": [], "banned": []},
    "guard": {"strictness": "warn", "threshold": 70},
}
MAX_ITEMS = {"topics_in": 40, "topics_out": 40, "keywords": 60, "palette": 12, "motifs": 20, "avoid": 20, "techniques": 12, "cast": 20, "allowed": 14,
             "pillars": 8, "never": 40, "required": 12, "banned": 20, "days": 7}


def default_data() -> dict:
    """رونوشتِ هویتِ خالیِ پیش‌فرض."""
    return copy.deepcopy(DEFAULTS)


def _s(v: Any, n: int = 400) -> str:
    """رشتهٔ پاک‌شده و کوتاه‌شده (None ⇐ تهی)."""
    return "" if v is None else re.sub(r"[ \t\r\f\v]+", " ", str(v)).strip()[:n]


def _list(v: Any, n: int, item: int = 80) -> list[str]:
    """فهرستِ رشته‌های یکتا و پاک‌شده (می‌پذیرد فهرست یا متنِ جداشده با ویرگول / خط)."""
    if isinstance(v, str):
        v = re.split(r"[,،\n;؛]+", v)
    out: list[str] = []
    for x in v if isinstance(v, (list, tuple)) else []:
        t = _s(x, item)
        if t and t not in out:
            out.append(t)
    return out[:n]


def _num(v: Any, lo: float, hi: float, default: float) -> float:
    """عدد در بازه؛ نامعتبر ⇐ پیش‌فرض."""
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return default if x != x else max(lo, min(hi, x))


def _enum(v: Any, options: list[tuple], default: str) -> str:
    """مقدار باید یکی از کلیدهای گزینه‌ها باشد."""
    return v if v in [o[0] for o in options] else default


def _pillar_key(title: str, taken: set[str]) -> str:
    """کلیدِ پایدار و یکتا برای یک ستون (p1، p2، ...)."""
    i = 1
    while f"p{i}" in taken:
        i += 1
    return f"p{i}"


def normalize_pillars(v: Any) -> list[dict]:
    """ستون‌ها: `{key, title, share, keywords, note}`؛ بدونِ عنوان حذف می‌شود؛ سهم‌ها اگر همه صفر بودند مساوی می‌شوند و در غیر این صورت جمعشان ۱۰۰ می‌شود.

    Pillars: rows without a title are dropped; shares are scaled to sum to 100 (equal when all are zero)."""
    rows, taken = [], set()
    for p in v if isinstance(v, list) else []:
        if isinstance(p, str):
            p = {"title": p}
        if not isinstance(p, dict) or not _s(p.get("title"), 80):
            continue
        key = _s(p.get("key"), 40)
        if not key or key in taken:
            key = _pillar_key(p["title"], taken)
        taken.add(key)
        rows.append({"key": key, "title": _s(p["title"], 80), "share": _num(p.get("share"), 0, 100, 0.0), "keywords": _list(p.get("keywords"), 20, 40),
                     "note": _s(p.get("note"), 200)})
    rows = rows[:MAX_ITEMS["pillars"]]
    if rows:
        total = sum(r["share"] for r in rows)
        for r in rows:
            r["share"] = round(100.0 / len(rows), 1) if total <= 0 else round(r["share"] * 100.0 / total, 1)
        drift = round(100.0 - sum(r["share"] for r in rows), 1)           # rounding: the last pillar takes the remainder so the sum is exactly 100
        rows[-1]["share"] = round(rows[-1]["share"] + drift, 1)
    return rows


# words that only phrase a rule («... را هرگز نکن», «never claim ...»): they are not what the guard looks for in an episode
RULE_STOP = ("هرگز هیچ هیچوقت هیچگاه نکن نکنید نباید نگو نگویید ننویس ننویسید نیاور نیاورید نشان نده ندهید نزن نزنید استفاده ادعا ادعای ادعاهای درباره "
             "دربارهی مطلب مطالب موضوع موضوعات محتوا محتوای حرف صحبت گفتن نوشتن کردن کنیم کنید بگو بگویید چیزی کسی هرگونه هیچگونه "
             "never dont don't do not no avoid claim claims claiming about any use using mention say saying talk post posts content").split()


def rule_terms(text: str) -> list[str]:
    """واژه‌های کلیدیِ متنِ یک قاعدهٔ بلند (بدونِ واژه‌های «هرگز / نکن / ادعا ...» و حرف‌های ربط)، به ترتیب و بی‌تکرار.

    The key words of a long rule's text (without the rule-phrasing words and stop words), in order, unique."""
    from . import texts

    stop = {texts.fold(w) for w in RULE_STOP}
    return list(dict.fromkeys(w for w in texts.words_of(text, min_len=3) if w not in stop))


MAX_SENTENCE_TERMS = 4          # a rule with more key words than this cannot be checked by «all of them in one sentence» (it would never match): it needs search words


def never_check(r: dict) -> tuple[str, list[str]]:
    """این قاعده چگونه سنجیده می‌شود: `("words", [])` = هرکدام از واژه‌های جست‌وجو؛ `("sentence", واژه‌ها)` = همهٔ واژه‌های کلیدیِ خودِ قاعده در یک جمله
    (قاعدهٔ بلندِ بی‌واژه، ۱ تا ۴ واژهٔ کلیدی)؛ `("none", [])` = سنجیدنی نیست و باید واژهٔ جست‌وجو بگیرد (بازبینیِ 0.26.0: پیش‌تر بی‌صدا رها می‌شد).

    How a rule is checked: ("words", []) = any of its search words; ("sentence", terms) = ALL key words of the rule's own text inside one sentence (a long rule without search
    words, 1 to 4 key words); ("none", []) = it cannot be checked and needs search words (it used to be skipped silently)."""
    if r.get("words"):
        return "words", []
    terms = rule_terms(r.get("text", ""))
    if 1 <= len(terms) <= MAX_SENTENCE_TERMS:
        return "sentence", terms
    return "none", []


def normalize_never(v: Any) -> list[dict]:
    """قاعده‌های «هرگز نکن»: `{id, kind, text, words, check, auto_words}`؛ `words` واژه‌هایی که در متنِ قسمت جست‌وجو می‌شود (قاعدهٔ کوتاهِ واژه/موضوع: خودِ متن)؛
    `check` و `auto_words` را همین‌جا از نو حساب می‌کند (ورودیِ کاربر برایشان پذیرفته نمی‌شود): ببینید `never_check`.

    Never-do rules. `check` / `auto_words` are always recomputed here (never taken from the client): see `never_check`."""
    rows, taken = [], set()
    for r in v if isinstance(v, list) else []:
        if isinstance(r, str):
            r = {"text": r}
        if not isinstance(r, dict) or not _s(r.get("text"), 200):
            continue
        rid = _s(r.get("id"), 20)
        if not rid or rid in taken:
            i = 1
            while f"n{i}" in taken:
                i += 1
            rid = f"n{i}"
        taken.add(rid)
        kind = _enum(r.get("kind"), NEVER_KINDS, "topic")
        words = _list(r.get("words"), 12, 40)
        if not words and kind in ("word", "topic") and len(_s(r["text"], 200).split()) <= 3:
            words = [_s(r["text"], 40)]                      # a short rule is its own search word
        row = {"id": rid, "kind": kind, "text": _s(r["text"], 200), "words": words}
        row["check"], row["auto_words"] = never_check(row)
        rows.append(row)
    return rows[:MAX_ITEMS["never"]]


def unchecked_rules(d: dict) -> list[dict]:
    """قاعده‌هایی که محافظ نمی‌تواند بسنجد (`check == "none"`): `[{id, text}]`؛ رابط و گزارش‌ها برایشان هشدار می‌دهند."""
    return [{"id": r["id"], "text": r["text"]} for r in d.get("never", []) if r.get("check") == "none"]


def normalize(data: Any) -> dict:
    """هویتِ ورودی را کامل و امن می‌کند (نوع‌ها، بازه‌ها، گزینه‌ها، یکتایی). همیشه دیکشنریِ کاملِ `DEFAULTS` برمی‌گرداند.

    Make an incoming identity complete and safe (types, ranges, options, uniqueness); the result always has every key of `DEFAULTS`."""
    d = data if isinstance(data, dict) else {}
    g, ni, au, vi, an = (d.get(k) if isinstance(d.get(k), dict) else {} for k in ("goal", "niche", "audience", "visual", "animation"))
    ch, vo, rh, la, cta, ht, gu = (d.get(k) if isinstance(d.get(k), dict) else {} for k in ("characters", "voice", "rhythm", "language", "cta", "hashtags", "guard"))
    langs = [x for x in _list(la.get("languages"), 2, 4) if x in ("fa", "en")] or ["fa"]
    primary = la.get("primary") if la.get("primary") in langs else langs[0]
    lo = int(_num(rh.get("length_min"), 5, 600, 15))
    hi = int(_num(rh.get("length_max"), 5, 600, 60))
    if hi < lo:
        lo, hi = hi, lo
    out = {
        "goal": {"type": _enum(g.get("type"), GOAL_TYPES, "grow"), "statement": _s(g.get("statement"), 400), "success": _s(g.get("success"), 300)},
        "niche": {"statement": _s(ni.get("statement"), 400), "topics_in": _list(ni.get("topics_in"), MAX_ITEMS["topics_in"]),
                  "topics_out": _list(ni.get("topics_out"), MAX_ITEMS["topics_out"]), "keywords": _list(ni.get("keywords"), MAX_ITEMS["keywords"], 40)},
        "audience": {"who": _s(au.get("who"), 300), "age": _s(au.get("age"), 60), "level": _s(au.get("level"), 80), "needs": _s(au.get("needs"), 300)},
        "pillars": normalize_pillars(d.get("pillars")),
        "visual": {"style_key": _s(vi.get("style_key"), 80), "realism": _s(vi.get("realism"), 40), "palette": [c for c in _list(vi.get("palette"), MAX_ITEMS["palette"], 9) if re.fullmatch(r"#[0-9a-fA-F]{3,8}", c)],
                   "aspect_ratio": _enum(vi.get("aspect_ratio"), [(a,) for a in shape.ASPECTS], shape.DEFAULT), "motifs": _list(vi.get("motifs"), MAX_ITEMS["motifs"]),
                   "avoid": _list(vi.get("avoid"), MAX_ITEMS["avoid"])},
        "animation": {"techniques": _list(an.get("techniques"), MAX_ITEMS["techniques"], 30), "pace": _enum(an.get("pace"), PACES, "medium"),
                      "hook_sec": int(_num(an.get("hook_sec"), 1, 10, 3)), "notes": _s(an.get("notes"), 300)},
        "characters": {"cast": _list(ch.get("cast"), MAX_ITEMS["cast"], 120), "rule": _enum(ch.get("rule"), CHAR_RULES, "mostly"), "narrator": _s(ch.get("narrator"), 120)},
        "voice": {"emotion": tone_catalog.canonical(vo.get("emotion")) or "neutral", "intensity": round(_num(vo.get("intensity"), 0, 1, 0.6), 2),
                  "allowed": [k for k in dict.fromkeys(tone_catalog.canonical(x) for x in _list(vo.get("allowed"), MAX_ITEMS["allowed"], 30)) if k],
                  "speed": round(_num(vo.get("speed"), 0.6, 1.6, 1.0), 2), "follow_script": bool(vo.get("follow_script", False)), "sync": bool(vo.get("sync", True))},
        "rhythm": {"per_week": int(_num(rh.get("per_week"), 1, 21, 3)), "days": [x for x in _list(rh.get("days"), 7, 3) if x in WEEKDAYS],
                   "time": _s(rh.get("time"), 5) if re.fullmatch(r"\d{1,2}:\d{2}", _s(rh.get("time"), 5)) else "", "length_min": lo, "length_max": hi,
                   "tolerance_days": int(_num(rh.get("tolerance_days"), 0, 7, 1))},
        "never": normalize_never(d.get("never")),
        "language": {"primary": primary, "languages": langs},
        "cta": {"required": bool(cta.get("required", False)), "text": _s(cta.get("text"), 200)},
        "hashtags": {"max": int(_num(ht.get("max"), 0, 30, 8)), "required": _list(ht.get("required"), MAX_ITEMS["required"], 40),
                     "banned": _list(ht.get("banned"), MAX_ITEMS["banned"], 40)},
        "guard": {"strictness": _enum(gu.get("strictness"), STRICTNESS, "warn"), "threshold": int(_num(gu.get("threshold"), 30, 100, 70))},
    }
    if out["voice"]["allowed"] and out["voice"]["emotion"] not in out["voice"]["allowed"]:
        out["voice"]["allowed"].insert(0, out["voice"]["emotion"])         # the default emotion is always allowed
    return out


def is_blank(data: dict) -> bool:
    """True اگر هویت عملاً خالی است (نه هدف، نه زمینه، نه ستون، نه قاعده): در این حالت محافظ و پرامپت‌ها چیزی نمی‌افزایند.

    True when the identity says nothing (no goal, niche, pillar or rule): the guard and the prompts then add nothing."""
    d = normalize(data)
    return not (d["goal"]["statement"] or d["niche"]["statement"] or d["niche"]["topics_in"] or d["niche"]["keywords"] or d["pillars"] or d["never"]
                or d["visual"]["style_key"] or d["characters"]["cast"])


def public_options() -> dict:
    """گزینه‌های رابط: `{goal_types, paces, char_rules, never_kinds, strictness, weekdays}` هرکدام `[{key, fa, en}]`."""
    def rows(opts):
        """فهرستِ سه‌تایی ⇐ دیکشنری."""
        return [{"key": k, "fa": fa, "en": en} for k, fa, en in opts]
    return {"goal_types": rows(GOAL_TYPES), "paces": rows(PACES), "char_rules": rows(CHAR_RULES), "never_kinds": rows(NEVER_KINDS), "strictness": rows(STRICTNESS),
            "weekdays": WEEKDAYS}
