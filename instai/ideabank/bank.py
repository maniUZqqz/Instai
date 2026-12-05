"""بانکِ ایده: ایده‌های داخلی (کد) + ایده‌های مالک (دیتابیس)، جست‌وجو و فیلتر، مورد علاقه و «از این ایده پروژه شروع کن» (`start_project` صفحه/سریال می‌سازد و `seed_development` اتاقِ توسعه را پر می‌کند). ایده بذرِ یک سریال است: عنوان، لاگ‌لاین (یک جمله) و قلاب.

The idea bank: built-in ideas (code) + the owner's ideas (database), search and filters, favourites, and "start a project from this idea".

An idea is a seed for a series: a title, a logline (what it is, one sentence) and a hook (the line that opens the video), in Persian and English,
with a category, tags, the best-fitting format and a few styles that suit it. Starting a project creates a series (and, if asked, a page) with the
look chosen ONCE for the whole project.
"""
from __future__ import annotations

import functools
import random
import re
from typing import Any

from django.db import DatabaseError, transaction

from instai.core.errors import DomainError
from instai.pages import formats
from instai.styles import library as styles

from .models import IdeaMark, IdeaUse, UserIdea
from .seed_base import CATEGORIES
from .seeds import BUILTIN_IDEAS
from .tag_names import TAG_FA

FIELDS = {
    "category": "mystery", "format": formats.CUSTOM, "tags": [], "title_fa": "", "title_en": "", "logline_fa": "", "logline_en": "", "hook_fa": "", "hook_en": "",
    "premise_fa": "", "premise_en": "", "suggested_styles": [], "episodes": 5,
}
_KEY = re.compile(r"[^a-z0-9_]+")


def _s(v: Any, limit: int = 2000) -> str:
    """رشته را پاک و کوتاه می‌کند."""
    return "" if v is None else str(v).strip()[:limit]


def normalize(data: dict | None) -> dict:
    """دیکشنریِ کاملِ بی‌خطرِ یک ایده.

    A complete, safe idea dict: unknown keys dropped, enums clamped, style keys that do not exist removed."""
    d = data or {}
    out: dict[str, Any] = {}
    for k, default in FIELDS.items():
        v = d.get(k, default)
        if k == "category":
            v = v if v in CATEGORIES else default
        elif k == "format":
            v = v if v in formats.FORMATS else default
        elif k == "tags":
            raw = re.split(r"[,\n،]", v) if isinstance(v, str) else (v or [])
            v = [_s(x, 40) for x in raw if _s(x, 40)][:12]
        elif k == "suggested_styles":
            raw = re.split(r"[,\n،]", v) if isinstance(v, str) else (v or [])
            v = [x for x in dict.fromkeys(_s(x, 64) for x in raw) if x and styles.get_style(x)][:5]
        elif k == "episodes":
            try:
                v = max(1, min(30, int(v)))
            except (TypeError, ValueError):
                v = default
        elif k.startswith("premise"):
            v = _s(v, 4000)
        else:
            v = _s(v, 600)
        out[k] = v
    return out


def _validate(data: dict) -> dict:
    """دادهٔ ایده را نرمال و وارسی می‌کند (عنوان لازم است)."""
    n = normalize(data)
    if not (n["title_fa"] or n["title_en"]):
        raise DomainError("validation_error", "عنوان ایده لازم است.", http_status=400, details={"title_fa": ["required"]}, message_en="The idea needs a title.")
    if not (n["logline_fa"] or n["logline_en"]):
        raise DomainError("validation_error", "خلاصهٔ یک‌جمله‌ای (لاگ‌لاین) لازم است.", http_status=400, details={"logline_fa": ["required"]},
                          message_en="The idea needs a one-sentence logline.")
    return n


# ------------------------------------------------------------------ rows

def _user_rows() -> dict[str, UserIdea]:
    """ایده‌های مالک از دیتابیس (کلید ⇐ ردیف)؛ خطا ⇐ خالی."""
    try:
        return {r.key: r for r in UserIdea.objects.all()}
    except DatabaseError:
        return {}


def _marks() -> dict[str, IdeaMark]:
    """نشانه‌های مالک (مورد علاقه/پنهان) از دیتابیس."""
    try:
        return {m.key: m for m in IdeaMark.objects.all()}
    except DatabaseError:
        return {}


