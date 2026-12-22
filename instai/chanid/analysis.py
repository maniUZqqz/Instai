"""واقعیت‌هایی که از یک قسمت اندازه‌گیری می‌شود (متن‌ها، موضوع‌های ممنوع و درون‌زمینه، ستونِ محتوایی، سبکِ تصویر، گوینده‌ها، لحنِ هر خط، طول، قلاب، دعوت به اقدام، کپشن و هشتگ‌ها). محافظ (`guard.py`) از این واقعیت‌ها «یافته» می‌سازد و نمرهٔ ثبات (`score.py`) از همان‌ها میانگین می‌گیرد؛ پس هر دو یک حقیقت را می‌بینند. بدونِ مدل، بدونِ GPU، بدونِ شبکه.

The facts measured from one episode: its texts, forbidden and in-niche topics, content pillar, visual style, speakers, the tone of every line, length, hook, call to action, caption and
hashtags. The guard (`guard.py`) turns the facts into findings and the consistency score (`score.py`) averages them, so both see the same truth. No model, no GPU, no network.
"""
from __future__ import annotations

from instai.story import states
from instai.story.models import Episode

from . import texts
from .models import EpisodePillar

READY_STATES = {states.READY_FOR_APPROVAL, states.APPROVED, states.SCHEDULED, states.PUBLISHED}
NARRATORS = {"", "راوی", "narrator", "Narrator", "NARRATOR"}


def page_of(ep: Episode):
    """صفحهٔ محتواییِ قسمت."""
    return ep.series.page


def latest_publication(ep: Episode):
    """آخرین انتشارِ قسمت (کپشن و هشتگ‌هایش) یا None."""
    return ep.publications.order_by("-id").first()


def episode_texts(ep: Episode) -> dict:
    """متن‌های قسمت جدا از هم: `{title, hook, body, cta, caption}` (همه رشته) و `hashtags` (فهرست).

    The texts of an episode, kept apart: title, hook, body (the script lines), cta, caption; and the hashtag list."""
    script = ep.script or {}
    blocks = [str(b.get("text", "")) for b in (script.get("blocks") or [])]
    pub = latest_publication(ep)
    return {"title": f"{ep.title}\n{ep.logline}".strip(), "hook": str(script.get("hook") or (blocks[0] if blocks else "")), "body": "\n".join(blocks),
            "cta": str(script.get("cta") or ""), "caption": (pub.caption if pub else "") or "", "hashtags": list((pub.hashtags if pub else []) or [])}


def _asset_length(ep: Episode) -> float:
    """طولِ واقعیِ ویدئوی جاری (نهایی، وگرنه پیش‌نمایش)؛ اگر نیست طولِ برنامه‌ریزی‌شده."""
    from instai.assets.models import Asset

    for role in ("final", "preview"):
        a = Asset.objects.filter(episode=ep, role=role, is_current=True).order_by("-id").first()
        if a and a.duration_sec:
            return float(a.duration_sec)
    return float(ep.duration_sec or 0)


def pillar_scores(d: dict, text: str) -> dict[str, int]:
    """برای هر ستون: چند کلیدواژه (واژه‌های عنوانِ ستون و کلیدواژه‌هایش) در `text` هست."""
    out: dict[str, int] = {}
    for p in d["pillars"]:
        terms = list(p["keywords"]) + texts.words_of(p["title"], min_len=3)
        out[p["key"]] = len(texts.find_terms(text, terms))
    return out


def pillar_of(ep: Episode, d: dict, text: str) -> dict:
    """ستونِ قسمت: برچسبِ دستی اگر هست، وگرنه بهترین تطابقِ کلیدواژه؛ `{key, source, score}` یا `{key: ''}`.

    The pillar of an episode: the manual tag when present, else the best keyword match; `{key: ''}` when none fits."""
    if not d["pillars"]:
        return {"key": "", "source": "", "score": 0}
    keys = {p["key"] for p in d["pillars"]}
    tag = EpisodePillar.objects.filter(episode=ep).first()
    if tag and tag.source == "manual" and tag.pillar_key in keys:
        return {"key": tag.pillar_key, "source": "manual", "score": 99}
    sc = pillar_scores(d, text)
    best = max(sc.items(), key=lambda kv: kv[1]) if sc else ("", 0)
    return {"key": best[0] if best[1] > 0 else "", "source": "auto", "score": best[1]}


