"""کارهای تولیدِ قسمت: کیفریم‌ها، گفتار، کلیپ‌ها و مونتاژ. هر کار بعد از موفقیت توسطِ کارگر `pipeline.advance()` را می‌زند تا گامِ بعد در صف برود.

Production jobs: keyframes, narration, video clips, assembly. Each finishes by calling pipeline.advance(), which enqueues
the next missing step or moves the episode forward - so the chain is resumable and re-runnable at any point."""
from __future__ import annotations

from instai.core import settings_store
from instai.jobs.registry import handler
from instai.production import pipeline
from instai.story import services, states
from instai.story.models import Episode


def _ep(ctx) -> tuple[Episode, str]:
    """قسمت و حالتِ (پیش‌نویس/نهایی) کارِ تولید را از payload برمی‌دارد."""
    return Episode.objects.select_related("series__page").get(pk=ctx.payload["episode_id"]), ctx.payload.get("mode", "final")


def _image_resource(payload: dict) -> str:
    """منبعِ ساختِ تصویر: `cpu` برای موتورِ placeholder، وگرنه `gpu`."""
    return "cpu" if str(settings_store.effective("image_engine")) == "placeholder" else "gpu"


def _tts_resource(payload: dict) -> str:
    """منبعِ گفتار از روی موتورِ انتخاب‌شده: fake/piper/pocket ⇐ cpu، edge ⇐ net، بقیه ⇐ gpu یا منبعِ خودِ موتور."""
    eng = str(settings_store.effective("tts_engine") or "auto")
    if eng in ("fake", "piper", "pocket"):
        return "cpu"
    if eng == "edge":
        return "net"
    if eng == "moss":
        return "gpu"
    try:
        from instai.providers.tts import get_tts

        return get_tts().resource
    except Exception:  # noqa: BLE001
        return "cpu"


@handler("prod.keyframes", resource=_image_resource, timeout=6 * 3600)
def keyframes(ctx):
    """مرحلهٔ «کیفریم‌ها»ی تولید (`pipeline.step_keyframes`)."""
    ep, mode = _ep(ctx)
    return pipeline.step_keyframes(ctx, ep, mode)  # the worker calls pipeline.advance() once this job is marked done


@handler("prod.tts", resource=_tts_resource, timeout=3600)
def tts(ctx):
    """مرحلهٔ «روایت/گفتار» (`pipeline.step_tts`)."""
    ep, mode = _ep(ctx)
    return pipeline.step_tts(ctx, ep, mode)


@handler("prod.clips", resource="gpu", timeout=12 * 3600)
def clips(ctx):
    """مرحلهٔ «کلیپ‌های ویدئویی» (`pipeline.step_clips`، GPU، تا ۱۲ ساعت)."""
    ep, mode = _ep(ctx)
    return pipeline.step_clips(ctx, ep, mode)


@handler("prod.assemble", resource="cpu", timeout=3 * 3600)
def assemble(ctx):
    """مرحلهٔ «مونتاژ» (`pipeline.step_assemble`) و سپس کنترلِ کیفیتِ ویدئو؛ نتیجه با `qc_ok` و هشدارها برمی‌گردد."""
    from instai.assets.models import Asset

    ep, mode = _ep(ctx)
    res = pipeline.step_assemble(ctx, ep, mode)
    video = Asset.objects.get(pk=res["asset_id"])
    ctx.progress(0.97, "quality checks")
    report = pipeline.run_qc(ep, video)
    ep.qc = {**report, "asset_id": video.pk, "mode": mode}
    ep.save(update_fields=["qc", "updated_at"])
    ep.refresh_from_db()
    if ep.state == states.ASSEMBLY:
        services.transition(ep, states.QUALITY_REVIEW, reason="render finished", actor="system")
        if report["ok"]:
            services.transition(ep, states.READY_FOR_APPROVAL, reason=f"quality checks passed ({report['warnings']} warnings)", actor="system")
    return {**res, "qc_ok": report["ok"], "warnings": report["warnings"]}


@handler("language.film", resource=_tts_resource, timeout=3 * 3600)
def language_film(ctx):
    """فیلمِ زبانِ دوم از روی ترجمه (`production/second_language.film`). نامش `prod.` ندارد، چون شکستِ آن نباید قسمت را ناموفق کند."""
    from instai.production import second_language

    ep, _mode = _ep(ctx)
    return second_language.film(ctx, ep, str(ctx.payload.get("language") or ""))
