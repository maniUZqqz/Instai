"""فیلمِ زبانِ دوم: همان تصویرها و کلیپ‌ها، با گفتار و زیرنویسِ ترجمه‌شده (`Episode.translations`، ساختهٔ کارِ `studio.translate`).

تا ۰٫۳۶ ترجمه ساخته می‌شد ولی به فیلم نمی‌رسید. حالا:
- `start` کارِ `language.film` را در صف می‌گذارد؛ `film` گفتارِ هر نما را به زبانِ دوم می‌سازد و با `pipeline.step_assemble(lang=...)` مونتاژ می‌کند.
- چیزی از فیلمِ اصلی عوض نمی‌شود: نقشِ دارایی‌ها جداست (`narration_en`، `clip_en`، `final_en`، `subs_en`)، وضعیتِ قسمت و کاور دست نمی‌خورد، شکستش قسمت را خراب نمی‌کند.
- تصویر دوباره ساخته نمی‌شود، پس پیش‌نیازش فیلمِ اصلیِ همان قسمت است. نوشتهٔ داخلِ موشن‌گرافیک به زبانِ اصلی می‌ماند و گزارش می‌شود.

The film in the second language: the same pictures and clips with translated speech and subtitles. Nothing of the original film changes: the assets have their own roles, the episode
state and the cover are untouched, and a failure never fails the episode.
"""
from __future__ import annotations

from instai.assets.models import Asset
from instai.core.errors import DomainError
from instai.jobs import queue
from instai.story import services

LANGS = ("fa", "en")
NAMES = {"fa": ("فارسی", "Persian"), "en": ("انگلیسی", "English")}


def role(base: str, lang: str) -> str:
    """نقشِ دارایی برای زبانِ دوم (`final` ⇒ `final_en`)؛ بی زبان همان نقش."""
    return f"{base}_{lang}" if lang else base


def text_of(shot, ep, lang: str) -> str:
    """گفتارِ ترجمه‌شدهٔ یک نما یا ""."""
    return str((((ep.translations or {}).get(lang) or {}).get("shots") or {}).get(str(shot.pk)) or "").strip()


def voice_for(shot, ep, lang: str) -> dict:
    """صدای گویندهٔ نما به زبانِ دوم: انتخابِ صدای همان شخصیت برای همان زبان؛ نبود ⇐ همان موتور با صدای پیش‌فرضِ آن زبان (صدای فارسیِ Piper انگلیسی را درست نمی‌خواند)."""
    from . import pipeline, voices

    page = pipeline.page_of(ep)
    char = page.characters.filter(name=shot.speaker).first() if shot.speaker else None
    v = voices.resolve(char, lang, page)
    if v["source"] in ("page", "character") and v["engine"] in ("piper", "edge", "auto"):
        v["voice"] = ""
    return {k: v[k] for k in ("engine", "voice", "reference", "speed", "consent_ok")}


def narration_hash(shot, ep, lang: str) -> str:
    """هشِ ورودی‌های گفتارِ زبانِ دوم (متن، صدا، لحن)."""
    from instai.voicetone import plan, resolve

    from . import pipeline

    tone = resolve.for_shot(shot, ep, legacy_speed=False, language=lang)
    return pipeline._h("tts", lang, text_of(shot, ep, lang), voice_for(shot, ep, lang), plan.hash_part(tone["tone"], ""))


def spoken_shots(ep) -> list:
    """نماهایی که در فیلمِ اصلی گفتار دارند."""
    return [s for s in services.all_shots(ep) if s.narration.strip()]


def outdated(ep, lang: str) -> list[int]:
    """شمارهٔ نماهایی که متنِ اصلی‌شان بعد از ترجمه عوض شده یا ترجمه ندارند."""
    tr = (ep.translations or {}).get(lang) or {}
    source = tr.get("source") or {}
    return [i for i, s in enumerate(services.all_shots(ep), 1) if s.narration.strip()
            and (not text_of(s, ep, lang) or (str(s.pk) in source and source[str(s.pk)].strip() != s.narration.strip()))]


def film_mode(ep) -> str | None:
    """حالتی که فیلمِ اصلی در آن ساخته شده: نهایی، وگرنه پیش‌نمایش، وگرنه None."""
    made = set(Asset.objects.filter(episode=ep, shot__isnull=True, role__in=("final", "preview"), is_current=True).values_list("role", flat=True))
    return "final" if "final" in made else ("preview" if made else None)


def check(ep, lang: str) -> str:
    """پیش‌نیازها را می‌سنجد و حالتِ ساخت را برمی‌گرداند؛ کمبود ⇐ DomainError با راهِ حل."""
    if lang not in LANGS or lang == (ep.series.page.language or "fa")[:2]:
        raise DomainError("validation_error", "زبانِ دوم باید با زبانِ خودِ فیلم فرق داشته باشد.", message_en="The second language must differ from the film's own language.", http_status=400)
    if lang not in (ep.translations or {}):
        raise DomainError("not_ready", "اول قسمت را ترجمه کنید.", message_en="Translate the episode first.")
    old = outdated(ep, lang)
    if old:
        raise DomainError("not_ready", f"متنِ نمای {'، '.join(map(str, old[:8]))} ترجمه ندارد یا بعد از ترجمه عوض شده است؛ دوباره ترجمه کنید.",
                          message_en=f"Shot {', '.join(map(str, old[:8]))} has no translation, or its text changed afterwards; translate again.")
    mode = film_mode(ep)
    if mode is None:
        raise DomainError("not_ready", "اول فیلمِ اصلی را بسازید؛ فیلمِ زبانِ دوم از همان تصویرها ساخته می‌شود.", message_en="Make the original film first; the second language uses the same pictures.")
    return mode