def never_hit(r: dict, names: dict[str, str]) -> dict | None:
    """یک قاعدهٔ «هرگز نکن» را روی متن‌های قسمت (`names`: نامِ جا ⇐ متن) می‌سنجد؛ برخورد ⇐ `{id, kind, text, matched, where, mode}`، وگرنه None.

    حالت‌ها (از `schema.never_check`): «words» = هرکدام از واژه‌های جست‌وجو هرجا؛ «sentence» = همهٔ واژه‌های کلیدیِ خودِ قاعده در یک جمله (هشتگ‌ها شمرده نمی‌شوند)؛
    «none» = سنجیدنی نیست (در `schema.unchecked_rules` گزارش می‌شود، نه این‌جا).

    Check one never-do rule against the episode's texts. «words»: any search word anywhere; «sentence»: every key word of the rule inside ONE sentence (hashtags are not
    sentences); «none»: not checkable (reported by `schema.unchecked_rules`, not here)."""
    from . import schema

    mode, terms = (r["check"], r.get("auto_words") or []) if r.get("check") else schema.never_check(r)
    hit: list[str] = []
    where: list[str] = []
    if mode == "words":
        for field, val in names.items():
            f = texts.find_terms(val, r["words"])
            if f:
                hit += [w for w in f if w not in hit]
                where.append(field)
    elif mode == "sentence" and terms:
        for field, val in names.items():
            if field == "hashtags":
                continue
            if any(len(texts.find_terms(s, terms)) == len(terms) for s in texts.sentences(val)):
                hit += [w for w in terms if w not in hit]
                where.append(field)
    if not hit:
        return None
    return {"id": r["id"], "kind": r["kind"], "text": r["text"], "matched": hit, "where": where, "mode": mode}


def facts(ep: Episode, d: dict) -> dict:
    """همهٔ واقعیت‌های اندازه‌گیری‌شدهٔ یک قسمت نسبت به هویتِ `d` (نرمال‌شده).

    Everything measured about an episode relative to the normalised identity `d`."""
    from instai.styles import library
    from instai.voicetone import resolve

    page = page_of(ep)
    t = episode_texts(ep)
    names = {"title": t["title"], "hook": t["hook"], "script": t["body"], "cta": t["cta"], "caption": t["caption"], "hashtags": " ".join(t["hashtags"])}
    full = "\n".join(v for v in names.values() if v)
    content = "\n".join(v for k, v in names.items() if k != "hashtags")
    # never rules and out-of-niche topics
    never_hits = [h for h in (never_hit(r, names) for r in d["never"]) if h]
    out_hits = texts.find_terms(content, d["niche"]["topics_out"])
    out_where = [k for k, v in names.items() if k != "hashtags" and texts.find_terms(v, out_hits)] if out_hits else []
    niche_terms = list(dict.fromkeys(d["niche"]["topics_in"] + d["niche"]["keywords"] + [k for p in d["pillars"] for k in p["keywords"]]))
    in_hits = texts.find_terms(content, niche_terms)
    # look
    series = ep.series
    look = library.look_of(page, series)
    # voice
    shots = [s for s in _shots(ep) if (s.narration or "").strip()]
    emotions = []
    for s in shots:
        try:
            tone = resolve.for_shot(s, ep)
            emotions.append({"shot": s.pk, "emotion": tone["tone"]["emotion"], "source": tone["sources"]["emotion"]})
        except Exception:  # noqa: BLE001 - a shot without a resolvable tone is simply not counted
            continue
    allowed = d["voice"]["allowed"]
    outside = [e for e in emotions if allowed and e["emotion"] not in allowed]
    speakers = sorted({s.speaker for s in _shots(ep) if (s.speaker or "").strip() and s.speaker not in NARRATORS and s.speaker != d["characters"]["narrator"]})
    cast = d["characters"]["cast"]
    unknown = [x for x in speakers if cast and x not in cast] if d["characters"]["rule"] != "free" else []
    pub = latest_publication(ep)
    tags = [x.lstrip("#") for x in t["hashtags"]]
    first_block = ((ep.script or {}).get("blocks") or [{}])[0].get("text", "") if (ep.script or {}).get("blocks") else ""
    hook_text = (t["hook"] or str(first_block)).strip()
    cta_text = d["cta"]["text"]
    return {
        "texts": t, "language": texts.language_of(t["body"] or t["title"]), "caption_language": texts.language_of(t["caption"]), "never_hits": never_hits,
        "never_unchecked": [x["id"] for x in d["never"] if x.get("check") == "none"],
        "out_hits": out_hits, "out_where": out_where, "in_hits": in_hits, "niche_judgeable": bool(niche_terms), "pillar": pillar_of(ep, d, content), "style_key": look.get("style_key", ""),
        "realism": look.get("realism", ""), "speakers": speakers, "unknown_speakers": unknown, "emotions": emotions, "emotions_outside": outside,
        "length_sec": _asset_length(ep), "hook_words": len(hook_text.split()), "hook_present": bool(hook_text),
        "cta_present": bool(texts.find_terms(t["cta"] + "\n" + t["caption"], [cta_text[:30]])) if cta_text else bool(t["cta"].strip()),
        "caption_present": bool(t["caption"].strip()), "hashtags": tags, "hashtag_count": len(tags), "ai_label": bool(pub.ai_label) if pub else None,
        "state": ep.state, "has_publication": pub is not None, "publication_status": pub.status if pub else "",
        "aspect": page.profile("visual").get("aspect_ratio", ""), "caption_mode": (page.profile("visual").get("caption_style") or {}).get("mode", ""),
        "texts_flat": full,
    }


