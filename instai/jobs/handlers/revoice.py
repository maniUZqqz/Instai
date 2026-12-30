"""کارهای «تغییرِ صدا»: `voice.listen` (ضبط ⇐ متنِ زمان‌دار) و `voice.change` (همان حرف با صدای دیگر). کارِ اصلی در voicetone/revoice.py است.

The two jobs of the voice changer: hear a recording, say it again in another voice."""
from __future__ import annotations

from instai.jobs.registry import handler

from .studio import _preview_resource


@handler("voice.listen", resource="gpu", timeout=1800)
def voice_listen(ctx):
    """ضبطِ `asset_id` را به جمله‌های زمان‌دار تبدیل می‌کند."""
    from instai.assets.models import Asset
    from instai.voicetone import revoice

    ctx.progress(0.05, "listening")
    return revoice.hear(ctx, Asset.objects.get(pk=ctx.payload["asset_id"]), str(ctx.payload.get("language") or "fa"))


@handler("voice.change", resource=_preview_resource, timeout=7200)
def voice_change(ctx):
    """جمله‌های `lines` را با صدای خواسته‌شده می‌گوید و سرِ زمان‌های ضبط می‌چیند؛ صدای یک شخص فقط با رضایتِ ثبت‌شده."""
    from instai.assets.models import Asset
    from instai.production.models import VoiceReference
    from instai.providers.base import ProviderError
    from instai.voicetone import revoice

    p, ref = ctx.payload, None
    if p.get("reference_id"):
        ref = VoiceReference.objects.select_related("asset").get(pk=p["reference_id"])
        if not ref.consent_given:
            raise ProviderError("no consent recorded for this voice", retryable=False, code="consent_missing")
    return revoice.change(ctx, Asset.objects.get(pk=p["asset_id"]), p["lines"], engine=str(p.get("engine") or "auto"), voice=str(p.get("voice") or ""), reference=ref,
                          keep=p.get("keep_timing") is not False, tone=p.get("tone") or None, language=str(p.get("language") or "fa"))
