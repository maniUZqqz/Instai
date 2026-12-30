"""نقشِ عاملی که از روایتِ یک نما «برنامهٔ صحنه» می‌نویسد و نقشی که برنامه را از یک درخواست ویرایش می‌کند. مانندِ agents/roles.py: یک `call_json` با خروجیِ اعتبارسنجی‌شده؛ خروجیِ جعلی برای آزمون ثبت می‌شود.

The agent role that writes a SCENE PLAN from the narration of one shot, and the one that edits a plan from a request («make the title bigger»).

Same rules as agents/roles.py: a role is ONE validated call_json that returns a plain dict and never touches the database. The answer is NOT trusted: it goes
through specs.normalize_spec (known components only, every text limited, every colour a hex, the honesty rule applied) - and when the model is weak or
unreachable, fallback.make_plan builds the plan from the narration with no model at all, so a motion-graphics shot never waits for a model to be drawn.

A task `motion_plan` / `motion_patch` also exists for the fake provider (tests, demo mode): its answers are the deterministic ones.
"""
from __future__ import annotations

import logging

from instai.agents.runner import AgentError, call_json
from instai.providers import fake
from instai.providers.base import ProviderError

from . import contacts, fallback, promptkit, said_numbers, specs, timeline
from . import patch as patch_mod

log = logging.getLogger("instai.motion_plan")


def _fake_plan(meta: dict) -> dict:
    """پاسخِ ارائه‌دهندهٔ جعلی به یک درخواستِ `motion_plan`.

    The fake provider's answer to a `motion_plan` request: the deterministic plan (the same function the fallback uses)."""
    kit = meta.get("kit") or None
    plan = fallback.make_plan(str(meta.get("narration") or ""), float(meta.get("seconds") or 6), lang=meta.get("lang") or "fa", style=meta.get("style") or "", theme=meta.get("theme") or "",
                              size=meta.get("size") or "vertical", series=meta.get("series") or {}, platform=meta.get("platform") or "", sources=meta.get("sources"), kit=kit)
    for sc in plan["scenes"]:                         # only the components every prompt offers (the plan must pass the schema of the request)
        if sc["type"] == "steps":
            sc.update(type="list", items=[x["title"] for x in sc.pop("steps", []) if x.get("title")] or [sc.get("narration", "")[:100]], numbered=True)
    return plan


def _fake_patch(meta: dict) -> dict:
    """خروجیِ جعلیِ نقشِ ویرایش: از «قاعده‌های متنی» (`rules_patch`) استفاده می‌کند."""
    r = patch_mod.rules_patch(str(meta.get("request") or ""), meta.get("plan") or {"scenes": [{}]}, meta.get("lang") or "fa")
    return {"say": r["say"], "ops": r["ops"]}


fake._TASKS.update({"motion_plan": _fake_plan, "motion_patch": _fake_patch})


def salvage_scenes(scenes: list, allowed_sources=None) -> list:
    """صحنهٔ ناقصِ مدل (مثلاً تیترِ بی‌متن) کنار می‌رود و بقیه می‌ماند؛ پیش از این یک صحنهٔ خالی کلِ طرحِ خوب را دور می‌انداخت (همتای `salvage_scenes` در NM).

    Scenes that miss the field they need are dropped when a good one remains; if none is good the list comes back as it was and the caller refuses it."""
    good = []
    for i, sc in enumerate(scenes):
        try:
            specs.normalize_scene(sc, i, None, allowed_sources)
        except specs.SpecError as e:
            log.info("motion plan: scene %s of the model dropped (%s)", i + 1, str(e)[:120])
            continue
        good.append(sc)
    return good or scenes


