"""جادوگرِ هویت: از دادهٔ موجودِ کانال (پروفایل‌های هویت، استراتژی، بصری، صدا، تولید و انتشار، شخصیت‌ها، سریال‌ها و قسمت‌ها، کپشن‌ها و هشتگ‌ها) یک «پیشنهادِ هویت» می‌سازد، به‌همراه «سند» (هر بخش از کجا آمده) و «کمبودها» (چیزهایی که باید خودِ مالک بگوید). چیزی را اختراع نمی‌کند و به مدل زبانی نیاز ندارد. پیشنهاد تا مالک ذخیره نکند هویتِ کانال نمی‌شود.

The identity wizard: builds an identity PROPOSAL from the channel's existing data (identity, strategy, visual, audio, production and publishing profiles, characters, series and episodes,
captions and hashtags) with the EVIDENCE (where each part came from) and the GAPS (what only the owner can say). It invents nothing and needs no language model. A proposal is not the
channel's identity until the owner saves it.
"""
from __future__ import annotations

from collections import Counter

from instai.voicetone import catalog as tone_catalog

from . import analysis, schema, texts

_SELL = ("فروش", "خرید", "محصول", "مشتری", "sell", "product", "customer", "buy")
_EDU = ("آموزش", "یاد", "آموزشی", "teach", "learn", "educat", "explain", "توضیح")
_FUN = ("سرگرم", "طنز", "خنده", "fun", "entertain", "humor", "comedy")
_INSPIRE = ("انگیزه", "الهام", "رشد فردی", "inspir", "motivat")


def _goal_type(text: str) -> str:
    """نوعِ هدف را از واژه‌های متنِ هدف حدس می‌زند (پیش‌فرض: رشدِ مخاطب)."""
    t = texts.fold(text)
    for typ, words in (("sell", _SELL), ("educate", _EDU), ("entertain", _FUN), ("inspire", _INSPIRE)):
        if any(texts.fold(w) in t for w in words):
            return typ
    return "grow"


def _pace(sec: int) -> str:
    """ریتمِ انیمیشن از طولِ پیش‌فرضِ قسمت: کوتاه ⇐ تند."""
    return "fast" if sec <= 25 else ("medium" if sec <= 50 else "slow")