def _uses() -> dict[str, int]:
    """شمارِ استفادهٔ هر ایده در پروژه‌ها."""
    from django.db.models import Count

    try:
        return {r["key"]: r["n"] for r in IdeaUse.objects.values("key").annotate(n=Count("id"))}
    except DatabaseError:
        return {}


def _entry(key: str, data: dict, *, builtin: bool, origin: str, based_on: str, marks: dict, uses: dict) -> dict:
    """یک ردیفِ فهرست (ایده + داخلی؟ + منشأ + نشانه‌ها + استفاده) می‌سازد."""
    m = marks.get(key)
    return {"key": key, "builtin": builtin, "origin": origin, "based_on": based_on, **data, "favorite": bool(m and m.favorite), "hidden": bool(m and m.hidden),
            "uses": uses.get(key, 0)}


@functools.lru_cache(maxsize=1)
def _builtin_normalized() -> dict[str, dict]:
    """ایده‌های داخلیِ نرمال‌شده (کش‌شده)."""
    return {k: normalize(v) for k, v in BUILTIN_IDEAS.items()}


def all_ideas() -> list[dict]:
    """همهٔ ایده‌ها: داخلی + مالک، با نشانه‌ها و شمارِ استفاده."""
    marks, uses = _marks(), _uses()
    out = [_entry(k, dict(v), builtin=True, origin="builtin", based_on="", marks=marks, uses=uses) for k, v in _builtin_normalized().items()]
    out += [_entry(k, normalize(r.data), builtin=False, origin=r.origin, based_on=r.based_on, marks=marks, uses=uses) for k, r in _user_rows().items()]
    return out


def get_idea(key: str) -> dict | None:
    """یک ایده را با کلید می‌دهد (یا None)."""
    return next((i for i in all_ideas() if i["key"] == key), None)


# ------------------------------------------------------------------ search / filter

# Hand-picked groups that sit beside the categories as chips of their own: the ideas that carry one of these tags. «ایده‌های چغر / ورزش» = the
# fitness / coaching ideas that belong to the owner's own product (Chagher); a tag he adds to his own idea moves it in, nothing else to maintain.
COLLECTIONS = {
    "chagher": {"fa": "ایده‌های چغر / ورزش", "en": "Chagher / fitness ideas", "tags": ("fitness", "gym", "sports", "coaching")},
}


def in_collection(idea: dict, key: str) -> bool:
    """True اگر ایده در مجموعهٔ نام‌دار (مثلاً «برای شروع») است."""
    c = COLLECTIONS.get(key)
    return bool(c) and any(t in c["tags"] for t in idea["tags"])


def search_text(idea: dict) -> str:
    """Everything a search can hit, in both languages: the texts, the tags (stored word + Persian name), the Persian/English names of the category and
    the format, and the key. (The Persian labels matter: «اقتصاد» must find the ideas of the category «اقتصاد» although no sentence says it.)"""
    cat = CATEGORIES.get(idea["category"]) or {}
    fmt = formats.FORMATS.get(idea["format"]) or {}
    return " ".join([idea["title_fa"], idea["title_en"], idea["logline_fa"], idea["logline_en"], idea["hook_fa"], idea["hook_en"],
                     idea["premise_fa"], idea["premise_en"], " ".join(idea["tags"]), " ".join(TAG_FA.get(t, "") for t in idea["tags"]),
                     cat.get("fa", ""), cat.get("en", ""), fmt.get("label_fa", ""), fmt.get("label_en", ""), idea["key"].replace("_", " ")])


def matches(idea: dict, q: str) -> bool:
    """True اگر ایده با عبارتِ جست‌وجو می‌خواند (با نام‌های فارسیِ برچسب‌ها)."""
    words = styles.query_words(q)
    if not words:
        return True
    return styles.all_words_in(words, styles._fold(search_text(idea)))


