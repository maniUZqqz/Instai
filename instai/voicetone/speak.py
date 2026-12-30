"""ساختنِ یک خطِ گفتار با لحن: نمونهٔ مرجعِ هم‌احساس را برمی‌گزیند، پارامترهای بومیِ موتور را می‌فرستد، و بقیهٔ اثر را با `render/prosody.py` اعمال می‌کند؛ نتیجه می‌گوید «چه چیزی واقعاً اعمال شد». فراخوان: `production/pipeline.step_tts` و کارِ `voice.preview`.

Speak one line with a tone: choose the reference clip of the same emotion, pass the engine's own parameters, and apply the rest of the effect with `render/prosody.py`;
the result says what was REALLY applied (stored in the narration asset's provenance and shown on the screen).
"""
from __future__ import annotations

import dataclasses
import shutil
import tempfile
from pathlib import Path

from django.conf import settings

from instai.render import prosody

from . import catalog, loud, plan as plan_mod, pronounce, resolve, spoken


def tone_for_text(text: str, emotion: str) -> str:
    """نشانه‌گذاریِ پایانِ جمله را برای موتور درست می‌کند: جمله‌ای که نقطه/علامت ندارد، بسته به احساس «!» یا «.» می‌گیرد تا مدل لحنِ پایان را بشناسد.

    Make sure the sentence ends in punctuation the model reads as intonation: «!» for lively emotions, «.» otherwise. The text is otherwise untouched."""
    t = (text or "").rstrip()
    if not t or t[-1] in ".!?؟!…،؛:":
        return text
    return t + ("!" if emotion in ("excited", "happy", "angry", "playful") else ".")


def speak_line(ctx, tts, text: str, out: Path, voice: dict, lang: str, seed, tone_ctx: dict | None, *, speak=None):
    """یک خط را با لحنِ `tone_ctx` (خروجیِ `resolve.for_page/for_shot`) می‌سازد و در `out` می‌نویسد؛ `TTSResult` با فیلدِ `tone` (گزارشِ اعمال‌شده‌ها) برمی‌گرداند.

    بدونِ لحن (یا لحنِ پیش‌فرض بدونِ نمونه) هیچ پردازشی روی صدا نمی‌رود، جز یکسان شدنِ بلندی (`loud.even`) تا دو گویندهٔ یک فیلم هم‌بلند باشند.
    `speak` (اختیاری): تابعی با امضای `pipeline._speak` که خودِ موتور را صدا می‌زند؛ انیماتیک (`studio/animatic.py`) مسیرِ مستقیمِ خودش را می‌دهد تا لحن آنجا هم اعمال شود.

    Speak one line with the tone of `tone_ctx`; returns a TTSResult with a `tone` attribute (what was applied). Without a tone (or the default one) only the loudness is
    evened out (`loud.even`). `speak` (optional) replaces `pipeline._speak` (same signature): the animatic passes its own direct call so the tone applies there too."""
    from instai.production import pipeline

    speak = speak or pipeline._speak
    # numbers, prices, dates, phones and codes go to the engine as words («۰۹۱۲…» was read as a quantity); captions keep the digits
    # and hard Persian words get their vowel marks from the shared lexicon (voicetone/pronounce.py)
    written, text = text, pronounce.engine_text(spoken.spoken_text(text, lang), getattr(tts, "id", ""), lang)
    if not tone_ctx or catalog.is_default(tone_ctx["tone"]):
        res = speak(ctx, tts, text, out, voice, lang, seed)
        loud.even(out)
        heard = getattr(res, "heard", None)
        clock = getattr(res, "clock", None)               # زمانِ واقعیِ واژه‌ها از گوشِ برنامه؛ زیرنویس متنِ خودمان را رویش می‌نشاند
        if clock or (text != written and getattr(res, "words", None)):
            res = dataclasses.replace(res, words=clock or [])      # the engine's own word times spell the numbers out; captions must show the written text
        res.heard = heard
        res.tone = {"emotion": catalog.NEUTRAL, "applied": {}, "skipped": {}, "native": {}, "reference": None}
        return res
    tone, plan = tone_ctx["tone"], tone_ctx["plan"]
    chain = plan.chain
    emo_key, clip, exact = resolve.pick_clip(chain, tone_ctx.get("clips") or {}) if getattr(tts, "needs_reference", False) else (None, None, False)
    native, post, notes = plan_mod.split_for_engine(tts.id, plan, ref_matched=exact)
    params = plan_mod.engine_params(tts.id, native)
    v = dict(voice)
    if clip:
        v["reference"] = clip["path"]            # the clip of the emotion replaces the neutral reference (same person, same consent)
    work = Path(tempfile.mkdtemp(prefix="tone-", dir=settings.MEDIA_ROOT))
    try:
        raw = work / "raw.wav"
        res = speak(ctx, tts, tone_for_text(text, plan.emotion), raw, v, lang, seed, tone=params or None)
        device, heard, clock = getattr(res, "device", "local"), getattr(res, "heard", None), getattr(res, "clock", None)
        loud.even(raw)                            # پیش از لحن: بلندیِ خودِ لحن (زمزمه، فریاد) بعد از این می‌آید و می‌ماند
        level = plan_mod.bright_level(tts.id, text)
        info = prosody.process(raw, out, post, bright_level=level) if level else prosody.process(raw, out, post)
        retimed = bool({"tempo", "pause_scale"} & set(info["applied"]))       # the audio was stretched: word times the engine reported would be wrong now (captions then estimate from the real length)
        if clock:                                 # گوش پیش از لحن شنیده است: زمان‌ها با همان کش آمدنِ صدا جابه‌جا می‌شوند
            words = [{**w, "s": prosody.moved(w["s"], info), "e": prosody.moved(w["e"], info)} for w in clock]
        else:
            words = [] if retimed or text != written else res.words
        res = dataclasses.replace(res, path=out, seconds=float(info.get("seconds_after") or res.seconds), words=words)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    res.device, res.heard = device, heard
    res.tone = {"emotion": plan.emotion, "intensity": round(plan.intensity, 2), "sources": tone_ctx.get("sources"), "engine": tts.id, "native": params,
                "applied": info["applied"], "skipped": info["skipped"], "reference": {"emotion": emo_key, "id": clip["id"], "exact": exact} if clip else None,
                "plan": plan.as_dict()}
    return res