def _shots(ep: Episode) -> list:
    """نماهای قسمت به ترتیب."""
    from instai.story import services

    return services.all_shots(ep)


def recent_episodes(page, window: int = 12, *, ready_only: bool = True) -> list[Episode]:
    """قسمت‌های اخیرِ صفحه (تازه‌ترین اول): آماده‌شده یا منتشرشده؛ اگر `ready_only` و کمتر از ۳ تا بود، قسمت‌های دارای فیلم‌نامه هم می‌آیند.

    The page's recent episodes, newest first: ready or published ones; with fewer than 3 the episodes that have a script are included too (the score then says it is preliminary)."""
    qs = Episode.objects.filter(series__page=page).select_related("series").order_by("-updated_at")
    ready = [e for e in qs[:200] if e.state in READY_STATES]
    if ready_only and len(ready) >= 3:
        return ready[:window]
    scripted = [e for e in qs[:200] if e.state in READY_STATES or (e.script or {}).get("blocks")]
    return scripted[:window]


def pillar_counts(page, d: dict, window: int = 12) -> dict[str, int]:
    """چند قسمتِ اخیر به هر ستون رسیده‌اند (بدونِ ستون: کلیدِ تهی)."""
    out = {p["key"]: 0 for p in d["pillars"]}
    out[""] = 0
    for ep in recent_episodes(page, window, ready_only=False):
        t = episode_texts(ep)
        content = "\n".join(t[k] for k in ("title", "hook", "body", "cta", "caption"))
        key = pillar_of(ep, d, content)["key"]
        out[key] = out.get(key, 0) + 1
    return out


def pillar_behind(page, d: dict, window: int = 12) -> str:
    """عنوانِ ستونی که بیشتر از همه از سهمِ هدفش عقب است (برای پیشنهادِ ستونِ قسمتِ بعد)؛ اگر قسمتی نیست ستونِ پرسهم‌تر.

    The title of the pillar that is most behind its target share (the suggestion for the next episode)."""
    if not d["pillars"]:
        return ""
    counts = pillar_counts(page, d, window)
    total = sum(v for k, v in counts.items() if k) or 0
    best, gap = d["pillars"][0], -1e9
    for p in d["pillars"]:
        observed = (counts.get(p["key"], 0) / total * 100.0) if total else 0.0
        g = p["share"] - observed
        if g > gap:
            best, gap = p, g
    return best["title"]
