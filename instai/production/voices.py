"""انتخابِ صدا: برای هر شخصیت و هر زبان (fa/en) کدام موتور و صدا بگوید، و قاعده‌های رضایت برای صداهای کلون‌شده. ترتیبِ تعیین برای یک نما: `VoiceCast` ⇐ `Character.voice` (قدیمی) ⇐ پیش‌فرضِ موتور. فراخوان: production/pipeline.step_tts، production/api_voices.py.

Voice casting: which engine and voice speak for a character, per language (fa / en), and the consent rules for cloned voices.

Resolution order for a shot: VoiceCast(character, language) -> Character.voice (older free-form JSON) -> the ready voice that fits the look of the
character (`suit`, written by the storyboard) -> the page's narration voice (audio profile) -> engine defaults per language. A cloned voice is only ever used when its recording carries the owner's consent.
"""
from __future__ import annotations

import base64
import binascii
import re
import tempfile
import wave
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from instai.assets import storage as asset_storage
from instai.core.errors import DomainError
from instai.providers import tts as tts_mod

CONSENT_TEMPLATE_FA = ("تأیید می‌کنم که صاحبِ این صدا ({person}) خودم هستم یا رضایتِ او را گرفته‌ام که از روی صدایش یک صدای مصنوعی ساخته شود "
                       "و فقط برای «{purpose}» به کار رود. از این صدا برای فریب یا جعلِ هویت استفاده نمی‌شود و هر وقت صاحبِ صدا بخواهد پاک می‌شود.")
CONSENT_TEMPLATE_EN = ("I confirm that I am the owner of this voice ({person}) or have their consent to make a synthetic voice from it, to be used only for "
                       "\"{purpose}\". It will not be used to deceive or impersonate, and it will be deleted whenever the voice owner asks.")
MIN_REF_SECONDS, MAX_REF_SECONDS = 3.0, 30.0


def language_of(page) -> str:
    """زبانِ دو حرفیِ صفحه (پیش‌فرض fa)."""
    return (page.language or "fa")[:2]


def resolve(character, language: str, page=None) -> dict:
    """`{engine, voice, reference, speed, source, ref_id, consent_ok}` برای یک شخصیت.

    {engine, voice, reference, speed, source, ref_id, consent_ok} for one character; `character` may be None (narrator)."""
    from instai.production.models import VoiceCast

    language = (language or "fa")[:2]
    cast = VoiceCast.objects.select_related("reference__asset").filter(character=character, language=language).first() if character else None
    if cast:
        ref_path, ref_id, consent_ok = "", None, True
        if cast.reference_id:
            ref = cast.reference
            ref_id = ref.pk
            consent_ok = bool(ref.consent_given and ref.consent_text.strip())
            if consent_ok and ref.asset_id and asset_storage.storage.exists(ref.asset.path):
                ref_path = str(asset_storage.storage.path_for(ref.asset.path))
        return {"engine": cast.engine or "auto", "voice": cast.voice_id, "reference": ref_path, "speed": cast.speed, "source": "cast",
                "ref_id": ref_id, "consent_ok": consent_ok}
    cv = (character.voice if character else None) or {}
    per_lang = (cv.get("voices_by_language") or {}).get(language) or {}      # the pre-production casting step stores voices per language here
    if per_lang.get("engine"):
        cv = {**cv, "engine": per_lang["engine"], "voice_id": per_lang.get("voice_id", "")}
    aud = page.profile("audio") if page is not None else {}
    engine = cv.get("engine") or aud.get("narration_engine") or "auto"
    if not cv.get("engine") and not cv.get("voice_id") and language == "fa" and engine in ("auto", "moss") and cv.get("auto") in tts_mod.moss_presets():
        return {"engine": engine, "voice": cv["auto"], "reference": "", "speed": 1.0, "source": "look", "ref_id": None, "consent_ok": True}
    return {"engine": engine, "voice": cv.get("voice_id") or aud.get("narration_voice") or "",
            "reference": cv.get("reference") or "", "speed": 1.0, "source": "character-language" if per_lang.get("engine") else ("character" if cv.get("engine") else "page"), "ref_id": None, "consent_ok": True}