def start(ep, lang: str):
    """کارِ ساختِ فیلمِ زبانِ دوم را در صف می‌گذارد (همان ورودی ⇐ همان کار، اگر هنوز در صف است)."""
    mode = check(ep, lang)
    return queue.enqueue("language.film", {"episode_id": ep.pk, "language": lang, "mode": mode}, episode=ep, page=ep.series.page,
                         title=f"فیلمِ {NAMES[lang][0]}: {ep.title or ep.number}"[:160])


def film(ctx, ep, lang: str) -> dict:
    """گفتار، مونتاژ و کنترلِ کیفیتِ فیلمِ زبانِ دوم. خروجی: همان خروجیِ `step_assemble` با `language` و `qc_ok`."""
    from instai.providers.tts import get_tts
    from instai.voicetone import resolve

    from . import pipeline

    mode = check(ep, lang)
    todo = [s for s in spoken_shots(ep) if not pipeline.asset_ok(pipeline.current(s, role("narration", lang)), narration_hash(s, ep, lang))]
    for i, shot in enumerate(todo):
        ctx.check()
        ctx.progress(0.3 * i / len(todo), f"narration {i + 1}/{len(todo)}")
        voice = voice_for(shot, ep, lang)
        tts = get_tts(voice["engine"] if voice["engine"] != "auto" else None)
        if lang not in tts.languages:
            raise DomainError("not_ready", f"موتورِ گفتارِ «{tts.label}» {NAMES[lang][0]} بلد نیست؛ در بخشِ صدا برای این زبان موتورِ دیگری انتخاب کنید.",
                              message_en=f"The speech engine «{tts.label}» does not speak {NAMES[lang][1]}; pick another one for this language under Voices.")
        pipeline.narrate(ctx, ep, shot, text=text_of(shot, ep, lang), voice=voice, lang=lang, tts=tts, tone=resolve.for_shot(shot, ep, language=lang),
                         digest=narration_hash(shot, ep, lang), role=role("narration", lang))
    painted = [str(i) for i, s in enumerate(services.all_shots(ep), 1) if s.technique == "motion_graphics"]
    if painted:
        ctx.log_bi(f"نوشته‌های داخلِ تصویرِ نمای {'، '.join(painted[:8])} به زبانِ اصلی می‌ماند.", f"The words drawn in shot {', '.join(painted[:8])} stay in the original language.", "warning")
    res = pipeline.step_assemble(ctx, ep, mode, lang=lang)
    video = Asset.objects.get(pk=res["asset_id"])
    report = pipeline.run_qc(ep, video)
    video.provenance = {**(video.provenance or {}), "qc": report}
    video.save(update_fields=["provenance"])
    return {**res, "language": lang, "qc_ok": report["ok"], "warnings": report["warnings"]}


def save_lines(ep, lang: str, lines: dict) -> None:
    """اصلاحِ دستیِ ترجمهٔ نماها: `{شناسهٔ نما: متن}`؛ فقط نماهای همین قسمت و متنِ ناخالی."""
    tr = dict((ep.translations or {}).get(lang) or {})
    if not tr or not isinstance(lines, dict):
        raise DomainError("not_ready", "اول قسمت را ترجمه کنید.", message_en="Translate the episode first.")
    own = {str(s.pk) for s in spoken_shots(ep)}
    fixed = {str(k): " ".join(str(v).split())[:1500] for k, v in lines.items() if str(k) in own and str(v).strip()}
    tr["shots"] = {**(tr.get("shots") or {}), **fixed}
    tr["source"] = {**(tr.get("source") or {}), **{str(s.pk): s.narration for s in spoken_shots(ep) if str(s.pk) in fixed}}
    ep.translations = {**ep.translations, lang: tr}
    ep.save(update_fields=["translations", "updated_at"])


def status(ep) -> list[dict]:
    """برای هر زبانِ ترجمه‌شده: خط‌ها با متنِ اصلی، نماهای کهنه، و ویدیوی ساخته‌شده (اگر هست) با این‌که هنوز با متنِ فعلی می‌خواند یا نه."""
    from . import pipeline

    out = []
    for lang in (ep.translations or {}):
        if lang not in LANGS:
            continue
        shots = services.all_shots(ep)
        video = Asset.objects.filter(episode=ep, shot__isnull=True, role__in=(role("final", lang), role("preview", lang)), is_current=True).order_by("-id").first()
        out.append({"language": lang, "ready": film_mode(ep) is not None, "outdated": outdated(ep, lang),
                    "lines": [{"shot": s.pk, "number": i, "source": s.narration, "text": text_of(s, ep, lang)} for i, s in enumerate(shots, 1) if s.narration.strip()],
                    "video": {"id": video.pk, "url": video.url, "role": video.role, "duration_sec": video.duration_sec, "created_at": video.created_at,
                              "stale": video.input_hash != pipeline.film_hash(ep, video.role.split("_")[0], lang)} if video else None})
    return out