def list_ideas(*, q: str = "", category: str = "", tag: str = "", fmt: str = "", favorite: bool = False, source: str = "", include_hidden: bool = False,
               collection: str = "") -> list[dict]:
    """ایده‌ها را با جست‌وجو، دسته، برچسب، فرمت، مورد علاقه و پنهان فیلتر می‌کند."""
    out = []
    for i in all_ideas():
        if i["hidden"] and not include_hidden:
            continue
        if category and i["category"] != category:
            continue
        if collection and not in_collection(i, collection):
            continue
        if fmt and i["format"] != fmt:
            continue
        if tag and tag.lower() not in [t.lower() for t in i["tags"]]:
            continue
        if favorite and not i["favorite"]:
            continue
        if source == "builtin" and not i["builtin"]:
            continue
        if source == "mine" and i["builtin"]:
            continue
        if q and not matches(i, q):
            continue
        out.append(i)
    order = {k: v["order"] for k, v in CATEGORIES.items()}
    out.sort(key=lambda i: (not i["favorite"], order.get(i["category"], 99), i["builtin"], i["key"]))
    return out


def facets(rows: list[dict] | None = None) -> dict:
    """شمارش‌ها برای چیپ‌های فیلتر.

    Counts for the filter chips: categories (in the owner's order), formats and the most used tags."""
    rows = all_ideas() if rows is None else rows
    rows = [r for r in rows if not r["hidden"]]
    cats = [{"key": k, "fa": v["fa"], "en": v["en"], "count": sum(1 for r in rows if r["category"] == k)} for k, v in sorted(CATEGORIES.items(), key=lambda kv: kv[1]["order"])]
    fmts = [{"key": k, "fa": f["label_fa"], "en": f["label_en"], "count": sum(1 for r in rows if r["format"] == k)} for k, f in formats.FORMATS.items()]
    tags: dict[str, int] = {}
    for r in rows:
        for t in r["tags"]:
            tags[t] = tags.get(t, 0) + 1
    top = sorted(tags.items(), key=lambda kv: (-kv[1], kv[0]))[:40]
    cols = [{"key": k, "fa": c["fa"], "en": c["en"], "tags": list(c["tags"]), "count": sum(1 for r in rows if in_collection(r, k))} for k, c in COLLECTIONS.items()]
    return {"categories": cats, "collections": cols, "formats": [f for f in fmts if f["count"]], "tags": [{"tag": t, "count": n} for t, n in top], "total": len(rows)}


def random_idea(category: str = "") -> dict | None:
    """یک ایدهٔ تصادفی (در صورتِ دسته، از همان)."""
    rows = list_ideas(category=category)
    return random.choice(rows) if rows else None


# ------------------------------------------------------------------ write

def _unique_key(wanted: str) -> str:
    """کلیدِ یکتا (در برابرِ داخلی‌ها و مالک) برای ایدهٔ تازه."""
    taken = set(BUILTIN_IDEAS) | set(_user_rows())
    base = _KEY.sub("_", (wanted or "idea").lower()).strip("_")[:40] or "idea"
    key, n = f"u_{base}", 2
    while key in taken:
        key = f"u_{base}_{n}"
        n += 1
    return key[:64]


def create_idea(data: dict, *, origin: str = "user", based_on: str = "") -> dict:
    """ایدهٔ مالکِ تازه می‌سازد."""
    norm = _validate(data)
    key = _unique_key(norm["title_en"] or norm["logline_en"] or "idea")
    UserIdea.objects.create(key=key, data=norm, origin=origin, based_on=based_on)
    return get_idea(key)  # type: ignore[return-value]


def update_idea(key: str, data: dict) -> dict:
    """ایدهٔ مالک را ویرایش می‌کند (داخلی را نمی‌شود)."""
    if key in BUILTIN_IDEAS:
        raise DomainError("conflict", "ایده‌های آماده فقط‌خواندنی‌اند؛ از آن کپی بگیرید.", message_en="Built-in ideas are read-only; make a copy first.")
    row = UserIdea.objects.filter(key=key).first()
    if not row:
        raise DomainError("not_found", http_status=404)
    merged = {**normalize(row.data), **{k: v for k, v in (data or {}).items() if k in FIELDS}}
    row.data = _validate(merged)
    row.save()
    return get_idea(key)  # type: ignore[return-value]


def delete_idea(key: str) -> None:
    """ایدهٔ مالک را حذف می‌کند (داخلی را نمی‌شود)."""
    if key in BUILTIN_IDEAS:
        raise DomainError("conflict", "ایده‌های آماده حذف نمی‌شوند؛ می‌توانید پنهانشان کنید.", message_en="Built-in ideas cannot be deleted; hide them instead.")
    n, _ = UserIdea.objects.filter(key=key).delete()
    if not n:
        raise DomainError("not_found", http_status=404)
    IdeaMark.objects.filter(key=key).delete()