def effective_engine(engine: str, language: str) -> str:
    """موتوری که واقعاً حرف می‌زند («auto» = MOSS وقتی آماده است، وگرنه Piper).

    The engine that will really speak ("auto" = MOSS when it is ready, else Piper)."""
    if engine != "auto":
        return engine
    try:
        return tts_mod.get_tts().id
    except Exception:  # noqa: BLE001
        return "auto"


def default_voice(engine: str, language: str) -> str:
    """صدای پیش‌فرضِ یک موتور برای یک زبان."""
    return tts_mod.DEFAULT_VOICES.get(engine, {}).get(language[:2], "")


def gender(character, page) -> str:
    """جنسِ صدایی که این شخصیت (یا راوی، وقتی character خالی است) با آن حرف می‌زند: «female»، «male»، یا خالی وقتی موتور نمی‌گوید. هرگز خطا نمی‌دهد.

    مجریِ حرف‌زن (`depth_shots`) و کارگردانِ هنری (`agents/director.py`) از همین می‌فهمند مجری زن است یا مرد، تا صدا و چهره یکی باشد."""
    try:
        language = language_of(page)
        said = resolve(character, language, page)
        ready = tts_mod.moss_presets().get(said["voice"])
        if ready:
            return ready["gender"]
        engine = effective_engine(said["engine"], language)
        name = said["voice"] or default_voice(engine, language)
        rows = next((p.voices(language) for p in tts_mod.all_engines() if p.id == engine), [])
        found = next((r.get("gender") for r in rows if r["id"] == name), "")
        return found if found in ("female", "male") else ""
    except Exception:  # noqa: BLE001 - صفحهٔ نیمه‌کاره یا موتورِ خاموش
        return ""


_BIG = re.compile(r"\b(?:lion|bear|wolf|tiger|elephant|donkey|horse|camel|bull|rooster|owl|giant|dragon|king|grandfather)\b", re.I)


def kind_of(look: str) -> str:
    """صدایی که به یک ظاهرِ انگلیسی می‌خورد: مرد ⇐ «male»؛ زن، بچه و جانورِ کوچک ⇐ «female» (در دوبله هم پسربچه را خانم‌ها می‌گویند)؛ معلوم نیست ⇐ خالی."""
    from instai.agents import cast

    head = (look or "").split(",")[0]
    if re.search(r"\b(?:boy|girl|child|kid|baby)\b", head, re.I):
        return "female"
    male, female = bool(cast._MALE.search(head) or cast._BEARD.search(look or "") or _BIG.search(head)), bool(cast._FEMALE.search(head))
    if male != female:
        return "male" if male else "female"
    return "" if male or not head.strip() or re.search(r"\b(?:person|character|figure|people)\b", head, re.I) else "female"


def suit(character, look: str, page) -> str:
    """برای شخصیتی که کسی صدایش را انتخاب نکرده، صدای آمادهٔ هم‌جنسِ ظاهرش را می‌گذارد (`Character.voice["auto"]`). خروجی: شناسهٔ صدا یا خالی.

    چرا: همهٔ گفت‌وگوهای یک فیلم با یک صدای زن گفته می‌شد، مرد هم (۱۴۰۵/۱۰/۰۸). صدای راوی کنار گذاشته می‌شود و از بقیه کم‌کارترین برداشته می‌شود تا دو نفرِ یک گفت‌وگو یک صدا نداشته باشند.
    انتخابِ صاحبِ صفحه (VoiceCast یا صدای قدیمیِ شخصیت) همیشه مقدم است و این هرگز رویش نمی‌نویسد. که صدا می‌زند: `agents/cast.remember`."""
    from instai.production.models import VoiceCast

    kind = kind_of(look)
    if not kind or character.voice or VoiceCast.objects.filter(character=character).exists():
        return ""
    narrator = resolve(None, language_of(page), page)["voice"] or default_voice("moss", language_of(page))
    busy = [(c.voice or {}).get("auto") for c in page.characters.all()]
    rows = [r["id"] for r in tts_mod.moss_presets().values() if r["gender"] == kind and r["id"] != narrator]
    if narrator != "lora" and kind == "female":
        rows.append("lora")
    if not rows:
        return ""
    character.voice = {"auto": min(rows, key=lambda i: (busy.count(i), rows.index(i)))}
    character.save(update_fields=["voice"])
    return character.voice["auto"]


