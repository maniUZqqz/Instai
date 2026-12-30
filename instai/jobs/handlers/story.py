"""کارهای داستانی با LLM: strategy، plan، script، storyboard، continuity، research و ... هر handler از دیتابیس زمینه می‌سازد، یک نقشِ عامل (خروجیِ JSON اعتبارسنجی‌شده) را با مدلِ متنِ همان صفحه صدا می‌زند و نتیجه را ذخیره می‌کند.

Story jobs: LLM-driven generation. Each handler builds a context from the DB, calls an agent role (validated JSON) with the page's own text-model
choice (instai.agents.llm: per page and per task group, with fallback), and persists through application services.
(The development-room and pre-production jobs live in instai/studio/jobs.py.)"""
from __future__ import annotations

from instai import research
from instai.agents import cast, llm, roles
from instai.core.errors import DomainError
from instai.jobs.registry import handler
from instai.pages import formats
from instai.pages.models import ContentPage
from instai.story import services, states
from instai.story.models import Episode, Series, Source


def _page_of(payload: dict) -> ContentPage | None:
    """صفحهٔ محتوایی را که کار به آن وابسته است از payload پیدا می‌کند (سریال، قسمت یا خودِ صفحه) یا None."""
    if payload.get("series_id"):
        s = Series.objects.filter(pk=payload["series_id"]).select_related("page").first()
        return s.page if s else None
    if payload.get("episode_id"):
        e = Episode.objects.filter(pk=payload["episode_id"]).select_related("series__page").first()
        return e.series.page if e else None
    if payload.get("page_id"):
        return ContentPage.objects.filter(pk=payload["page_id"]).first()
    return None


def _resource(task: str):
    """منبعِ کار را از روی مدلِ متنِ آن صفحه (cpu برای سرویسِ API، gpu برای Ollama) می‌سازد."""
    return lambda payload: llm.resource_for(_page_of(payload), task)


class _Llm:
    """ارائه‌دهندهٔ متنیِ صفحه برای `task`.

    The page's provider for `task`; holds the GPU arbiter only while a local (Ollama) model runs."""

    def __init__(self, ctx, page, task: str):
        """ارائه‌دهندهٔ متنِ صفحه برای این وظیفه را انتخاب می‌کند."""
        self.ctx, self.provider, self.cm = ctx, llm.resolve(page, task), None

    def __enter__(self):
        """اگر مدل روی GPU است قفلِ GPU (ARBITER) را می‌گیرد و ارائه‌دهنده را برمی‌گرداند."""
        if self.provider.resource == "gpu":
            from instai.gpu.arbiter import ARBITER

            self.cm = ARBITER.hold(self.ctx, "llm", llm.effective_model(self.provider))
            self.cm.__enter__()
        return self.provider

    def __exit__(self, *exc):
        """قفلِ GPU را آزاد می‌کند."""
        return self.cm.__exit__(*exc) if self.cm else False


def page_meta(page) -> dict:
    """ورودیِ پایهٔ عامل‌های LLM از روی صفحه (نام، قالب، زبان، ایده، مخاطب، لحن، طولِ قسمت‌ها)."""
    from instai.chanid import brief

    ident, prod = page.profile("identity"), page.profile("production")
    meta = {"page_name": page.name, "format": page.format, "language": page.language, "idea": page.idea, "niche": ident["niche"],
            "audience": ident["audience"], "tone": ident["tone"], "episodes_count": prod["episodes_per_series"],
            "episode_length_sec": prod["episode_length_sec"]}
    return brief.attach(meta, page)           # + the channel identity text when the page has one (call_json adds it to the prompt)


def bible_digest(series: Series) -> dict:
    """کتابِ سریال (تأییدشده یا پیش‌نویس)، کوتاه‌شده برای پرامپت‌ها.

    The series bible (approved or draft), trimmed for prompts: tone, themes, world rules, characters, arcs."""
    from instai.studio import services as studio

    b = studio.bible_dict(series)
    if not b["exists"]:
        return {}
    d = b["data"]
    return {"status": b["status"], "logline": d["logline"], "tone": d["tone"], "themes": d["themes"], "world_rules": d["world_rules"][:10],
            "characters": [{k: c[k] for k in ("name", "role", "appearance", "personality", "motivations")} for c in d["characters"][:10]],
            "arcs": [{k: a[k] for k in ("title", "summary", "goal", "cliffhanger")} for a in d["arcs"][:10]], "visual_notes": d["visual_notes"]}


def series_meta(series: Series) -> dict:
    """`page_meta` + اطلاعاتِ سریال (عنوان، فرض، نقطهٔ انشعاب، خط زمانیِ جایگزین، ...)."""
    page = series.page
    m = page_meta(page)
    if series.languages:
        m["language"] = series.languages[0]
    m.update(title=series.title, premise=series.premise, branch_point=series.branch_point, alternative_timeline=series.alternative_timeline,
             content_rules=series.content_rules, is_fan_content=series.is_fan_content, episodes_count=series.target_episodes,
             characters=[c.name for c in page.characters.all()], memory=services.memory_digest(series))
    bible = bible_digest(series)
    if bible:
        m["bible"] = bible
    return m