def propose(page) -> dict:
    """پیشنهادِ هویتِ یک صفحه: `{data, evidence, gaps, stats}` (هرگز ذخیره نمی‌کند).

    A proposal for a page: {data (normalised identity), evidence {part: Persian sentence}, gaps [{field, message_fa}], stats}. It never saves."""
    ident, strat, vis = page.profile("identity"), page.profile("strategy"), page.profile("visual")
    aud, prod, pub = page.profile("audio"), page.profile("production"), page.profile("publishing")
    eps = analysis.recent_episodes(page, 40, ready_only=False)
    ev: dict[str, str] = {}
    d = schema.default_data()
    chars = list(page.characters.order_by("-approved", "id"))
    # texts used for keywords
    titles = [f"{e.title} {e.logline}" for e in eps]
    bodies = [analysis.episode_texts(e) for e in eps]
    caps = [b["caption"] for b in bodies if b["caption"].strip()]
    tags = Counter(t.lstrip("#") for b in bodies for t in b["hashtags"] if t)
    # goal
    gtxt = strat["posting_goal"] or strat["positioning"] or page.idea
    d["goal"].update(statement=gtxt, type=_goal_type(gtxt))
    if gtxt:
        ev["goal"] = "از «هدف انتشار / جایگاه» در استراتژی یا ایدهٔ صفحه."
    # niche
    d["niche"]["statement"] = ident["niche"] or ident["theme"] or strat["positioning"]
    series_titles = [s.title for s in page.series.all()]
    d["niche"]["topics_in"] = [x for x in dict.fromkeys([ident["theme"], ident["niche"], *strat["pillars"]]) if x][:10]
    kw = texts.top_words(titles + [b["body"] for b in bodies] + caps, 12) or texts.top_words(series_titles + [page.idea], 8, min_count=1)
    d["niche"]["keywords"] = kw
    if d["niche"]["statement"] or kw:
        ev["niche"] = "از زمینه و تمِ پروفایلِ هویت و پرتکرارترین واژه‌های عنوان، فیلم‌نامه و کپشنِ قسمت‌های موجود."
    # audience
    d["audience"].update(who=ident["audience"] or strat["audience_insight"], needs=strat["audience_insight"] if ident["audience"] else "")
    if d["audience"]["who"]:
        ev["audience"] = "از مخاطبِ پروفایلِ هویت و «بینشِ مخاطب» در استراتژی."
    # pillars: equal shares (the owner tunes them); never invented when the strategy has none
    d["pillars"] = [{"title": t, "share": 0, "keywords": texts.words_of(t, min_len=3)[:4]} for t in strat["pillars"] if t][:6]
    if d["pillars"]:
        ev["pillars"] = "از ستون‌های محتوایی استراتژی؛ سهم‌ها مساوی گذاشته شد تا خودتان تنظیم کنید."
    # visual and animation
    d["visual"].update(style_key=vis["style_key"], realism=vis["realism"], palette=[c for c in (vis["palette"] or []) if isinstance(c, str)], aspect_ratio=vis["aspect_ratio"])
    ev["visual"] = "از پروفایلِ بصریِ صفحه."
    sec = int(prod["episode_length_sec"])
    d["animation"].update(techniques=list(prod["allowed_techniques"]), pace=_pace(sec))
    ev["animation"] = "از فن‌های مجازِ تولید و طولِ پیش‌فرضِ قسمت."
    # characters
    d["characters"]["cast"] = [c.name for c in chars if c.approved] or [c.name for c in chars]
    d["characters"]["narrator"] = ""
    if d["characters"]["cast"]:
        ev["characters"] = "از شخصیت‌های ثبت‌شدهٔ صفحه (تأییدشده‌ها اول)."
    # voice
    tone = tone_catalog.normalize_tone(aud.get("tone"))
    d["voice"].update(emotion=tone["emotion"], intensity=tone["intensity"], speed=tone["speed"], follow_script=bool(aud.get("tone_from_script")))
    seen = Counter(k for e in eps for b in ((e.script or {}).get("blocks") or []) for k in [tone_catalog.canonical(b.get("emotion"))] if k)
    d["voice"]["allowed"] = [tone["emotion"]] + [k for k, _ in seen.most_common(5) if k != tone["emotion"]] if seen else []
    ev["voice"] = "از لحنِ پیش‌فرضِ پروفایلِ صدا" + (" و احساس‌هایی که در فیلم‌نامه‌های موجود آمده." if seen else ".")
    # rhythm
    durations = [e.duration_sec for e in eps if e.duration_sec]
    d["rhythm"].update(per_week=pub["per_week"], days=[x for x in pub["days"] if x in schema.WEEKDAYS], time=pub["time"])
    d["rhythm"]["length_min"], d["rhythm"]["length_max"] = (max(5, int(min(durations) * 0.8)), int(max(durations) * 1.2)) if durations else (max(5, int(sec * 0.6)), int(sec * 1.4))
    ev["rhythm"] = "از برنامهٔ انتشار و طولِ قسمت‌های موجود."
    # language
    langs = [x for x in (ident["languages"] or page.languages or ["fa"]) if x in ("fa", "en")] or ["fa"]
    d["language"] = {"primary": langs[0], "languages": langs}
    # never-do: the owner's own content rules and the strategy's risks
    rules = [x for x in (ident["content_rules"] or []) if isinstance(x, str)] + [x for x in (strat["risks"] or []) if isinstance(x, str)]
    d["never"] = [{"kind": "topic", "text": r, "words": []} for r in rules[:10]]
    if d["never"]:
        ev["never"] = "از «قاعده‌های محتوا» در پروفایلِ هویت و «ریسک‌ها» در استراتژی."
    # cta + hashtags from what was really posted
    ctas = Counter(str((e.script or {}).get("cta") or "").strip() for e in eps if str((e.script or {}).get("cta") or "").strip())
    if eps and sum(ctas.values()) >= max(2, int(len(eps) * 0.6)):
        d["cta"] = {"required": True, "text": ctas.most_common(1)[0][0]}
        ev["cta"] = "بیشترِ قسمت‌ها با همین دعوت به اقدام تمام شده‌اند."
    if tags:
        d["hashtags"]["max"] = min(10, max(3, round(sum(len(b["hashtags"]) for b in bodies if b["hashtags"]) / max(1, sum(1 for b in bodies if b["hashtags"]))) + 1))
        d["hashtags"]["required"] = [t for t, c in tags.most_common(2) if c >= max(2, int(len([b for b in bodies if b["hashtags"]]) * 0.5))]
        ev["hashtags"] = "از هشتگ‌هایی که در کپشن‌های موجود آمده."
    data = schema.normalize(d)
    gaps = []
    if not data["goal"]["statement"]:
        gaps.append({"field": "goal", "message_fa": "هدفِ کانال را بنویسید (مثلاً «معرفیِ ورزشِ خانگی به مبتدی‌ها»)."})
    if not data["niche"]["topics_out"]:
        gaps.append({"field": "niche", "message_fa": "فهرستِ موضوع‌هایی که کانال هرگز سراغشان نمی‌رود را بنویسید؛ محافظ با آن قسمتِ بیرون از زمینه را می‌گیرد."})
    if not data["pillars"]:
        gaps.append({"field": "pillars", "message_fa": "ستون‌های محتوایی (مثلاً «آموزش»، «پشتِ صحنه») را با سهمِ هرکدام بنویسید."})
    if not data["audience"]["who"]:
        gaps.append({"field": "audience", "message_fa": "مخاطبِ کانال را توصیف کنید."})
    if not data["never"]:
        gaps.append({"field": "never", "message_fa": "حتماً چند قاعدهٔ «هرگز نکن» بنویسید (واژه‌ها، موضوع‌ها یا ادعاهایی که نباید بیایند)."})
    unchecked = schema.unchecked_rules(data)
    if unchecked:                    # rules copied from the profiles are often long sentences: say which ones the guard cannot check (review of 0.26.0)
        gaps.append({"field": "never_words", "message_fa": "این قاعده‌ها بلندند و واژهٔ جست‌وجو ندارند، پس محافظ نمی‌تواند آن‌ها را بسنجد؛ برای هرکدام ۱ تا ۳ واژه بنویسید: "
                     + "، ".join(f"«{x['text'][:60]}»" for x in unchecked[:5]) + "."})
    return {"data": data, "evidence": ev, "gaps": gaps, "stats": {"episodes": len(eps), "captions": len(caps), "hashtags": len(tags), "characters": len(chars)}}
