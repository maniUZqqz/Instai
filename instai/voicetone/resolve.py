"""خواندنِ لایه‌های لحن از دیتابیس: لحنِ پیش‌فرضِ کانال (پروفایلِ صدای صفحه)، لحنِ پیش‌فرضِ شخصیت (`VoiceCast.tone` و سرعتِ قدیمیِ آن)، احساسِ نوشته‌شده در خطِ فیلم‌نامه، و جایگزینِ همین نما (`Shot.tone`)؛ همراه با نمونه‌های مرجعِ هر احساس. فراخوان: `production/pipeline.py`، `jobs/handlers/studio.py`، `api.py`.

Reads the tone levels from the database: the channel default (the page's audio profile), the character default (`VoiceCast.tone` and its older `speed`), the emotion the script
wrote on the line, and the override of this very shot (`Shot.tone`), together with the reference clips per emotion. The merge itself is `plan.level_tones`.
"""
from __future__ import annotations

from instai.assets import storage as asset_storage

from . import catalog, plan as plan_mod


def channel_tone(page) -> dict:
    """لحنِ پیش‌فرضِ کانال: `audio.tone` از پروفایلِ صدای صفحه (نرمال‌شده)."""
    return catalog.normalize_tone((page.profile("audio") or {}).get("tone"), partial=True)


def _cast(character, language: str):
    """انتخابِ صدای (VoiceCast) یک شخصیت برای یک زبان یا None."""
    if character is None:
        return None
    from instai.production.models import VoiceCast

    return VoiceCast.objects.select_related("reference").filter(character=character, language=(language or "fa")[:2]).first()


def character_tone(character, language: str, *, legacy_speed: bool = True) -> dict:
    """لحنِ پیش‌فرضِ شخصیت برای یک زبان: `VoiceCast.tone`؛ سرعتِ قدیمیِ انتخابِ صدا (غیر از ۱٫۰) هم به‌عنوان `speed` می‌آید.

    `legacy_speed=False` آن سرعتِ قدیمی را نمی‌آورد: فقط برای هشِ روایت (`production/pipeline.narration_hash`)؛ آن سرعت از پیش در خودِ «صدا»ی هش هست،
    پس روایتِ قسمت‌هایی که پیش از 0.26 ساخته شده‌اند کهنه نمی‌شود و دوباره ساخته نمی‌شود (بازبینیِ 0.26.0).

    The character's default tone for a language: `VoiceCast.tone`; the older cast `speed` (when not 1.0) counts as the `speed` key. `legacy_speed=False` leaves that
    older speed out: used only for the narration hash, where the speed is already part of the hashed voice, so narration built before 0.26 is not made stale."""
    cast = _cast(character, language)
    if cast is None:
        return {}
    t = catalog.normalize_tone(cast.tone, partial=True)
    if legacy_speed and "speed" not in t and abs(float(cast.speed or 1.0) - 1.0) >= 0.005:
        t["speed"] = catalog.normalize_tone({"speed": cast.speed}, partial=True).get("speed", 1.0)
    return t


def emotion_clips(character, language: str) -> dict:
    """نمونه‌های مرجعِ هر احساس برای شخصیت: `{emotion: {id, path}}`؛ فقط نمونه‌های رضایت‌دارِ زیرمجموعهٔ مرجعِ انتخاب‌شدهٔ همین زبان.

    The per-emotion reference clips of a character: {emotion: {id, path}}; only consented clips that belong to the cast's chosen reference."""
    cast = _cast(character, language)
    if cast is None or not cast.reference_id:
        return {}
    return clips_of(cast.reference)


def clips_of(base) -> dict:
    """نمونه‌های مرجعِ هر احساسِ یک مرجعِ پایه: `{emotion: {id, path}}` (فقط رضایت‌دار و با فایلِ موجود).

    The per-emotion clips of one base reference: {emotion: {id, path}} (consented and with an existing file only)."""
    out: dict = {}
    for r in base.emotion_clips.select_related("asset").order_by("id"):
        if not (r.consent_given and r.consent_text.strip()) or not r.asset_id or not asset_storage.storage.exists(r.asset.path):
            continue
        out[r.emotion] = {"id": r.pk, "path": str(asset_storage.storage.path_for(r.asset.path))}
    return out


def line_emotion(shot, ep) -> str:
    """احساسِ نوشته‌شده در فیلم‌نامه برای متنِ این نما (مطابقتِ متنِ همسان؛ وگرنه هم‌ترتیبی وقتی تعدادِ نما و بلوک برابر است).

    The emotion the script wrote for this shot's text: the block with the same text, else the block at the same position when shots and blocks are equal in number."""
    blocks = (ep.script or {}).get("blocks") or []
    text = (shot.narration or "").strip()
    if not blocks or not text:
        return ""
    for b in blocks:
        if str(b.get("text", "")).strip() == text:
            return str(b.get("emotion") or "")
    from instai.story import services

    shots = [s for s in services.all_shots(ep) if (s.narration or "").strip()]
    narr = [b for b in blocks if str(b.get("text", "")).strip()]
    if len(shots) == len(narr):
        for i, s in enumerate(shots):
            if s.pk == shot.pk:
                return str(narr[i].get("emotion") or "")
    return ""


def for_page(page, character=None, language: str = "fa", *, line: str = "", shot_tone: dict | None = None, override: dict | None = None,
             planned: dict | None = None, legacy_speed: bool = True) -> dict:
    """لحنِ نهایی برای یک گوینده: `{tone, sources, plan, clips}`. `legacy_speed`: ببینید `character_tone`.

    The final tone for a speaker: {tone, sources, plan (TonePlan), clips (per-emotion reference clips)}."""
    tone, sources = plan_mod.level_tones(channel=channel_tone(page), character=character_tone(character, language, legacy_speed=legacy_speed), line_emotion=line,
                                         shot=shot_tone, override=override, planned=planned)
    return {"tone": tone, "sources": sources, "plan": plan_mod.build_plan(tone), "clips": emotion_clips(character, language)}


def for_shot(shot, ep, *, legacy_speed: bool = True, language: str = "") -> dict:
    """لحنِ نهایی برای یک نما (کانال < شخصیت < خطِ فیلم‌نامه < برنامهٔ گویندگی < جایگزینِ نما). `legacy_speed=False` فقط برای هشِ روایت.

    The final tone of a shot (channel < character < script line < approved narration plan < shot override). `legacy_speed=False` only for the narration hash."""
    from instai.production import pipeline, studio_plans

    page = pipeline.page_of(ep)
    char = page.characters.filter(name=shot.speaker).first() if shot.speaker else None
    lang = (language or page.language or "fa")[:2]                          # `language`: the film in a second language (production/second_language.py)
    line = line_emotion(shot, ep) if (page.profile("audio") or {}).get("tone_from_script") else ""        # only when the channel asked to follow the script
    return for_page(page, char, lang, line=line, shot_tone=getattr(shot, "tone", None), planned=studio_plans.tone(shot, ep), legacy_speed=legacy_speed)


def pick_clip(chain: list[str], clips: dict) -> tuple[str | None, dict | None, bool]:
    """اولین نمونهٔ مرجعِ موجود در زنجیرهٔ احساس: `(احساسِ نمونه, نمونه, دقیقاً همان احساس؟)`؛ نبود ⇐ `(None, None, False)`.

    The first available reference clip along the emotion chain: (clip emotion, clip, exact match?); none ⇒ (None, None, False)."""
    for i, key in enumerate(chain):
        if key in clips:
            return key, clips[key], i == 0
    return None, None, False