def episode_meta(ep: Episode) -> dict:
    """`series_meta` + اطلاعاتِ قسمت و حافظهٔ داستان (خلاصهٔ قسمت‌های قبل) برای نوشتنِ فیلم‌نامه و استوری‌بورد."""
    s = ep.series
    m = series_meta(s)
    m.update(series_title=s.title, memory=services.memory_digest(s, before_episode=ep.number), duration_sec=ep.duration_sec,
             episode={"number": ep.number, "title": ep.title, "logline": ep.logline, "goal": ep.goal, "cliffhanger": ep.cliffhanger},
             previous_summaries=services.memory_digest(s, before_episode=ep.number)["previous_summaries"])
    if ep.research:
        m["claims"] = [{"claim": c["claim"], "stance": c["stance"]} for c in ep.research.get("claims", [])]
    from instai.channel.services import script_context
    from instai.studio import ladder

    ch = script_context(s, ep.number)                    # a mini-series channel: the hook / cliffhanger rules and this episode's slate row
    if ch:
        m["channel"] = ch
    try:
        d = ladder.doc(s, ep, "beat_sheet")
        v = ladder.latest(d) if d else None
        if v and v.data.get("beats"):
            m["beats"] = v.data["beats"]                 # the approved beat sheet of the studio ladder
    except Exception:  # noqa: BLE001 - the ladder is optional context
        pass
    return m


@handler("story.strategy", resource=_resource("strategy"), timeout=900)
def strategy(ctx):
    """ایده ⇐ پیشنهادِ استراتژی.

    Idea -> strategy proposal. Nothing is saved: the owner edits it in the wizard first."""
    meta = ctx.payload
    ctx.progress(0.1, "strategy")
    with _Llm(ctx, _page_of(ctx.payload), "strategy") as prov:
        res = roles.strategist(meta, provider=prov)
    return {"strategy": res.data, "meta": res.meta()}


@handler("story.plan", resource=_resource("series_plan"), timeout=1200)
def plan(ctx):
    """پیشنهادِ طرحِ سریال (کمان‌ها و قسمت‌ها)، بر پایهٔ کتابِ سریال اگر باشد.

    Series plan proposal (arcs + episodes), built on the series bible when there is one. Saved only when the owner applies it."""
    series = Series.objects.select_related("page").get(pk=ctx.payload["series_id"])
    meta = series_meta(series)
    for k in ("episodes_count", "premise", "branch_point", "title"):
        if ctx.payload.get(k):
            meta[k] = ctx.payload[k]
    ctx.progress(0.1, "series plan")
    with _Llm(ctx, series.page, "series_plan") as prov:
        res = roles.story_architect(meta, provider=prov)
    return {"plan": res.data, "meta": res.meta()}


@handler("story.script", resource=_resource("script"), timeout=1800)
def script(ctx):
    """کارِ `story.script`: قسمت را در حالتِ «در حال نوشتن» می‌گذارد، فیلم‌نامه را با نقشِ «فیلم‌نامه‌نویس» می‌نویسد و ذخیره می‌کند و قسمت را به
    «بازبینیِ فیلم‌نامه» می‌برد؛ هر چیزی که کار را قطع کند (خطا، لغو، انتظار) قسمت را به حالتِ قبل برمی‌گرداند و همان استثنا بالا می‌رود.
    """
    ep = Episode.objects.select_related("series__page").get(pk=ctx.payload["episode_id"])
    prev = ep.state
    if ep.state not in (states.SCRIPTING,):
        services.transition(ep, states.SCRIPTING, reason="generate script", actor="system")
    try:
        ctx.progress(0.1, "script")
        with _Llm(ctx, ep.series.page, "script") as prov:
            res = roles.scriptwriter(episode_meta(ep), provider=prov)
        for n in res.notes:
            ctx.log(n)
        services.save_script(ep, res.data, note="generated")
        services.transition(ep, states.SCRIPT_REVIEW, reason="script ready", actor="system")
    except BaseException:
        # Whatever ended the job (model off or out of credit = a WAIT, a cancel, a deferral, a real error) the episode leaves `scripting`
        # and the ORIGINAL exception reaches the worker (it decides: wait / cancel / defer / fail). release_scripting never raises.
        services.release_scripting(ep, prev, reason="script generation did not finish")
        raise
    return {"episode_id": ep.pk, "checks": ep.script_checks, "meta": res.meta()}