def duplicate_idea(key: str, overrides: dict | None = None) -> dict:
    """ایده را کپی می‌کند (با تغییرهای اختیاری)."""
    src = get_idea(key)
    if not src:
        raise DomainError("not_found", http_status=404)
    data = {k: src[k] for k in FIELDS}
    data.update({k: v for k, v in (overrides or {}).items() if k in FIELDS})
    if not (overrides or {}).get("title_fa") and data["title_fa"]:
        data["title_fa"] += " (کپی)"
    if not (overrides or {}).get("title_en") and data["title_en"]:
        data["title_en"] += " (copy)"
    return create_idea(data, origin="duplicate", based_on=key)


def set_mark(key: str, *, favorite: bool | None = None, hidden: bool | None = None) -> dict:
    """مورد علاقه یا پنهان بودنِ یک ایده را ثبت می‌کند."""
    if not get_idea(key):
        raise DomainError("not_found", http_status=404)
    m, _ = IdeaMark.objects.get_or_create(key=key)
    if favorite is not None:
        m.favorite = bool(favorite)
    if hidden is not None:
        m.hidden = bool(hidden)
    m.save()
    return get_idea(key)  # type: ignore[return-value]


def add_generated(items: list[dict], category: str) -> list[dict]:
    """ایده‌های نوشته‌شده توسطِ مدل را به‌عنوانِ ایدهٔ مالک ذخیره می‌کند (منشأ «generated»).

    Save ideas written by the model as the owner's ideas (origin 'generated'); an idea whose title already exists is skipped."""
    have = {(i["title_en"].lower(), i["title_fa"]) for i in all_ideas()}
    made = []
    for it in items:
        data = normalize({**it, "category": category, "format": it.get("format") or _format_of(it.get("kind"), category)})
        if not (data["title_fa"] or data["title_en"]) or (data["title_en"].lower(), data["title_fa"]) in have:
            continue
        if not (data["logline_fa"] or data["logline_en"]):
            continue
        made.append(create_idea(data, origin="generated"))
        have.add((data["title_en"].lower(), data["title_fa"]))
    return made


def _format_of(kind: str | None, category: str) -> str:
    """فرمتِ محتوا برای نوعِ ایده و دسته."""
    if kind in ("story", "mystery"):
        return formats.CUSTOM
    if kind == "character":
        return formats.CHARACTER
    if kind == "explainer":
        return formats.EXPLAINER
    return formats.CUSTOM if category == "mystery" else formats.EXPLAINER


# ------------------------------------------------------------------ start a project