def automatic(character, page) -> dict:
    """صدایی که برنامه خودش برای این شخصیت گذاشته (`suit`) با نامِ نمایشی: `{id, label, gender}`. اگر صاحبِ صفحه صدایی انتخاب کرده یا صدای خودکاری نیست ⇐ `{}`.

    فقط برای نمایش است: کارتِ «انتخاب صدا»ی استودیو (`studio/preprod.casting_rows`) می‌نویسد «خودکار: آرش» به‌جای «صدا ندارد»."""
    said = resolve(character, language_of(page), page)
    if said["source"] != "look":
        return {}
    rows = next((p.voices("fa") for p in tts_mod.all_engines() if p.id == "moss"), [])
    row = next((r for r in rows if r["id"] == said["voice"]), None)
    return {"id": row["id"], "label": row["label"], "gender": row["gender"]} if row else {}


def engines_payload(language: str = "fa") -> list[dict]:
    """هرچه انتخابگرِ صدا لازم دارد.

    Everything the voice picker needs: availability, licence badge/warning (fa+en), languages, voices."""
    out = []
    for p in tts_mod.all_engines() + [tts_mod.FakeTTS()]:
        ok, detail = p.available()
        lic = p.licence_info()
        out.append({"id": p.id, "label": p.label, "available": ok, "detail": detail, "resource": p.resource, "languages": list(p.languages),
                    "online": p.online, "needs_reference": p.needs_reference, "licence": p.licence, "commercial": lic["commercial"],
                    "badge": lic["badge"], "warning": lic["warning"], "warning_text": lic["warning_text"],
                    "default_voice": default_voice(p.id, language), "voices": p.voices(language) if ok or p.id == "moss" else []})     # نام‌های MOSS ثابت‌اند: وقتی سیستمِ پردازش خاموش است هم دیده می‌شوند
    return out