@handler("story.storyboard", resource=_resource("storyboard"), timeout=1800)
def storyboard(ctx):
    """کارِ `story.storyboard`: از فیلم‌نامه استوری‌بورد (نماها) می‌سازد و برنامهٔ موشن‌گرافیک را هم تولید می‌کند."""
    ep = Episode.objects.select_related("series__page").get(pk=ctx.payload["episode_id"])
    if not ep.script:
        raise DomainError("not_ready", "ابتدا فیلم‌نامه را بسازید.")
    from instai.pages import presets
    from instai.production import shape, voices

    page = ep.series.page
    meta = episode_meta(ep)
    looks = cast.known(page)
    meta.update(script=ep.script, visual_style=_style(page, ep.series), allowed_techniques=presets.techniques_of(page, ep.series), known_looks=looks, episode_title=ep.title,
                frame=shape.frame_words(shape.of_page(page)),
                narrator_gender=voices.gender(None, page), page_people={c.name: c.appearance for c in page.characters.all() if c.name not in looks and c.appearance.strip()})
    ctx.progress(0.1, "storyboard")
    with _Llm(ctx, page, "storyboard") as prov:
        res, info = roles.storyboarder(meta, provider=prov)
    for n in res.notes:
        ctx.log(n, "warning" if info["fallback"] else "info")
    before = cast.drafts_of(ep)
    cast.remember(page, info["cast"])                       # پیش از ذخیره: صحنه‌ها به همین شخصیت‌ها وصل می‌شوند
    services.save_storyboard(ep, res.data, note="generated" + (" (fallback)" if info["fallback"] else ""))
    cast.forget(before)                                     # شخصیتِ پیش‌نویسِ قبلی که دیگر در هیچ صحنه‌ای نیست
    motion = 0
    try:                                    # the motion-graphics shots get a first scene plan from their narration at once (no model; the owner sees it in the storyboard; production writes it again when the speech is known)
        from instai.motion_plan import shots as motion_shots

        motion = motion_shots.prepare_plans(ep)
    except Exception:  # noqa: BLE001 - a plan is a convenience here: production makes it anyway
        ctx.log("the first motion plans could not be made now; production makes them", "warning")
    return {"episode_id": ep.pk, "fallback": info["fallback"], "estimate": ep.estimate, "meta": res.meta(), "motion_plans": motion}


def _style(page, series=None) -> str:
    """سبکِ بصریِ برقرار به‌صورتِ یک متن.

    The visual style in force as one text: the style preset + colour theme + the owner's notes (the library composes them); the series' own pick wins."""
    from instai.styles import library

    vis = page.profile("visual")
    comp = library.compose_for(page, series)
    if comp["positive"]:
        return comp["positive"]
    base = next((s["prompt"] for s in formats.STYLES if s["key"] == vis["style_key"]), "")
    return ", ".join(x for x in (base, vis.get("style_notes", "")) if x)


@handler("story.research", resource=_resource("research_queries"), timeout=1800)
def research_job(ctx):
    """توضیحی‌ها: پرسش‌ها ⇐ منبع‌های واکشی‌شده (راستی‌آزمایی‌شده توسط سیستم) + منبع‌های مالک ⇐ ادعاهای منبع‌دار با برچسبِ موضع.

    Explainers: queries -> fetched sources (system-verified) + owner's sources -> sourced claims, stance-labelled."""
    ep = Episode.objects.select_related("series__page").get(pk=ctx.payload["episode_id"])
    topic = ctx.payload.get("topic") or ep.title or ep.series.title
    meta = episode_meta(ep)
    meta["topic"] = topic
    lang = ep.series.page.language
    fetcher = research.get_fetcher(ctx.payload.get("fetcher"))
    with _Llm(ctx, ep.series.page, "research_queries") as prov:
        ctx.progress(0.1, "queries")
        q = roles.researcher_queries(meta, provider=prov)
        queries = q.data["queries"]
        fetched: list[dict] = []
        for i, query in enumerate(queries[:6]):
            ctx.check()
            ctx.progress(0.2 + 0.3 * i / max(1, len(queries)), f"fetch: {query}")
            for item in fetcher.search(query, lang, 2):
                if not any(f["url"] == item["url"] and item["url"] for f in fetched):
                    fetched.append({**item, "id": len(fetched) + 1})
        for s in Source.objects.filter(page=ep.series.page, added_by="user").filter(episode=ep) | Source.objects.filter(series=ep.series, added_by="user"):
            if s.extract and not any(f.get("pk") == s.pk for f in fetched):
                fetched.append({"id": len(fetched) + 1, "pk": s.pk, "title": s.title, "url": s.url, "extract": s.extract, "verified": s.verified})
        ctx.progress(0.6, "claims")
        meta["sources"] = [{"id": f["id"], "title": f["title"], "extract": f["extract"][:1200]} for f in fetched]
        c = roles.researcher_claims(meta, provider=prov)
    out = services.store_research(ep, topic, queries, fetched, c.data)
    return {"episode_id": ep.pk, "sources": len(fetched), "claims": len(out["claims"]), "unsupported": out["unsupported_count"], "fetcher": fetcher.name}


@handler("story.continuity", resource=_resource("continuity"), timeout=900)
def continuity(ctx):
    """کارِ `story.continuity`: مدیرِ پیوستگی ورودی‌های حافظهٔ داستان را از فیلم‌نامه استخراج می‌کند."""
    ep = Episode.objects.select_related("series__page").get(pk=ctx.payload["episode_id"])
    meta = episode_meta(ep)
    meta["script"] = ep.script
    with _Llm(ctx, ep.series.page, "continuity") as prov:
        res = roles.continuity_manager(meta, provider=prov)
    n = services.apply_continuity(ep, res.data)
    return {"episode_id": ep.pk, "entries": n, "meta": res.meta()}