def start_project(key: str, data: dict) -> dict:
    """برای یک ایده سریال (و صفحه اگر داده نشده) می‌سازد، با ظاهری که یک بار برای کلِ پروژه انتخاب شده.

    Create the series (and the page when none is given) for an idea, with the look chosen once for the whole project.

    data: page_id | page_name, language (fa|en), style_key, theme_key (optional), episodes, title. Returns {page_id, series_id, series_url}."""
    from instai.pages.models import ContentPage
    from instai.story import services

    idea = get_idea(key)
    if not idea:
        raise DomainError("not_found", http_status=404)
    lang = data.get("language") if data.get("language") in ("fa", "en") else "fa"

    def pick(base: str) -> str:
        """متنِ ایده را به زبانِ پروژه (فارسی یا انگلیسی) برمی‌دارد."""
        a, b = idea[f"{base}_fa"], idea[f"{base}_en"]
        return (a or b) if lang == "fa" else (b or a)

    title = _s(data.get("title"), 200) or pick("title")
    premise = pick("premise") or pick("logline")
    hook = pick("hook")
    if hook and hook not in premise:
        premise = f"{premise}\n\n{'جملهٔ آغاز' if lang == 'fa' else 'Opening hook'}: {hook}"
    style_key = _s(data.get("style_key"), 64)
    if not style_key and not data.get("page_id") and idea["suggested_styles"]:
        style_key = idea["suggested_styles"][0]      # a new page gets the idea's best-fitting look; an existing page keeps its own unless one is chosen
    look: dict = {}
    patch: dict = {}
    if style_key:
        patch = styles.visual_patch(style_key, _s(data.get("theme_key"), 64) if data.get("theme_key") else None)
        look = {"style_key": patch["style_key"], "realism": patch["realism"], "theme_key": patch["theme_key"]}
    try:
        episodes = max(1, min(30, int(data.get("episodes") or idea["episodes"])))
    except (TypeError, ValueError):
        episodes = idea["episodes"]
    with transaction.atomic():
        if data.get("page_id"):
            page = ContentPage.objects.filter(pk=data["page_id"]).first()
            if not page:
                raise DomainError("validation_error", "صفحهٔ انتخاب‌شده پیدا نشد.", http_status=400, details={"page_id": ["invalid"]}, message_en="The chosen page was not found.")
            created = False
        else:
            if "page_name" in data and not _s(data.get("page_name"), 160):
                raise DomainError("validation_error", "نامِ صفحه را بنویسید (یا نامِ صفحهٔ پیشنهادی را نگه دارید).", http_status=400, details={"page_name": ["required"]},
                                  message_en="Write the page name (or keep the suggested one).")
            name = _s(data.get("page_name"), 160) or title            # no name sent at all: the page is named after the idea, and the answer says so
            page = services.create_page({"name": name, "format": idea["format"], "languages": [lang], "idea": pick("logline")})
            created = True
            if patch:
                page.set_profile("visual", {**patch, "aspect_ratio": _aspect_of(style_key)})
        series = services.create_series(page, {"title": title, "premise": premise, "target_episodes": episodes, "languages": [lang], "look": look})
        if idea["format"] == formats.EXPLAINER:
            series.content_rules = ["Neutral and sourced", "Label contested claims", "No propaganda"]
            series.save(update_fields=["content_rules"])
        IdeaUse.objects.create(key=key, series=series, page_id=page.pk)
        seed_development(series, idea, lang)
    return {"page_id": page.pk, "page_name": page.name, "series_id": series.pk, "series_url": f"/series/{series.pk}", "page_created": created, "look": look}


def seed_development(series, idea: dict, lang: str) -> None:
    """The development room must not open empty after «شروعِ پروژه از این ایده»: the first step is filled from the idea. A character brief
    gets the idea as its text; a brainstorm board gets the idea as its first, approved card. Never overwrites what is already there."""
    from instai.studio import services as studio

    def pick(base: str) -> str:
        """همان برای ورودیِ اتاقِ توسعه."""
        a, b = idea[f"{base}_fa"], idea[f"{base}_en"]
        return (a or b) if lang == "fa" else (b or a)

    first = studio.ensure_steps(series)[0]
    sdef = studio.step_def(series, first.key)
    title, logline, hook = pick("title"), pick("logline"), pick("hook")
    if first.kind == "profile" and not (first.data or {}).get("brief"):
        brief = "\n".join(x for x in (title, logline, (f"{'جملهٔ آغاز' if lang == 'fa' else 'Opening hook'}: {hook}") if hook else "") if x)
        studio.save_step_data(series, first.key, {"brief": brief})
    elif first.kind == "brainstorm":
        board = sdef["params"].get("board", first.key)
        if not series.ideas.filter(board=board).exists():
            card = studio.add_idea(series, board, {"title": title, "logline": logline, "why": hook}, author="human", language=lang)
            card.status = "approved"
            card.save(update_fields=["status", "updated_at"])


def start_idea_of(series) -> dict | None:
    """ایدهٔ بانکی که سریال از آن شروع شده (بالای اتاقِ توسعه نشان داده می‌شود) یا None.

    The bank idea a series was started from (shown at the top of its development room), or None."""
    use = IdeaUse.objects.filter(series=series).order_by("id").first()
    idea = get_idea(use.key) if use else None
    if not idea:
        return None
    return {k: idea[k] for k in ("key", "title_fa", "title_en", "logline_fa", "logline_en", "hook_fa", "hook_en")}


def _aspect_of(style_key: str) -> str:
    """نسبتِ تصویرِ پیش‌فرضِ یک سبک."""
    st = styles.get_style(style_key) or {}
    a = (st.get("gen") or {}).get("aspect") or "9:16"
    return a if a in ("9:16", "1:1", "16:9", "4:5") else "9:16"
