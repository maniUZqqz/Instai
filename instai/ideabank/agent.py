"""تولیدکنندهٔ ایده: یک فراخوانیِ اعتبارسنجی‌شده که برای یک دسته ایده‌های تازهٔ بانک (فارسی + انگلیسی) می‌نویسد به سبکِ ایده‌هایی که مالک پسندیده. مانندِ نقش‌های agents: یک `call_json` و دیکشنریِ ساده. فراخوان: jobs/handlers/ideas.py.

The idea generator: one validated model call that writes NEW bank ideas (Persian + English) for a category, in the spirit of the ones the owner liked.

Same rules as the other agent roles: one `call_json`, plain dicts out, nothing touches the database here (`bank.add_generated` saves them).
Registers a deterministic output for the fake text provider so tests, demo mode and a PC without a text model still work.
"""
from __future__ import annotations

import json
import re

from instai.agents.runner import AgentResult, call_json
from instai.agents.schemas import _arr, _s
from instai.providers import fake

from . import news as real_news
from .seed_base import CATEGORIES

KINDS = ["story", "explainer", "character"]
IDEA = {
    "type": "object", "required": ["title_fa", "title_en", "logline_fa", "logline_en", "hook_fa", "hook_en"],
    "properties": {
        "title_fa": _s(1, maxLength=160), "title_en": _s(1, maxLength=160), "logline_fa": _s(1, maxLength=600), "logline_en": _s(1, maxLength=600),
        "hook_fa": _s(1, maxLength=300), "hook_en": _s(1, maxLength=300), "kind": {"type": "string"}, "tags": _arr({"type": "string"}, maxItems=8),
        "points_fa": _arr({"type": "string"}, maxItems=4), "points_en": _arr({"type": "string"}, maxItems=4), "news": {"type": "integer"},
    },
}
IDEAS = {"type": "object", "required": ["ideas"], "properties": {"ideas": _arr(IDEA, minItems=1, maxItems=12)}}

CATEGORY_GUIDE = {
    "psychology": "Explain ONE well-documented psychological effect or bias per idea (kind=explainer). Never invent studies, numbers or quotes.",
    "personal_development": "Practical, honest self-development ideas (kind=explainer or story). No miracle promises, no medical claims.",
    "economy": "Explain ONE economic concept per idea with an everyday example (kind=explainer). Use made-up example numbers only, never real statistics.",
    "success": "Stories or explainers about effort, failure, focus and luck (kind=story or explainer). Made-up characters only; no real people.",
    "business": "Small-business and startup lessons told as short stories or explainers. Made-up businesses only; no real brands or figures.",
    "mystery": "Original mystery / sci-fi / thriller premises for a short mini-series (kind=story). A strange rule, a personal stake and an unanswered question. Made-up people only.",
}


#: چند عنوانِ موجود به مدل گفته شود؛ با فهرستِ بلند مدلِ کوچک همان عنوان‌ها را رونویسی می‌کند (تکراری را `semantic` و `add_generated` می‌اندازند)
TITLES_LIMIT = 16
#: جملهٔ کامل با فعل تمام می‌شود؛ «تنظیمِ فشارِ آب» عنوان است، نه نکته
_VERB_END = re.compile(r"(?:ید|ند|[^ا]د|ست|یم|کن|نکن|باش|نباش|بگذار|نگذار|بنویس|بگیر|ببین|بزن|برو|بردار|بپرس|بشمار)[.!؟»)\s]*$")
#: شعار و برچسب به‌جای خودِ نکته
_NOT_A_POINT = re.compile(r"^(?:نکات|چند نکته|معرفی|بررسی|آشنایی با|راهنمای|اهمیت|فواید)(?!\w)|مهم (?:است|هست)|ضروری است|باید شامل|تلاش (?:کنید|کن)|انگیزه|بلندپروازانه|نقاط قوت|ایمان داشته|نگرش مثبت|موفقیت|کمک می ?کند|تحقیق کنید|(?:منابع|منبع) معتبر|به دنبال .{2,40} باشید|آمادگی داشته باش|(?:مرتب|منظم)ا? (?:بررسی|دنبال) کنید|گفت ?و ?گو کنید|گفتگو کنید|شرایط بازار")


