"""API «لحن و احساسِ صدا»: فهرستِ حالت‌ها و توانِ هر موتور، توضیحِ صادقانهٔ «این لحن چگونه ساخته می‌شود»، لحنِ پیش‌فرضِ کانال، و لحنِ هر نمای یک قسمت (با منبعِ هر مقدار).

Voice-tone API: the emotion catalogue and what each engine can do, the honest explanation of how a tone is made, the channel default tone, and the resolved tone of
every shot of an episode (with the source of each value). Generating a sample is `POST /api/voices/preview` (production/api_voices.py).
"""
from __future__ import annotations

from django.shortcuts import get_object_or_404
from django.urls import path
from rest_framework.decorators import api_view
from rest_framework.response import Response

from instai.pages.models import ContentPage
from instai.story.models import Episode

from . import catalog, plan as plan_mod, resolve


@api_view(["GET"])
def tones(request):
    """GET /api/voice-tones ⇐ حالت‌ها، بازه‌ها، پیش‌فرض و توانِ هر موتور (`ENGINE_SUPPORT`)."""
    return Response({"emotions": catalog.public_catalog(), "ranges": catalog.RANGES, "default": catalog.DEFAULT_TONE,
                     "engines": {k: {"native": v["native"], "reference": v["reference"], "note_fa": v["note_fa"], "note_en": v["note_en"]}
                                 for k, v in plan_mod.ENGINE_SUPPORT.items()},
                     "honest_note_fa": "این‌ها تنظیمِ لحن‌اند، نه وعدهٔ نتیجه: هر موتور فقط بخشی از آن را خودش انجام می‌دهد و بقیه پس از ساخت اعمال می‌شود؛ با «نمونه» بشنوید.",
                     "honest_note_en": "These are tone settings, not a promise of a result: an engine does only part of it itself and the rest is applied after synthesis; listen with a sample."})


@api_view(["GET"])
def tone_plan(request):
    """GET /api/voice-tones/plan?emotion=&intensity=&speed=&pitch=&volume_db=&engine=&language=&page=&character= ⇐ برنامهٔ عددی و اینکه با این موتور چه چیزی بومی و چه چیزی پس‌پردازش است."""
    from instai.production import voices

    q = request.query_params
    lang = (q.get("language") or "fa")[:2]
    engine = voices.effective_engine(q.get("engine") or "auto", lang)
    if engine == "auto":
        engine = "fake"
    page = ContentPage.objects.filter(pk=q.get("page")).first() if q.get("page") else None
    char = None
    if q.get("character"):
        from instai.pages.models import Character

        char = Character.objects.filter(pk=q.get("character")).first()
    override = {k: q.get(k) for k in ("emotion", "intensity", "speed", "pitch", "volume_db") if q.get(k) not in (None, "")}
    t = resolve.for_page(page or (char.page if char else None), char, lang, override=override) if (page or char) else None
    if t is None:
        tone, sources = plan_mod.level_tones(override=override)
        t = {"tone": tone, "sources": sources, "plan": plan_mod.build_plan(tone), "clips": {}}
    return Response({"tone": t["tone"], "sources": t["sources"], "clips": sorted(t["clips"]),
                     "how": plan_mod.describe(engine, t["plan"], lang, has_clip=bool(resolve.pick_clip(t["plan"].chain, t["clips"])[1]))})


@api_view(["GET", "PUT"])
def page_tone(request, pk):
    """GET/PUT /api/pages/<pk>/voice-tone ⇐ لحنِ پیش‌فرضِ کانال (`audio.tone`) و «احساسِ فیلم‌نامه را بخوان» (`audio.tone_from_script`)؛ PUT فقط همین کلیدها را می‌نویسد."""
    page = get_object_or_404(ContentPage, pk=pk)
    if request.method == "PUT":
        upd: dict = {}
        if "tone" in request.data or "from_script" not in request.data:
            upd["tone"] = catalog.normalize_tone(request.data.get("tone", request.data))
        if "from_script" in request.data:
            upd["tone_from_script"] = bool(request.data.get("from_script"))
        page.set_profile("audio", upd)
    audio = page.profile("audio") or {}
    return Response({"tone": catalog.normalize_tone(audio.get("tone")), "from_script": bool(audio.get("tone_from_script")), "default": catalog.DEFAULT_TONE})


@api_view(["GET"])
def episode_tones(request, pk):
    """GET /api/episodes/<pk>/voice-tones ⇐ برای هر نمای دارایِ روایت: لحنِ نهایی، منبعِ هر مقدار، احساسِ نوشته‌شده در فیلم‌نامه و جایگزینِ خودِ نما."""
    from instai.story import services

    ep = get_object_or_404(Episode, pk=pk)
    rows = []
    for s in services.all_shots(ep):
        if not (s.narration or "").strip():
            continue
        t = resolve.for_shot(s, ep)         # (the script line's emotion counts only when the channel follows the script)
        rows.append({"shot": s.pk, "index": s.index, "speaker": s.speaker, "text": s.narration[:120], "tone": t["tone"], "sources": t["sources"],
                     "line_emotion": resolve.line_emotion(s, ep), "override": s.tone or {}, "has_clip": bool(resolve.pick_clip(t["plan"].chain, t["clips"])[1])})
    return Response({"episode": ep.pk, "shots": rows})


urlpatterns = [
    path("voice-tones", tones),
    path("voice-tones/plan", tone_plan),
    path("pages/<int:pk>/voice-tone", page_tone),
    path("episodes/<int:pk>/voice-tones", episode_tones),
]