def write_plan(narration: str, *, seconds: float, kit: dict, style: str = "", theme: str = "", size: str = "vertical", lang: str = "fa", series: dict | None = None,
               platform: str = "", sources=None, allowed_sources=None, provider=None, shows: str = "") -> tuple[dict, dict]:
    """⇐ `(طرح، info)`؛ طرح معتبر است و مجموعش `seconds` ثانیه (صحنه‌ها با شات دوباره زمان‌بندی می‌شوند). `shows` = آنچه استوری‌بورد خواسته نشان داده شود.

    => (plan, info). The plan is validated and its total is `seconds` long (the scenes are re-timed to the shot). info = {origin: 'ai'|'fallback', why?: str, model?, attempts?}.
    A provider that cannot answer (Ollama off, model missing, the answer unusable after the retries) gives the deterministic plan: never an error."""
    ids = None
    meta = {"narration": narration, "shows": shows, "seconds": seconds, "lang": lang, "style": style, "theme": theme, "size": size, "series": series or {}, "platform": platform,
            "sources": sources, "kit": kit}
    facts = " ".join(f"{s.get('title') or ''} {s.get('extract') or ''}" for s in sources or () if isinstance(s, dict))
    try:
        prompt = promptkit.build_prompt(narration, kit=kit, size=size, lang=lang, seconds=seconds, series=series, platform=platform, ids=ids, shows=shows, facts=facts)
        res = call_json("motion_plan", prompt["schema"], system=prompt["system"], user=prompt["user"], meta=meta, provider=provider, max_tokens=1500, temperature=0.5)
        data = res.data
        scenes = [s for s in (data.get("scenes") or []) if isinstance(s, dict)]
        if not scenes:
            raise AgentError("motion_plan: no scenes", errors=["no scenes"])
        scenes, invented = said_numbers.true_numbers(scenes, f"{narration}\n{facts}")
        if invented and invented >= len(scenes):                                 # همهٔ طرح نمودارِ عددِ ساختگی بود: طرحِ قطعی جمله‌ها را یکی‌یکی و هم‌زمان با گوینده می‌آورد
            raise AgentError("motion_plan: numbers nobody says", errors=["numbers that are not in the narration"])
        scenes = salvage_scenes(scenes, allowed_sources)
        ser = series or {}
        scenes = contacts.true_contacts(scenes, handle=str(ser.get("handle") or ""), channel=str(ser.get("channel") or ""),
                                        known=" ".join([narration, *(str(v) for v in ser.values() if isinstance(v, str)), *(str(a) for a in allowed_sources or ())]))
        plan = specs.normalize_spec({"style": style, "theme": theme, "size": size, "lang": lang, "series": series or {}, "platform": platform, "scenes": scenes},
                                    max_total=specs.MAX_TOTAL_S * 2, allowed_sources=allowed_sources, kit=kit)
        plan = retime(plan, seconds, kit)
        return plan, {"origin": "ai", "model": res.model, "attempts": res.attempts}
    except (AgentError, specs.SpecError) as e:       # a weak answer: the deterministic plan (never stall on a model)
        why = f"{type(e).__name__}: {e}"
        log.info("motion plan: the model answer was not usable (%s); the deterministic plan is used", why[:200])
    except ProviderError as e:                       # Ollama off / no model / API trouble: the plan does not need one
        why = f"provider: {e}"
        log.info("motion plan: no model (%s); the deterministic plan is used", why[:200])
    plan = fallback.make_plan(narration, seconds, lang=lang, style=style, theme=theme, size=size, series=series, platform=platform, sources=sources, kit=kit,
                              allowed_sources=allowed_sources)
    return plan, {"origin": "fallback", "why": why[:300]}


def retime(plan: dict, seconds: float, kit: dict) -> dict:
    """طولِ صحنه‌ها را مقیاس می‌دهد تا مجموعِ طرح (با هم‌پوشانیِ گذارها) برابرِ طولِ شات شود.

    Scale the scene durations so the plan's total (transitions overlap) equals the shot's length; word timings are estimated from the narration pieces."""
    scenes = [dict(s) for s in plan["scenes"]]
    base = {k: v for k, v in plan.items() if k not in ("scenes", "total_s", "safe")}
    secs = [max(1.0, float(s.get("duration") or 3)) for s in scenes]
    for _ in range(4):
        for s, d in zip(scenes, secs):
            s["duration"] = round(max(1.0, min(specs.MAX_SCENE_S, d)), 2)
        tot = timeline.total_seconds({**base, "scenes": scenes}, kit)
        if abs(tot - seconds) < 0.06:
            break
        secs = [d * seconds / max(0.1, tot) for d in secs]
    tl = timeline.compute({**base, "scenes": scenes}, kit=kit)
    spoken, words_total = 0.0, sum(max(1, len((s.get("narration") or "").split())) for s in scenes)
    for s, st, fr in zip(scenes, tl["starts"], tl["frames"]):
        nar = s.get("narration") or ""
        span = seconds * max(1, len(nar.split())) / max(1, words_total)
        if nar and not s.get("cues"):
            s["cues"] = fallback.estimate_cues(nar, min(span, fr / tl["fps"]), start=max(0.05, spoken - st / tl["fps"] + 0.05))
        spoken += span
    return specs.normalize_spec({**base, "scenes": scenes}, max_total=max(seconds + 2, specs.MAX_TOTAL_S), kit=kit)


def write_patch(plan: dict, request: str, *, lang: str = "fa", provider=None) -> dict:
    """یک درخواست («عنوان را بزرگ‌تر کن») ⇐ `{"ops": [...]}` وصله.

    A request («make the title bigger») => {"ops": [...], "say": "...", "by": "model"|"rules"}. The rules of patch.rules_patch answer without a model; a model is
    asked only when they do not understand and a provider is reachable. Every op is checked by patch.apply_patch later (nothing is trusted)."""
    r = patch_mod.rules_patch(request, plan, lang)
    if r["ops"]:
        return {**r, "by": "rules"}
    try:
        prompt = promptkit.build_patch_prompt(plan, request)
        res = call_json("motion_patch", prompt["schema"], system=prompt["system"], user=prompt["user"], meta={"request": request, "plan": plan, "lang": lang},
                        provider=provider, max_tokens=700, temperature=0.2)
        ops = [o for o in (res.data.get("ops") or []) if isinstance(o, dict)][: patch_mod.MAX_OPS]
        if ops:
            return {"ops": ops, "say": str(res.data.get("say") or "")[:240], "say_fa": "", "say_en": "", "by": "model"}
    except (AgentError, ProviderError) as e:
        log.info("motion patch: no model answer (%s)", str(e)[:200])
    return {**r, "by": "rules"}