#: عبارتِ توخالی در قلاب («… کلیدِ موفقیت است»): پرامپت منعش می‌کند، مدلِ کوچک باز می‌نویسد. همان قاعدهٔ `apps/ideabank/generator.py` در NM ۴٫۵۳
_HOLLOW = re.compile(r"کلید (?:موفقیت|طلایی|رسیدن)|با ما همراه|همین (?:امروز|الان|حالا) شروع|جزئیات بیشتر|دنیای جدید|تجربه ?ای متفاوت")
_COUNT_FA = {2: "دو", 3: "سه"}
#: نتیجهٔ بازی («4-0» ⇐ «۴ بر ۰») و عددِ تنها؛ عددِ چسبیده به لاتین (GPT4، 1080p) کدِ فنی است و دست نمی‌خورد
_SCORE = re.compile(r"(?<![0-9A-Za-z۰-۹./-])([0-9۰-۹]{1,2})\s*[-–]\s*([0-9۰-۹]{1,2})(?![0-9A-Za-z۰-۹./-])")
_NUMBER = re.compile(r"(?<![0-9A-Za-z./_#])(?<![A-Za-z]-)[0-9]+(?![0-9A-Za-z/_])")
_AGENT_NOUN = re.compile(r"(?<=[آ-ی]) کننده(?=[\s،.؛:!؟«»)]|\u200c|$)")
_FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def polish(text: str, score: bool = False) -> str:
    """ویرایشِ آخرِ جملهٔ فارسیِ مدل: عددِ لاتین فارسی می‌شود و «خیره کننده» ⇐ «خیره‌کننده». ورودی: متن، score (فقط در ایدهٔ خبری: «4-0» ⇐ «۴ بر ۰»)؛
    خروجی: متن. / Last touch on a Persian sentence of the model."""
    t = _SCORE.sub(r"\1 بر \2", text) if score else text
    t = _NUMBER.sub(lambda m: m.group(0).translate(_FA_DIGITS), t)
    return _AGENT_NOUN.sub("\u200cکننده", t)


def points_of(raw, fa: bool = True) -> list[str]:
    """نکته‌های خودِ محتوا از جوابِ مدل: دو تا سه جملهٔ کامل؛ کمتر ⇒ خالی (پرسشِ بی‌جواب نکته نیست). ورودی: فهرستِ خام، فارسی یا انگلیسی؛ خروجی: list[str]."""
    raw = [raw] if isinstance(raw, str) else raw if isinstance(raw, list) else []
    rows = [re.sub(r"\s+", " ", line).strip().lstrip("•*-–0123456789۰۱۲۳۴۵۶۷۸۹.) ").strip() for p in raw if isinstance(p, str) for line in p.split("\n")]
    good = [p[:130] for p in rows if len(p.split()) >= 5 and not p.rstrip(" .»)").endswith(("؟", "?")) and (not fa or (_VERB_END.search(real_news.plain(p)) and not _NOT_A_POINT.search(real_news.plain(p))))]
    return good[:3] if len(good) >= 2 else []


def _with_points(text: str, points: list[str]) -> str:
    """توضیح + نکته‌ها، هر نکته در یک سطر (همه‌جا همین متن خوانده می‌شود: کارت، فیلم‌نامه، ساختِ سریال)."""
    return "\n".join([text.strip()[:220], *(f"• {p}" for p in points)])[:600] if points else text