def save_reference(character, *, language: str, label: str, person_name: str, consent_given: bool, consent_text: str, purpose: str,
                   audio_b64: str, filename: str = "reference.wav", emotion: str = "neutral", base=None):
    """یک ضبطِ با رضایت را به‌صورتِ VoiceReference (و یک Assetِ صوتی) ذخیره می‌کند. `emotion` و `base`: نمونهٔ مرجعِ یک احساس برای یک مرجعِ پایه (همان فرد و همان رضایت).

    Store a consented recording as a VoiceReference (+ an audio Asset). Rejects missing consent and unusable audio.
    `emotion` / `base`: a per-emotion clip of an existing base reference (same person, same consent)."""
    from instai.production.models import VoiceReference
    from instai.render import ffmpeg

    if not consent_given or not (consent_text or "").strip():
        raise DomainError("validation_error", "بدون رضایتِ صاحبِ صدا نمی‌توان صدایی ساخت: متنِ رضایت را تأیید کنید.", http_status=400,
                          details={"consent_given": ["required"]})
    try:
        raw = base64.b64decode(audio_b64 or "", validate=False)
    except (binascii.Error, ValueError):
        raw = b""
    if len(raw) < 1000:
        raise DomainError("validation_error", "فایل صدا خالی یا خراب است.", http_status=400, details={"audio": ["invalid"]})
    tmpdir = Path(tempfile.mkdtemp(prefix="vref-", dir=settings.MEDIA_ROOT))
    try:
        src = tmpdir / ("in" + (Path(filename).suffix.lower() or ".wav")[:6])
        src.write_bytes(raw)
        wav = tmpdir / "ref.wav"
        try:
            ffmpeg.run(["-i", str(src), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)])
            with wave.open(str(wav), "rb") as w:
                seconds = w.getnframes() / float(w.getframerate())
                frames = w.readframes(min(w.getnframes(), 24000 * 30))
        except Exception as e:  # noqa: BLE001
            raise DomainError("validation_error", "فایل صدا خوانده نشد؛ WAV یا MP3 بدهید.", http_status=400, details={"audio": [str(e)[:80]]}) from e
        if not MIN_REF_SECONDS <= seconds <= MAX_REF_SECONDS:
            raise DomainError("validation_error", f"طول نمونهٔ صدا باید بین {MIN_REF_SECONDS:.0f} و {MAX_REF_SECONDS:.0f} ثانیه باشد (الان {seconds:.1f}).",
                              http_status=400, details={"audio": ["length"]})
        import array
        import math

        samples = array.array("h", frames[: len(frames) // 2 * 2])
        rms = math.sqrt(sum(x * x for x in samples) / max(1, len(samples))) / 32768.0
        if rms < 0.003:
            raise DomainError("validation_error", "صدای ضبط‌شده تقریباً بی‌صداست؛ دوباره ضبط کنید.", http_status=400, details={"audio": ["silent"]})
        ref = VoiceReference.objects.create(character=character, language=language[:2], label=label or person_name, person_name=person_name,
                                            consent_given=True, consent_text=consent_text.strip(), consented_at=timezone.now(), purpose=purpose,
                                            emotion=emotion, base=base)
        asset = asset_storage.register(wav, f"characters/{character.pk}/voice/ref{ref.pk}.wav", kind="audio", role="reference", page=character.page,
                                       provenance={"voice_reference": ref.pk, "person": person_name, "consent": True})
        ref.asset = asset
        ref.save(update_fields=["asset"])
        return ref
    finally:
        import shutil

        shutil.rmtree(tmpdir, ignore_errors=True)


def save_emotion_clip(base, *, emotion: str, audio_b64: str, filename: str = "clip.wav"):
    """نمونهٔ مرجعِ یک احساس را برای یک مرجعِ پایه ذخیره می‌کند؛ رضایتِ مرجعِ پایه (همان صاحبِ صدا) به همین نمونه هم می‌رسد و هر احساس یک نمونه دارد (نمونهٔ تازه جایگزین می‌شود).

    Store the clip of one emotion for a base reference. The base's consent (same voice owner) carries over; one clip per emotion (a new one replaces the old)."""
    from instai.voicetone import catalog

    key = catalog.canonical(emotion)
    if not key or key == catalog.NEUTRAL:
        raise DomainError("validation_error", "احساسِ این نمونه را از فهرست انتخاب کنید (به‌جز «خنثی»؛ نمونهٔ خنثی همان مرجعِ پایه است).", http_status=400,
                          details={"emotion": ["invalid"]})
    if base.base_id:
        raise DomainError("validation_error", "نمونهٔ احساس را باید برای مرجعِ پایه ثبت کرد، نه برای نمونهٔ دیگرِ احساس.", http_status=400, details={"base": ["invalid"]})
    if not (base.consent_given and base.consent_text.strip()):
        raise DomainError("validation_error", "مرجعِ پایه رضایت‌نامه ندارد.", http_status=400)
    old = list(base.emotion_clips.filter(emotion=key))
    ref = save_reference(base.character, language=base.language, label=f"{base.label or base.person_name} - {key}", person_name=base.person_name,
                         consent_given=True, consent_text=base.consent_text, purpose=base.purpose, audio_b64=audio_b64, filename=filename, emotion=key, base=base)
    for r in old:                          # replaced only after the new clip was accepted
        r.delete()
    return ref


def ref_dict(r) -> dict:
    """صدای مرجع (برچسب، نامِ صاحب، رضایت، هدف، احساس) را برای API می‌سازد."""
    return {"id": r.pk, "character": r.character_id, "language": r.language, "label": r.label, "person_name": r.person_name,
            "consent_given": r.consent_given, "consented_at": r.consented_at, "purpose": r.purpose, "emotion": r.emotion, "base": r.base_id,
            "audio_url": r.asset.url if r.asset_id else None, "duration_sec": r.asset.duration_sec if r.asset_id else None}


def cast_dict(c) -> dict:
    """انتخابِ صدای یک شخصیت (موتور، صدا، مرجع، مجوز) را برای API می‌سازد."""
    lic = tts_mod.licence_of(c.engine if c.engine != "auto" else "moss")
    return {"id": c.pk, "character": c.character_id, "language": c.language, "engine": c.engine, "voice_id": c.voice_id,
            "reference": c.reference_id, "speed": c.speed, "tone": c.tone or {}, "licence": lic if c.engine != "auto" else None}