def idea_generator(meta: dict, provider=None) -> AgentResult:
    """نقشِ ایده‌پرداز: ایده‌های تازه برای یک دسته (mystery، fitness، ...) با راهنمای دسته."""
    cat = meta.get("category") if meta.get("category") in CATEGORIES else "mystery"
    n = max(1, min(8, int(meta.get("count") or 5)))
    # «خبرِ ورزشی بساز»: خبرِ واقعیِ همین روزها از خبرگزاری‌ها؛ مدل فقط از همان‌ها می‌نویسد (بی‌شبکه ⇒ فهرستِ خالی و همان رفتارِ همیشگی)
    find = meta.get("find_news") or real_news.latest
    news = find(meta.get("instruction") or "", CATEGORIES[cat]["fa"]) if real_news.wants_news(meta.get("instruction")) else []
    system = (
        "You are the idea editor of a studio that makes short vertical videos (Persian and English audiences).\n"
        f"Category: {CATEGORIES[cat]['en']}. {CATEGORY_GUIDE[cat]}\n"
        f"Write exactly {n} NEW ideas. Every idea has a short title, a one-sentence logline, and a hook (the opening line or question that makes a viewer stay), "
        "each in BOTH Persian (fa) and English (en); the two languages say the same thing in natural wording, not word-for-word translation. "
        "Persian text must be fluent and idiomatic. Ideas must differ from each other and from every title in 'existing_titles'; if 'liked' ideas are given, "
        "write more in their spirit (not copies). " + ("" if news else "Never use real people, brands or franchises. ") + "Add 2-5 lower-case English tags.\n"
        "For kind=explainer also write points_fa and points_en = THE CONTENT ITSELF: exactly three full sentences that will be said in the video, each one a concrete "
        "thing to do, to check or to know (what, when or how), never a label and never a slogan. Example of the depth from another subject: "
        "«نان را مکعبی ببُرید و با کمی روغن در فر خشک کنید تا نانِ سوپ شود.»")
    if news:
        system += ("\nNEWS: every idea is built on ONE different item of the real news below; put its number in \"news\". The logline says what happened (only what the "
                   "item says) and the lesson for the viewer; the hook is the news itself in one plain sentence. Add no name, number or result that is not in the item.\n"
                   + real_news.block(news))
    titles = list(meta.get("existing_titles") or [])[-TITLES_LIMIT:]
    user = "Context:\n" + json.dumps({k: v for k, v in (("existing_titles", titles), ("liked", meta.get("liked")), ("instruction", meta.get("instruction"))) if v},
                                     ensure_ascii=False)

    def item_of(idea: dict) -> dict | None:
        """خبرِ واقعیِ یک ایده از شماره‌ای که مدل داده؛ نامعتبر ⇒ None."""
        k = idea.get("news")
        return news[k - 1] if isinstance(k, int) and 1 <= k <= len(news) else None

    def semantic(d: dict) -> list[str]:
        """بازرسیِ معنایی: عنوانِ انگلیسیِ ایده‌ها تکراری نباشد."""
        titles = [i["title_en"].strip().lower() for i in d["ideas"]]
        taken = {str(t).strip().lower() for t in (meta.get("existing_titles") or [])}
        errs = []
        if len(set(titles)) < len(titles):
            errs.append("ideas must have different titles")
        if any(t in taken for t in titles):
            errs.append("an idea repeats an existing title")
        for i in d["ideas"] if news else []:
            row = item_of(i)
            if row is None:
                errs.append(f"idea «{i['title_en']}» has no valid news number")
            elif not real_news.related(f"{i['title_fa']} {i['hook_fa']} {i['logline_fa']}", row):
                errs.append(f"idea «{i['title_en']}» does not speak of its news item")
        return errs

    def transform(d: dict) -> dict:
        """تعدادِ ایده‌ها را به مقدارِ خواسته می‌برد و نکته‌ها و منبعِ خبر را کنارِ توضیحِ ایده می‌گذارد."""
        d["ideas"] = d.get("ideas", [])[:n]
        for i in d["ideas"]:
            row = item_of(i) if news else None
            if row:
                i["logline_fa"] = f"{i['logline_fa'].strip()[:200]} (خبر: {real_news.credit(row)})"
                if not real_news.related(i["hook_fa"], row):
                    i["hook_fa"] = real_news.headline(row)
            points = points_of(i.pop("points_fa", None))
            if points and _HOLLOW.search(real_news.plain(i["hook_fa"])):
                i["hook_fa"] = f"{i['title_fa'].strip()}؛ {_COUNT_FA[len(points)]} کارِ مشخص."
            i["title_fa"], i["hook_fa"], i["logline_fa"] = (polish(i[k], bool(row)) for k in ("title_fa", "hook_fa", "logline_fa"))
            i["logline_fa"] = _with_points(i["logline_fa"], [polish(p, bool(row)) for p in points])
            i["logline_en"] = _with_points(i["logline_en"], points_of(i.pop("points_en", None), fa=False))
            i.pop("news", None)
        return d

    return call_json("bank_ideas", IDEAS, system=system, user=user, meta={**{k: v for k, v in meta.items() if k != "find_news"}, "category": cat, "count": n}, provider=provider, max_tokens=3500,
                     semantic=semantic, transform=transform)


def _fake_ideas(meta: dict) -> dict:
    """ایده‌های جعلی برای ارائه‌دهندهٔ جعلی (آزمون و حالتِ نمایشی)."""
    cat = meta.get("category") if meta.get("category") in CATEGORIES else "mystery"
    n = int(meta.get("count") or 5)
    start = len(meta.get("existing_titles") or []) + 1
    out = []
    for i in range(n):
        k = start + i
        out.append({
            "title_fa": f"{fake.DEMO_TAG_FA} ایده {CATEGORIES[cat]['fa']} {k}", "title_en": f"{fake.DEMO_TAG_EN} {CATEGORIES[cat]['en']} idea {k}",
            "logline_fa": f"یک ایدهٔ نمایشی شمارهٔ {k} در دستهٔ «{CATEGORIES[cat]['fa']}».", "logline_en": f"A demo idea #{k} in the '{CATEGORIES[cat]['en']}' category.",
            "hook_fa": f"چه می‌شد اگر شمارهٔ {k} واقعی بود؟", "hook_en": f"What if number {k} were real?",
            "kind": "story" if cat == "mystery" else "explainer", "tags": ["demo", cat],
        })
    return {"ideas": out}


fake._TASKS["bank_ideas"] = _fake_ideas
