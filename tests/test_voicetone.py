"""آزمونِ «لحن و احساسِ صدا»: فهرستِ حالت‌ها و واژه‌های هم‌معنی، ادغامِ لایه‌ها، تقسیمِ کار میانِ موتور و پس‌پردازش، پس‌پردازشِ واقعیِ پروزودی با ffmpeg (اندازه‌گیریِ اثر)، نمونهٔ مرجعِ هر احساس، API و خطِ تولید.

Voice tone: the emotion catalogue and its synonyms, the level merge, the engine / post-processing split, the REAL prosody post-processing with ffmpeg (the effect is measured),
per-emotion reference clips, the API and the production pipeline."""
from __future__ import annotations

import base64
import json
import math
import struct
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pytest

from tests.conftest import finish

pytestmark = pytest.mark.django_db(transaction=True)


def speechlike(path: Path, *, seconds: float = 3.0, rate: int = 24000, amp: float = 0.1, pauses: bool = True) -> Path:
    """تابعِ کمکیِ آزمون: یک wav گفتارمانند (انفجارهای ۲۲۰ هرتز با مکثِ ۰٫۴ ثانیه میانشان)."""
    n = int(seconds * rate)
    t = np.arange(n) / rate
    sig = amp * (np.sin(2 * np.pi * 220 * t) + 0.4 * np.sin(2 * np.pi * 440 * t))
    if pauses:
        cyc = 0.9
        gate = ((t % cyc) < 0.5).astype(np.float32)
        sig = sig * gate
    pcm = (np.clip(sig, -1, 1) * 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return path


def tone_wav_b64(seconds: float = 4.0) -> str:
    """تابعِ کمکیِ آزمون: wav ۲۰۰ هرتز به‌صورتِ base64 (برای بارگذاری نمونهٔ مرجع)."""
    import io

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(b"".join(struct.pack("<h", int(0.3 * 32767 * math.sin(2 * math.pi * 200 * i / 24000))) for i in range(int(seconds * 24000))))
    return base64.b64encode(buf.getvalue()).decode()


# ------------------------------------------------------------------ catalogue

def test_catalogue_has_fifteen_emotions_with_both_languages():
    """آزمون: ۱۵ حالت (از 0.27 «قصه‌گو» هم هست)، هر کدام با نامِ فارسی و انگلیسی و توضیح، و `neutral` بی‌اثر است."""
    from instai.voicetone import catalog

    assert len(catalog.EMOTIONS) == 15 and catalog.NEUTRAL in catalog.EMOTIONS and "storyteller" in catalog.EMOTIONS
    for e in catalog.EMOTIONS.values():
        assert e.fa and e.en and e.hint_fa and e.hint_en, e.key
        assert all(r in catalog.EMOTIONS for r in e.refs), e.key
    n = catalog.EMOTIONS["neutral"]
    assert (n.speed, n.pitch, n.gain, n.pause) == (1.0, 0.0, 0.0, 1.0)


def test_script_words_in_both_languages_map_to_catalogue_keys():
    """آزمون: واژه‌ی احساسِ فیلم‌نامه (فارسی/انگلیسی/عبارت) به کلیدِ فهرست می‌رسد؛ ناشناخته ⇐ None."""
    from instai.voicetone.catalog import canonical

    assert canonical("هیجان") == "excited" and canonical("آرام") == "calm" and canonical("tense") == "anxious"
    assert canonical("  Excited ") == "excited" and canonical("غمگین") == "sad" and canonical("شاد و پرانرژی") == "happy"
    assert canonical("چیزِ ناشناخته") is None and canonical("") is None and canonical(None) is None and canonical("zzz") is None
    assert canonical("whisper") == "whisper" and canonical("رازآلود") == "mysterious"


def test_normalize_tone_full_and_partial():
    """آزمون: لحنِ کامل همیشه کامل و در بازه است؛ لحنِ جزئی کلیدِ نیامده را نمی‌سازد (ارث می‌برد)."""
    from instai.voicetone import catalog

    full = catalog.normalize_tone({"emotion": "هیجان", "intensity": 5, "speed": "abc", "pitch": -99})
    assert full == {"emotion": "excited", "intensity": 1.0, "speed": 1.0, "pitch": -6.0, "volume_db": 0.0}
    part = catalog.normalize_tone({"emotion": "x", "speed": 1.2}, partial=True)
    assert part == {"speed": 1.2}
    assert catalog.normalize_tone(None) == catalog.DEFAULT_TONE and catalog.normalize_tone("junk", partial=True) == {}
    assert catalog.is_default(catalog.DEFAULT_TONE) and not catalog.is_default({"emotion": "sad"}) and not catalog.is_default({"speed": 1.2})


# ------------------------------------------------------------------ plan

def test_levels_merge_in_priority_order():
    """آزمون: کانال < شخصیت < خطِ فیلم‌نامه < نما < دستی؛ هر لایه فقط کلیدهای خودش را عوض می‌کند و منبعِ هر کلید ثبت می‌شود."""
    from instai.voicetone.plan import level_tones

    tone, src = level_tones(channel={"emotion": "warm", "intensity": 0.5}, character={"speed": 0.9, "emotion": "calm"}, line_emotion="هیجان",
                            shot={"intensity": 0.9}, override=None)
    assert tone["emotion"] == "excited" and src["emotion"] == "line"
    assert tone["intensity"] == 0.9 and src["intensity"] == "shot" and tone["speed"] == 0.9 and src["speed"] == "character"
    tone2, src2 = level_tones(channel={"emotion": "warm"}, line_emotion="نامشخص", override={"emotion": "sad"})
    assert tone2["emotion"] == "sad" and src2["emotion"] == "manual" and src2["pitch"] == "default"


def test_intensity_scales_the_effect_and_neutral_is_flat():
    """آزمون: شدت اثر را خطی ضرب می‌کند؛ صفر یا خنثی ⇐ هیچ تغییری؛ سرعت و زیروبمیِ دستی روی آن می‌نشینند."""
    from instai.voicetone.plan import build_plan

    flat = build_plan({"emotion": "neutral", "intensity": 1.0})
    assert (flat.tempo, flat.pitch_st, flat.gain_db, flat.pause_scale, flat.squeeze) == (1.0, 0.0, 0.0, 1.0, 0.0) and flat.chain == []
    half, full = build_plan({"emotion": "excited", "intensity": 0.5}), build_plan({"emotion": "excited", "intensity": 1.0})
    assert 1.0 < half.tempo < full.tempo and full.tempo == pytest.approx(1.12) and half.tempo == pytest.approx(1.06)
    assert half.pitch_st == pytest.approx(0.9) and full.pitch_st == pytest.approx(1.8) and full.pause_scale < 1.0
    assert build_plan({"emotion": "excited", "intensity": 0.0}).tempo == 1.0
    sad = build_plan({"emotion": "sad", "intensity": 1.0, "speed": 1.1, "pitch": 1.0})
    assert sad.tempo == pytest.approx(0.87 * 1.1) and sad.pitch_st == pytest.approx(-1.4 + 1.0) and sad.pause_scale > 1.0
    assert full.chain == ["excited", "happy", "playful"]


def test_split_for_engine_and_engine_parameters():
    """آزمون: هر موتور فقط آنچه می‌پذیرد را بومی می‌گیرد و بقیه به پس‌پردازش می‌رسد؛ پارامترهای Piper/Edge/MOSS درست ترجمه می‌شوند."""
    from instai.voicetone.plan import build_plan, engine_params, split_for_engine

    plan = build_plan({"emotion": "excited", "intensity": 1.0})
    native, post, _ = split_for_engine("edge", plan)                 # 0.30: speed is post-processed for every engine (tests/test_voicech2.py)
    assert set(native) == {"pitch_st", "gain_db"} and post["tempo"] == pytest.approx(1.12) and "pause_scale" in post and "treble_db" in post
    p = engine_params("edge", dict(native, tempo=1.12))                 # the translation itself still works when a caller passes a tempo
    assert p["rate"] == "+12%" and p["pitch"].endswith("Hz") and p["pitch"].startswith("+") and p["volume"].startswith("+")
    native, post, _ = split_for_engine("piper", plan)
    assert "tempo" not in native and "variation" in native and "pitch_st" in post and "tempo" in post
    assert engine_params("piper", dict(native, tempo=1.12))["length_scale"] == pytest.approx(0.893, abs=0.001) and "noise_scale" in engine_params("piper", native)
    native, post, _ = split_for_engine("moss", plan)
    assert set(native) == {"variation"} and "tempo" in post
    assert engine_params("moss", native)["temperature"] > 0.8
    native, post, _ = split_for_engine("fake", plan)
    assert native == {} and post["tempo"] == pytest.approx(1.12)
    # a clip of the very emotion already carries part of the delivery: half of the effect is applied afterwards
    _, post2, notes = split_for_engine("piper", plan, ref_matched=True)
    assert post2["tempo"] == pytest.approx(1.06) and post2["pitch_st"] == pytest.approx(0.9) and notes["reference_matched"]
    # MOSS (0.30, measured on the real engine): the clip barely moves the output, so the FULL effect is kept; 0.32: the tempo is nominal (x1.5 overshot)
    _, post3, notes3 = split_for_engine("moss", plan, ref_matched=True)
    assert post3["tempo"] == pytest.approx(1.12) and post3["pitch_st"] == pytest.approx(1.8) and notes3["reference_post_share"] == 1.0


def test_hash_part_is_empty_for_the_default_tone():
    """آزمون: لحنِ پیش‌فرض به هش چیزی نمی‌افزاید (روایت‌های قدیمی کهنه نمی‌شوند)؛ هر لحنِ دیگر یا نمونهٔ مرجع هش را عوض می‌کند."""
    from instai.voicetone import plan

    assert plan.hash_part({}) == "" and plan.hash_part({"emotion": "neutral", "intensity": 0.2}) == ""
    a, b = plan.hash_part({"emotion": "sad"}), plan.hash_part({"emotion": "sad", "intensity": 0.9})
    assert a and b and a != b and plan.hash_part({"emotion": "sad"}, "7") != a and plan.hash_part({}, "7") != ""


def test_describe_is_honest_about_what_the_engine_does():
    """آزمون: توضیحِ «چگونه ساخته می‌شود» برای MOSS می‌گوید نمونهٔ مرجع لازم است و بدونِ آن پس‌پردازش؛ هیچ ادعای «احساسِ بومی» نمی‌کند."""
    from instai.voicetone.plan import ENGINE_SUPPORT, build_plan, describe

    plan = build_plan({"emotion": "sad", "intensity": 0.8})
    d = describe("moss", plan, "fa")
    assert d["reference_supported"] and not d["uses_reference_clip"] and "tempo" in d["post"] and "نمونه" in d["note"]
    assert describe("moss", plan, "fa", has_clip=True)["uses_reference_clip"]
    assert "emotion" not in ENGINE_SUPPORT["moss"]["native"]
    assert describe("edge", plan, "en")["note"].startswith("Edge TTS takes pitch and volume")      # 0.30: speed is post-processed


# ------------------------------------------------------------------ prosody (real ffmpeg, measured)

def test_prosody_tempo_changes_the_duration(tmp_path, ffmpeg_available):
    """آزمون: سرعتِ ۱٫۲۵ برابر، مدت را حدودِ ۰٫۸ می‌کند (اندازه‌گیریِ واقعی)."""
    from instai.render import prosody

    src = speechlike(tmp_path / "a.wav")
    info = prosody.process(src, tmp_path / "b.wav", {"tempo": 1.25})
    a, b = prosody.analyze(src), prosody.analyze(tmp_path / "b.wav")
    assert b["seconds"] == pytest.approx(a["seconds"] / 1.25, rel=0.06) and info["applied"]["tempo"] == 1.25 and not info["skipped"]


@pytest.mark.parametrize("rubberband", [True, False])
def test_prosody_pitch_shift_with_both_methods(tmp_path, ffmpeg_available, monkeypatch, rubberband):
    """آزمون: زیروبمیِ +۴ نیم‌پرده هم با rubberband و هم با راهِ پشتیبانِ asetrate بسامدِ پایه را حدودِ ۱٫۲۶ برابر می‌کند و مدت را ثابت نگه می‌دارد."""
    from instai.render import prosody

    if rubberband and not prosody.has_rubberband():
        pytest.skip("this ffmpeg build has no rubberband filter")
    monkeypatch.setattr(prosody, "has_rubberband", lambda: rubberband)
    src = speechlike(tmp_path / "a.wav", pauses=False, seconds=2.0)
    info = prosody.process(src, tmp_path / "b.wav", {"pitch_st": 4.0})
    a, b = prosody.analyze(src), prosody.analyze(tmp_path / "b.wav")
    assert b["f0_hz"] / a["f0_hz"] == pytest.approx(2 ** (4 / 12), rel=0.07)
    assert b["seconds"] == pytest.approx(a["seconds"], rel=0.05)
    assert info["applied"]["pitch_method"] == ("rubberband" if rubberband else "asetrate")


def test_prosody_gain_pauses_and_noop(tmp_path, ffmpeg_available):
    """آزمون: بلندی +۶ دسی‌بل، مکث‌ها ۱٫۵ برابر، و برنامهٔ خنثی فقط رونوشت می‌دهد."""
    from instai.render import prosody

    src = speechlike(tmp_path / "a.wav", amp=0.05)
    a = prosody.analyze(src)
    prosody.process(src, tmp_path / "g.wav", {"gain_db": 6.0})
    assert prosody.analyze(tmp_path / "g.wav")["rms_db"] - a["rms_db"] == pytest.approx(6.0, abs=0.8)
    info = prosody.process(src, tmp_path / "p.wav", {"pause_scale": 1.5})
    p = prosody.analyze(tmp_path / "p.wav")
    assert info["applied"]["pauses_changed"] >= 2 and p["pause_sec"] > a["pause_sec"] * 1.25 and p["seconds"] > a["seconds"]
    info = prosody.process(src, tmp_path / "n.wav", {"tempo": 1.0, "gain_db": 0.0})
    assert info["applied"] == {} and (tmp_path / "n.wav").read_bytes() == src.read_bytes()


def test_prosody_never_raises_and_reports_what_it_could_not_do(tmp_path, ffmpeg_available, monkeypatch):
    """آزمون: اگر ffmpeg شکست بخورد، مکث‌ها (numpy) همچنان اعمال می‌شود، بقیه در `skipped` می‌آید و فایلِ خروجی همیشه هست؛ فایلِ خراب بی‌خطا رونوشت می‌شود."""
    from instai.render import ffmpeg, prosody

    def boom(*a, **k):
        """تابعِ کمکیِ آزمون: ffmpeg را خراب می‌کند."""
        raise ffmpeg.FFmpegError("no filter")

    monkeypatch.setattr(ffmpeg, "run", boom)
    src = speechlike(tmp_path / "a.wav")
    info = prosody.process(src, tmp_path / "b.wav", {"tempo": 1.2, "pause_scale": 1.5})
    assert (tmp_path / "b.wav").exists() and "pause_scale" in info["applied"] and "tempo" in info["skipped"]
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"not a wav")
    info = prosody.process(bad, tmp_path / "c.wav", {"tempo": 1.2})
    assert (tmp_path / "c.wav").read_bytes() == b"not a wav" and "all" in info["skipped"]


def test_prosody_plan_is_clamped():
    """آزمون: برنامهٔ نابجا به بازهٔ مجاز می‌رسد و کلیدِ ناشناخته می‌افتد."""
    from instai.render import prosody

    c = prosody.clamp_plan({"tempo": 9, "pitch_st": -50, "gain_db": "x", "bogus": 1})
    assert c == {"tempo": 2.0, "pitch_st": -8.0}
    f, applied = prosody.build_filters({"tempo": 1.1, "pitch_st": 2, "bass_db": 2, "squeeze": 0.5, "gain_db": -3}, 24000, rubberband=False)
    assert any(x.startswith("asetrate=") for x in f) and f[-1].startswith("alimiter") and applied["gain_db"] == -3


# ------------------------------------------------------------------ speaking a line with a tone

class StubReferenceEngine:
    """موتورِ ساختگیِ آزمون که مثلِ MOSS مرجع می‌خواهد و پارامترهای بومی و مرجعِ دریافتی را ثبت می‌کند."""

    id, label, resource, licence = "moss", "stub", "cpu", "n/a"
    needs_reference = True
    accepts_tone = True
    online = False

    def __init__(self):
        """تابعِ کمکیِ آزمون: فهرستِ فراخوانی‌ها."""
        self.calls = []

    def synthesize(self, text, out_path, *, voice=None, language="fa", seed=None, reference=None, tone=None):
        """تابعِ کمکیِ آزمون: wav می‌سازد و آنچه گرفته را ثبت می‌کند."""
        from instai.providers.tts import TTSResult

        self.calls.append({"text": text, "reference": reference, "tone": tone})
        speechlike(Path(out_path), seconds=2.0)
        return TTSResult(Path(out_path), 2.0, "moss", voice or "x", 24000, 0.0)


def test_word_times_move_with_the_stretched_audio(tmp_path, ffmpeg_available):
    """آزمون: گوش پیش از لحن می‌شنود؛ بعد از کش آمدنِ مکث‌ها و آهسته شدنِ صدا زمانِ هر واژه همان‌جایی است که در فایلِ نهایی شنیده می‌شود."""
    from instai.render import prosody

    src = speechlike(tmp_path / "a.wav")
    info = prosody.process(src, tmp_path / "b.wav", {"tempo": 0.85, "pause_scale": 1.6})
    (a, sr), (b, sr2) = prosody.read_wav(src), prosody.read_wav(tmp_path / "b.wav")
    loud = lambda data, rate: [end / rate for _s, end in prosody.silent_runs(data, rate) if 0.05 * rate < _s and end < len(data) - 0.05 * rate]
    before, after = loud(a, sr), loud(b, sr2)
    assert before and len(before) == len(after) and [prosody.moved(t, info) for t in before] == pytest.approx(after, abs=0.06)
    assert prosody.moved(1.25, {}) == 1.25 and prosody.moved(info["seconds_before"], info) == pytest.approx(info["seconds_after"], abs=0.05)


def test_speak_line_default_tone_is_the_old_path(tmp_path):
    """آزمون: لحنِ پیش‌فرض یعنی هیچ پردازشی؛ موتور پارامترِ لحن نمی‌گیرد."""
    from instai.providers.tts import FakeTTS
    from instai.voicetone import plan as tone_plan
    from instai.voicetone import speak

    tts = FakeTTS()
    FakeTTS.last_tone = {"stale": True}
    tone = {"tone": {"emotion": "neutral", "intensity": 0.6, "speed": 1.0, "pitch": 0.0, "volume_db": 0.0}, "sources": {}, "plan": tone_plan.build_plan({}), "clips": {}}
    res = speak.speak_line(None, tts, "سلام دنیا", tmp_path / "o.wav", {"voice": "fake", "reference": ""}, "fa", 1, tone)
    assert res.tone["applied"] == {} and FakeTTS.last_tone is None and (tmp_path / "o.wav").exists()
    res2 = speak.speak_line(None, tts, "سلام دنیا", tmp_path / "o2.wav", {"voice": "fake", "reference": ""}, "fa", 1, None)
    assert res2.seconds == res.seconds


def test_speak_line_applies_the_tone_and_reports_it(tmp_path, ffmpeg_available):
    """آزمون: «هیجان‌زده» تندتر و کوتاه‌تر از «غمگین» می‌شود (روی همان متن) و گزارشِ اعمال‌شده‌ها درست است."""
    from instai.providers.tts import FakeTTS
    from instai.voicetone import plan as tone_plan
    from instai.voicetone import speak

    def run(emotion):
        """تابعِ کمکیِ آزمون: یک خط را با یک احساس می‌سازد."""
        tone, src = tone_plan.level_tones(override={"emotion": emotion, "intensity": 1.0})
        ctx = {"tone": tone, "sources": src, "plan": tone_plan.build_plan(tone), "clips": {}}
        return speak.speak_line(None, FakeTTS(), "این یک جملهٔ آزمایشی برای شنیدنِ تفاوتِ لحن است", tmp_path / f"{emotion}.wav", {"voice": "fake", "reference": ""}, "fa", 1, ctx)

    neutral = FakeTTS().synthesize("این یک جملهٔ آزمایشی برای شنیدنِ تفاوتِ لحن است.", tmp_path / "n.wav")
    fast, slow = run("excited"), run("sad")
    assert fast.seconds < slow.seconds and fast.seconds < neutral.seconds < slow.seconds + 0.5
    assert fast.tone["applied"]["tempo"] == pytest.approx(1.12, abs=0.01) and slow.tone["applied"]["tempo"] == pytest.approx(0.87, abs=0.01)
    assert fast.tone["emotion"] == "excited" and fast.tone["engine"] == "fake" and fast.tone["reference"] is None


def test_speak_line_uses_the_reference_clip_of_the_emotion_and_halves_the_post_effect(tmp_path, ffmpeg_available):
    """آزمون: با موتورِ نیازمندِ مرجع، نمونهٔ همان احساس جایگزینِ مرجعِ خنثی می‌شود، دمای نمونه‌برداری می‌رود و اثرِ پس‌پردازش نصف می‌شود؛ احساسِ هم‌خانواده هم می‌تواند جایگزین شود."""
    from instai.voicetone import plan as tone_plan
    from instai.voicetone import speak

    tone, src = tone_plan.level_tones(override={"emotion": "excited", "intensity": 1.0})
    plan = tone_plan.build_plan(tone)
    eng = StubReferenceEngine()
    ctx = {"tone": tone, "sources": src, "plan": plan, "clips": {"excited": {"id": 5, "path": str(tmp_path / "ex.wav")}}}
    res = speak.speak_line(None, eng, "سلام", tmp_path / "o.wav", {"voice": "", "reference": str(tmp_path / "base.wav")}, "fa", 1, ctx)
    assert eng.calls[0]["reference"] == str(tmp_path / "ex.wav") and eng.calls[0]["tone"]["temperature"] > 0.8
    assert res.tone["reference"] == {"emotion": "excited", "id": 5, "exact": True} and res.tone["applied"]["tempo"] == pytest.approx(1.12, abs=0.01)
    # (0.30) a MOSS-like engine keeps the FULL post effect even with the clip (REF_POST_SHARE); other engines halve it. 0.32: no tempo gain
    # no clip of "excited", but one of "happy" (the next emotion of its chain): used, with the FULL post effect
    eng2 = StubReferenceEngine()
    ctx2 = {**ctx, "clips": {"happy": {"id": 6, "path": str(tmp_path / "hp.wav")}}}
    res2 = speak.speak_line(None, eng2, "سلام", tmp_path / "o2.wav", {"voice": "", "reference": str(tmp_path / "base.wav")}, "fa", 1, ctx2)
    assert eng2.calls[0]["reference"] == str(tmp_path / "hp.wav") and res2.tone["reference"]["exact"] is False
    assert res2.tone["applied"]["tempo"] == pytest.approx(1.12, abs=0.01)          # MOSS-like: full effect, nominal tempo (0.32)
    # no clip at all: the base reference stays and the whole effect is post-processed
    eng3 = StubReferenceEngine()
    speak.speak_line(None, eng3, "سلام", tmp_path / "o3.wav", {"voice": "", "reference": str(tmp_path / "base.wav")}, "fa", 1, {**ctx, "clips": {}})
    assert eng3.calls[0]["reference"] == str(tmp_path / "base.wav")


def test_word_times_of_the_engine_are_dropped_when_the_audio_was_stretched(tmp_path, ffmpeg_available):
    """آزمون: اگر موتور زمانِ کلمه‌ها را داده باشد و پس‌پردازش سرعت را عوض کند، زمان‌ها نادرست می‌شود و حذف می‌شوند (زیرنویس از طولِ واقعی تخمین می‌زند)؛ اگر زمان عوض نشده بماند."""
    from instai.providers.tts import FakeTTS
    from instai.voicetone import plan as tone_plan
    from instai.voicetone import speak

    class WithWords(FakeTTS):
        """موتورِ ساختگی که زمانِ کلمه‌ها را هم می‌دهد."""

        def synthesize(self, *a, **k):
            """مثلِ FakeTTS ولی با `words`."""
            r = super().synthesize(*a, **k)
            r.words = [{"w": "سلام", "s": 0.0, "e": 0.5}]
            return r

    def run(emotion, intensity):
        """تابعِ کمکیِ آزمون."""
        tone, src = tone_plan.level_tones(override={"emotion": emotion, "intensity": intensity})
        ctx = {"tone": tone, "sources": src, "plan": tone_plan.build_plan(tone), "clips": {}}
        return speak.speak_line(None, WithWords(), "سلام دنیا", tmp_path / f"{emotion}.wav", {"voice": "fake", "reference": ""}, "fa", 1, ctx)

    assert run("neutral", 0.6).words == [{"w": "سلام", "s": 0.0, "e": 0.5}]
    assert run("excited", 1.0).words == []
    assert run("angry", 0.0).words != []                      # intensity 0: nothing was applied, so the times are still right


def test_end_punctuation_helper():
    """آزمون: جملهٔ بی‌نشانهٔ پایان بسته به احساس «!» یا «.» می‌گیرد؛ نشانه‌دار دست نمی‌خورد."""
    from instai.voicetone.speak import tone_for_text

    assert tone_for_text("سلام", "excited") == "سلام!" and tone_for_text("سلام", "sad") == "سلام." and tone_for_text("سلام؟", "sad") == "سلام؟" and tone_for_text("", "sad") == ""


# ------------------------------------------------------------------ providers: the engines' own parameters

def test_piper_gets_its_own_flags(tmp_path, monkeypatch):
    """آزمون: Piper سرعت و تنوع را با پرچم‌های خودش می‌گیرد."""
    import subprocess

    from instai.core import runtime
    from instai.providers.tts import PiperTTS

    onnx = tmp_path / "v.onnx"
    onnx.write_bytes(b"x")
    (tmp_path / "v.onnx.json").write_text("{}")
    monkeypatch.setattr(runtime, "find_tool", lambda name: "/usr/bin/piper")
    monkeypatch.setattr(PiperTTS, "_model", lambda self, v: onnx)
    seen = {}

    def fake_run(cmd, **kw):
        """تابعِ کمکیِ آزمون: subprocess.run."""
        seen["cmd"] = cmd
        speechlike(Path(cmd[cmd.index("--output_file") + 1]), seconds=1.0)
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    p = PiperTTS("v")
    monkeypatch.setattr(PiperTTS, "available", lambda self: (True, "x"))
    p.synthesize("سلام", tmp_path / "o.wav", tone={"length_scale": 0.9, "noise_scale": 0.7})
    assert "--length_scale" in seen["cmd"] and seen["cmd"][seen["cmd"].index("--length_scale") + 1] == "0.9" and "--noise_scale" in seen["cmd"]
    p.synthesize("سلام", tmp_path / "o2.wav")
    assert "--length_scale" not in seen["cmd"]


def test_edge_gets_rate_pitch_volume(tmp_path, ffmpeg_available, monkeypatch):
    """آزمون: Edge مقدارِ rate/pitch/volume را به بسته می‌دهد."""
    import sys
    import types

    from instai.providers.tts import EdgeTTS
    from instai.render import ffmpeg

    wav = speechlike(tmp_path / "src.wav", seconds=1.0)
    mp3 = tmp_path / "src.mp3"
    ffmpeg.run(["-i", str(wav), str(mp3)])

    class Communicate:
        """کلاسِ کمکیِ آزمون: Communicate."""

        def __init__(self, text, voice, **kw):
            """تابعِ کمکیِ آزمون: آرگومان‌ها را ثبت می‌کند."""
            Communicate.last = (text, voice, kw)

        async def save(self, path):
            """تابعِ کمکیِ آزمون: save."""
            open(path, "wb").write(mp3.read_bytes())

    fake = types.ModuleType("edge_tts")
    fake.Communicate = Communicate
    monkeypatch.setitem(sys.modules, "edge_tts", fake)
    EdgeTTS().synthesize("hi", tmp_path / "e.wav", language="en", tone={"rate": "+12%", "pitch": "+20Hz", "volume": "-10%"})
    assert Communicate.last[2] == {"rate": "+12%", "pitch": "+20Hz", "volume": "-10%"}
    EdgeTTS().synthesize("hi", tmp_path / "e2.wav", language="en")
    assert Communicate.last[2] == {}


class FakeMossHttp(ThreadingHTTPServer):
    """کلاسِ کمکیِ آزمون: سرورِ ساختگیِ MOSS با `/health` و `/run` که بدنهٔ درخواست را نگه می‌دارد."""

    def __init__(self):
        """تابعِ کمکیِ آزمون: init."""
        outer = self

        class H(BaseHTTPRequestHandler):
            """کلاسِ کمکیِ آزمون: H."""

            def log_message(self, *a):
                """تابعِ کمکیِ آزمون: بی‌صدا."""

            def do_GET(self):
                """تابعِ کمکیِ آزمون: /health."""
                body = b'{"status": "ready"}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                """تابعِ کمکیِ آزمون: /run."""
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n).decode())
                outer.bodies.append(body)
                speechlike(Path(body["out"]), seconds=1.0)
                out = b'{"ok": true, "sample_rate": 24000}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        super().__init__(("127.0.0.1", 0), H)
        self.bodies = []
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def url(self):
        """تابعِ کمکیِ آزمون: نشانی."""
        return f"http://127.0.0.1:{self.server_address[1]}"


def test_moss_sends_the_sampling_temperature(tmp_path):
    """آزمون: آداپتورِ MOSS دمای نمونه‌برداریِ لحن را در بدنهٔ `/run` می‌فرستد و بدونِ لحن نمی‌فرستد."""
    from instai.providers.tts import MossTTS

    srv = FakeMossHttp()
    try:
        ref = speechlike(tmp_path / "ref.wav")
        m = MossTTS(srv.url)
        m.synthesize("سلام", tmp_path / "a.wav", reference=str(ref), tone={"temperature": 0.93})
        m.synthesize("سلام", tmp_path / "b.wav", reference=str(ref))
        assert srv.bodies[0]["temperature"] == 0.93 and "temperature" not in srv.bodies[1]
    finally:
        srv.shutdown()


def test_moss_speech_goes_to_the_gpu_router_with_the_tone_and_the_emotion_reference(tmp_path, monkeypatch):
    """آزمون: گفتارِ MOSS از مسیریابِ GPU می‌گذرد؛ پارامترهای بومیِ لحن در `payload["tone"]` و نمونهٔ مرجعِ همان احساس به‌عنوانِ ورودیِ فایل می‌رود؛ نتیجه دوباره به فایلِ خروجی می‌رسد."""
    from instai.gpu import compute
    from instai.production import pipeline
    from instai.voicetone import plan as tone_plan
    from instai.voicetone import speak

    seen: dict = {}

    class Res:
        """نتیجهٔ ساختگیِ یک کارِ راه‌دور."""

        seconds, device = 1.0, "node-test"
        result = {"seconds": 1.0, "voice": "persian-lora", "sample_rate": 24000, "render_seconds": 0.5}

        def file(self, name):
            """فایلِ صدای راه‌دور."""
            return speechlike(tmp_path / "remote.wav", seconds=1.0)

        def cleanup(self):
            """چیزی برای پاک‌کردن نیست."""

    def fake_run_task(ctx, kind, payload, inputs=None):
        """جایگزینِ `compute.run_task`: آنچه فرستاده شد را ثبت می‌کند."""
        seen.update(kind=kind, payload=payload, inputs=inputs)
        return Res()

    monkeypatch.setattr(compute, "run_task", fake_run_task)
    tts = StubReferenceEngine()
    tts.resource = "gpu"
    ref, clip = speechlike(tmp_path / "ref.wav"), speechlike(tmp_path / "clip.wav")
    out = tmp_path / "o.wav"
    r = pipeline._speak(None, tts, "سلام", out, {"voice": "", "reference": str(ref)}, "fa", 3, tone={"temperature": 0.9})
    assert seen["kind"] == "voice.tts" and seen["payload"]["tone"] == {"temperature": 0.9} and seen["payload"]["reference_input"] == "ref.wav" and out.exists() and r.device == "node-test"
    # the whole path: the clip of the emotion replaces the base reference that travels to the node
    tone, src = tone_plan.level_tones(override={"emotion": "sad", "intensity": 1.0})
    ctx = {"tone": tone, "sources": src, "plan": tone_plan.build_plan(tone), "clips": {"sad": {"id": 9, "path": str(clip)}}}
    speak.speak_line(None, tts, "سلام", tmp_path / "o2.wav", {"voice": "", "reference": str(ref)}, "fa", 3, ctx)
    assert seen["inputs"]["ref.wav"] == clip and "temperature" in seen["payload"]["tone"]


def test_voice_tts_executor_forwards_the_tone(tmp_path, monkeypatch):
    """آزمون: اجراکنندهٔ `voice.tts` (روی رایانهٔ GPU) پارامترهای لحن را به موتور می‌دهد و در نتیجه برمی‌گرداند؛ موتورِ بی‌لحن چیزی نمی‌گیرد."""
    from instai.gpu import executors
    from instai.providers import tts as tts_mod

    class IO:
        """کلاسِ کمکیِ آزمون: TaskIO."""

        out_dir = tmp_path

        def input(self, name):
            """تابعِ کمکیِ آزمون."""
            return tmp_path / name

        def progress(self, *a, **k):
            """تابعِ کمکیِ آزمون."""

    monkeypatch.setattr(tts_mod, "get_tts", lambda engine=None: tts_mod.FakeTTS())
    r = executors.run_voice_tts({"engine": "fake", "text": "سلام", "tone": {"temperature": 0.9}}, IO())
    assert r["tone_native"] == {"temperature": 0.9} and tts_mod.FakeTTS.last_tone == {"temperature": 0.9}
    r = executors.run_voice_tts({"engine": "fake", "text": "سلام"}, IO())
    assert r["tone_native"] == {}


def _free_port() -> int:
    """تابعِ کمکیِ آزمون: یک پورتِ آزاد."""
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_the_real_moss_server_script_accepts_the_tone_temperature(tmp_path, monkeypatch):
    """آزمون: خودِ اسکریپتِ سرورِ MOSS (حالتِ `--fake`، همان پروتکلِ `/run`) فیلدِ `temperature` را بدونِ خطا می‌پذیرد و صدا می‌سازد؛ یعنی لحن هرگز پروتکل را نمی‌شکند."""
    from instai.providers.audio import services
    from instai.providers.tts import MossTTS

    for k in ("MOSS", "SFX", "MUSIC"):
        monkeypatch.setenv(f"INSTAI_VOICE_PORT_{k}", str(_free_port()))
    monkeypatch.setenv("INSTAI_VOICE_FAKE", "1")
    try:
        ref = speechlike(tmp_path / "ref.wav", seconds=3.0)
        tts = MossTTS()
        assert tts.managed and tts.available()[0]
        r = tts.synthesize("سلام، این یک آزمون است", tmp_path / "m.wav", reference=str(ref), seed=1, tone={"temperature": 0.95})
        assert r.engine == "moss" and r.seconds > 0.5
    finally:
        services.MANAGER.stop_all()


def test_audio_profile_normalises_the_tone_and_old_pages_keep_the_defaults():
    """آزمون: پروفایلِ صدا لحنِ نامعتبر را به لحنِ کامل و امن می‌رساند؛ پیش‌فرضِ «احساسِ فیلم‌نامه» خاموش است؛ پروفایلِ قدیمیِ بدونِ این کلیدها لحنِ خنثی دارد."""
    from instai.pages import profiles

    d = profiles.normalize("audio", {"tone": {"emotion": "هیجان", "intensity": 7, "speed": "x"}, "tone_from_script": "true"})
    assert d["tone"] == {"emotion": "excited", "intensity": 1.0, "speed": 1.0, "pitch": 0.0, "volume_db": 0.0} and d["tone_from_script"] is True
    old = profiles.normalize("audio", {"music_enabled": True})
    assert old["tone"]["emotion"] == "neutral" and old["tone_from_script"] is False
    assert profiles.default_data("audio")["tone"]["emotion"] == "neutral"


# ------------------------------------------------------------------ API, per-character defaults, per-emotion clips

def mk_character(api, name="سارا"):
    """تابعِ کمکیِ آزمون: یک صفحه و یک شخصیت."""
    page = api.post("/api/pages", {"name": "ص", "format": "recurring_character", "languages": ["fa"], "idea": "x"}, format="json").json()
    ch = api.post(f"/api/pages/{page['id']}/characters", {"name": name, "role": "main"}, format="json").json()
    return page, ch


def test_catalogue_endpoint_and_plan_explanation(api):
    """آزمون: GET /api/voice-tones فهرست و توانِ موتورها را با یادداشتِ صادقانه می‌دهد؛ /plan توضیحِ عددی."""
    j = api.get("/api/voice-tones").json()
    assert len(j["emotions"]) == 15 and j["engines"]["moss"]["reference"] and "emotion" not in j["engines"]["moss"]["native"] and j["honest_note_fa"]
    p = api.get("/api/voice-tones/plan?emotion=excited&intensity=1&engine=edge").json()
    assert p["tone"]["emotion"] == "excited" and p["how"]["engine"] == "edge" and "tempo" in p["how"]["post"] and "pitch_st" in p["how"]["native"] and p["how"]["plan"]["tempo"] == pytest.approx(1.12)  # 0.30
    p = api.get("/api/voice-tones/plan?emotion=sad&engine=moss&language=en").json()
    assert p["how"]["reference_supported"] and p["how"]["note"].startswith("MOSS-TTS has no named emotion switch")


def test_channel_default_tone_roundtrip_and_old_pages(api):
    """آزمون: لحنِ پیش‌فرضِ کانال در `audio.tone` ذخیره و نرمال می‌شود؛ صفحهٔ بی‌تنظیم همان خنثی است."""
    page, _ = mk_character(api)
    pid = page["id"]
    assert api.get(f"/api/pages/{pid}/voice-tone").json()["tone"] == {"emotion": "neutral", "intensity": 0.6, "speed": 1.0, "pitch": 0.0, "volume_db": 0.0}
    r = api.put(f"/api/pages/{pid}/voice-tone", {"tone": {"emotion": "گرم", "intensity": 0.8, "speed": 0.95}}, format="json").json()
    assert r["tone"]["emotion"] == "warm" and r["tone"]["intensity"] == 0.8 and r["tone"]["speed"] == 0.95
    from instai.pages.models import ContentPage

    assert ContentPage.objects.get(pk=pid).profile("audio")["tone"]["emotion"] == "warm"
    assert api.get(f"/api/pages/{pid}").json()["profiles"]["audio"]["tone"]["emotion"] == "warm"


def test_character_default_tone_on_the_cast_and_resolution(api):
    """آزمون: لحنِ پیش‌فرضِ شخصیت روی انتخابِ صدا ذخیره می‌شود و لایهٔ کانال را برای همان شخصیت عوض می‌کند؛ سرعتِ قدیمیِ انتخاب هم به لحن می‌رسد."""
    page, ch = mk_character(api)
    api.put(f"/api/pages/{page['id']}/voice-tone", {"tone": {"emotion": "warm", "intensity": 0.5}}, format="json")
    out = api.put(f"/api/characters/{ch['id']}/voices/fa", {"engine": "piper", "speed": 1.2, "tone": {"emotion": "serious", "pitch": -1}}, format="json").json()
    assert out["casts"][0]["tone"] == {"emotion": "serious", "pitch": -1.0}
    from instai.pages.models import Character, ContentPage
    from instai.voicetone import resolve

    c, p = Character.objects.get(pk=ch["id"]), ContentPage.objects.get(pk=page["id"])
    t = resolve.for_page(p, c, "fa")
    assert t["tone"]["emotion"] == "serious" and t["sources"]["emotion"] == "character" and t["tone"]["intensity"] == 0.5 and t["sources"]["intensity"] == "channel"
    assert t["tone"]["speed"] == 1.2 and t["tone"]["pitch"] == -1.0
    assert resolve.for_page(p, None, "fa")["tone"]["emotion"] == "warm"
    api.put(f"/api/characters/{ch['id']}/voices/fa", {"engine": "piper"}, format="json")      # no "tone" key: the stored tone is kept
    assert resolve.for_page(p, c, "fa")["tone"]["emotion"] == "serious"


def test_emotion_clips_consent_replace_and_delete(api, ffmpeg_available):
    """آزمون: نمونهٔ هر احساس برای مرجعِ پایه ثبت می‌شود و رضایتِ پایه را به ارث می‌برد؛ «خنثی»، نمونهٔ روی نمونه و پایهٔ بی‌رضایت رد می‌شوند؛ نمونهٔ تازه جایگزین می‌شود؛ پاک‌شدنِ پایه نمونه‌ها را هم می‌برد."""
    page, ch = mk_character(api)
    base = api.post(f"/api/characters/{ch['id']}/voice-refs", {"language": "fa", "person_name": "علی", "purpose": "گویندگی", "audio_base64": tone_wav_b64(),
                                                              "consent_given": True, "consent_text": "رضایت دارم"}, format="json").json()
    assert base["emotion"] == "neutral" and base["base"] is None
    url = f"/api/characters/{ch['id']}/voice-refs"
    r = api.post(url, {"base": base["id"], "emotion": "هیجان", "audio_base64": tone_wav_b64()}, format="json")
    assert r.status_code == 201, r.content
    clip = r.json()
    assert clip["emotion"] == "excited" and clip["base"] == base["id"] and clip["consent_given"] and clip["person_name"] == "علی"
    assert api.post(url, {"base": base["id"], "emotion": "neutral", "audio_base64": tone_wav_b64()}, format="json").status_code == 400
    assert api.post(url, {"base": base["id"], "emotion": "nonsense", "audio_base64": tone_wav_b64()}, format="json").status_code == 400
    assert api.post(url, {"base": clip["id"], "emotion": "sad", "audio_base64": tone_wav_b64()}, format="json").status_code == 400
    assert api.post(url, {"base": base["id"], "emotion": "sad", "audio_base64": "AAAA"}, format="json").status_code == 400
    again = api.post(url, {"base": base["id"], "emotion": "excited", "audio_base64": tone_wav_b64(5.0)}, format="json").json()
    from instai.production.models import VoiceReference

    assert list(VoiceReference.objects.filter(base_id=base["id"]).values_list("pk", flat=True)) == [again["id"]]        # replaced, not duplicated
    # an emotion clip cannot become the character's main voice
    assert api.put(f"/api/characters/{ch['id']}/voices/fa", {"engine": "moss", "reference": again["id"]}, format="json").status_code == 400
    assert api.put(f"/api/characters/{ch['id']}/voices/fa", {"engine": "moss", "reference": base["id"]}, format="json").status_code == 200
    from instai.pages.models import Character
    from instai.voicetone import resolve

    clips = resolve.emotion_clips(Character.objects.get(pk=ch["id"]), "fa")
    assert list(clips) == ["excited"] and clips["excited"]["id"] == again["id"] and clips["excited"]["path"].endswith(".wav")
    assert resolve.pick_clip(["happy", "excited"], clips)[0] == "excited" and resolve.pick_clip(["sad"], clips) == (None, None, False)
    assert api.delete(f"/api/voice-refs/{base['id']}").status_code == 204
    assert not VoiceReference.objects.filter(pk=again["id"]).exists()


def test_voice_preview_with_a_tone(api, worker, ffmpeg_available):
    """آزمون: «نمونه» با لحنِ انتخابی ساخته می‌شود و نتیجه می‌گوید چه چیزی اعمال شد؛ لحنِ بی‌تغییر همان مسیرِ قدیمی است."""
    page, ch = mk_character(api)
    base = {"engine": "fake", "language": "fa", "text": "سلام دوستان، امروز یک خبرِ خوب دارم", "page_id": page["id"], "character_id": ch["id"]}
    sad = finish(api, worker, api.post("/api/voices/preview", {**base, "tone": {"emotion": "sad", "intensity": 1.0}}, format="json"))["result"]
    fast = finish(api, worker, api.post("/api/voices/preview", {**base, "tone": {"emotion": "excited", "intensity": 1.0}}, format="json"))["result"]
    assert sad["tone"]["applied"]["tempo"] < 1 < fast["tone"]["applied"]["tempo"] and sad["seconds"] > fast["seconds"]
    plain = finish(api, worker, api.post("/api/voices/preview", {"engine": "fake", "language": "fa", "text": "سلام"}, format="json"))["result"]
    assert plain["tone"] is None or plain["tone"]["applied"] == {}


def test_voice_preview_says_what_was_heard(api, worker, ffmpeg_available, monkeypatch):
    """آزمون: «نمونه»ی صدا (صدای کلون‌شده هم) می‌گوید برنامه کدام واژه‌ها را واضح نشنید؛ بی‌مدلِ شنیدن چیزی نمی‌گوید."""
    from instai.voicetone import speak

    body = {"engine": "fake", "language": "fa", "text": "چرم طبیعی آب را جذب می‌کند"}
    assert finish(api, worker, api.post("/api/voices/preview", body, format="json"))["result"]["heard"] is None
    real = speak.speak_line

    def with_ear(*a, **k):
        res = real(*a, **k)
        res.heard = {"takes": 3, "score": 0.96, "wrong": ["جذب"], "heard": "چرم طبیعی آب را جزد می کند"}
        return res

    monkeypatch.setattr(speak, "speak_line", with_ear)
    assert finish(api, worker, api.post("/api/voices/preview", body, format="json"))["result"]["heard"] == {"wrong": ["جذب"], "takes": 3}


# ------------------------------------------------------------------ the production pipeline

def test_pipeline_narration_follows_channel_tone_and_keeps_old_hashes(api, worker, ffmpeg_available):
    """آزمون سرتاسری: لحنِ کانال (غمگین) روایت را کندتر می‌کند و در منشأِ دارایی ثبت می‌شود؛ تغییرِ لحن فقط روایت را کهنه می‌کند؛ لحنِ نما بر کانال می‌چربد؛ و با لحنِ پیش‌فرض هشِ قدیمی همان فرمولِ قبل از این قابلیت است."""
    from instai.assets.models import Asset
    from instai.production import pipeline
    from instai.story.models import Episode
    from tests.test_pipeline_e2e import build_episode, produce

    page, sid, ep_id = build_episode(api, worker)
    ep = Episode.objects.get(pk=ep_id)
    shots = pipeline.services.all_shots(ep)
    sh = shots[0]
    old_formula = pipeline._h("tts", sh.narration, pipeline.voice_for(sh, ep), ep.series.page.language)
    assert pipeline.narration_hash(sh, ep) == old_formula                  # default tone: nothing added to the hash
    produce(api, worker, ep_id, "preview")
    neutral = {a.shot_id: a for a in Asset.objects.filter(episode_id=ep_id, role="narration", is_current=True)}
    assert all("tone" not in a.provenance for a in neutral.values())
    assert api.get(f"/api/episodes/{ep_id}").json()["stale"]["narration"] == 0
    # the channel becomes sad: every narration line is stale (and only narration), then re-made slower
    api.put(f"/api/pages/{page['id']}/voice-tone", {"tone": {"emotion": "sad", "intensity": 1.0}}, format="json")
    ep = Episode.objects.get(pk=ep_id)                                     # (a job loads the page fresh; the test's own object holds the old profile)
    assert pipeline.narration_hash(sh, ep) != old_formula
    assert api.get(f"/api/episodes/{ep_id}").json()["stale"]["narration"] == len(neutral)
    produce(api, worker, ep_id, "preview")
    sad = {a.shot_id: a for a in Asset.objects.filter(episode_id=ep_id, role="narration", is_current=True)}
    a0 = sad[sh.pk]
    assert a0.provenance["tone"]["emotion"] == "sad" and a0.provenance["tone"]["applied"]["tempo"] == pytest.approx(0.87, abs=0.01)
    assert a0.duration_sec > neutral[sh.pk].duration_sec * 1.05
    # one shot overrides the channel; the other lines keep the channel tone
    r = api.patch(f"/api/shots/{sh.pk}", {"tone": {"emotion": "excited", "intensity": 1.0}}, format="json")
    assert r.status_code == 200 and r.json()["tone"] == {"emotion": "excited", "intensity": 1.0}
    rows = {x["shot"]: x for x in api.get(f"/api/episodes/{ep_id}/voice-tones").json()["shots"]}
    assert rows[sh.pk]["tone"]["emotion"] == "excited" and rows[sh.pk]["sources"]["emotion"] == "shot" and rows[sh.pk]["override"]["emotion"] == "excited"
    other = next(s for s in shots if s.pk != sh.pk and (s.narration or "").strip())
    assert rows[other.pk]["sources"]["emotion"] in ("channel", "line")
    assert api.get(f"/api/episodes/{ep_id}").json()["stale"]["narration"] == 1


def test_script_line_emotion_reaches_the_shot(api, worker):
    """آزمون: احساسِ نوشته‌شده در بلوکِ فیلم‌نامه (فارسی یا انگلیسی) به لحنِ نمایی که همان متن را می‌گوید می‌رسد و از پیش‌فرضِ کانال قوی‌تر است."""
    from instai.production import pipeline
    from instai.story.models import Episode
    from instai.voicetone import resolve
    from tests.test_pipeline_e2e import build_episode

    page, sid, ep_id = build_episode(api, worker)
    ep = Episode.objects.get(pk=ep_id)
    shots = [s for s in pipeline.services.all_shots(ep) if (s.narration or "").strip()]
    blocks = ep.script["blocks"]
    blocks[0]["emotion"] = "غمگین"
    ep.script = {**ep.script, "blocks": blocks}
    ep.save()
    first = next(s for s in shots if s.narration.strip() == blocks[0]["text"].strip())
    assert resolve.line_emotion(first, ep) == "غمگین"
    api.put(f"/api/pages/{page['id']}/voice-tone", {"tone": {"emotion": "warm"}}, format="json")
    t = resolve.for_shot(first, ep)                                     # a channel that has not asked to follow the script ignores the word (older channels keep sounding the same)
    assert t["tone"]["emotion"] == "warm" and t["sources"]["emotion"] == "channel"
    r = api.put(f"/api/pages/{page['id']}/voice-tone", {"from_script": True}, format="json").json()
    assert r["from_script"] and r["tone"]["emotion"] == "warm"          # the switch alone does not touch the stored tone
    t = resolve.for_shot(first, Episode.objects.get(pk=ep_id))
    assert t["tone"]["emotion"] == "sad" and t["sources"]["emotion"] == "line"


def test_a_shot_tone_survives_saving_the_storyboard_and_its_snapshot(api, worker):
    """آزمون: جایگزینِ لحنِ یک نما با ذخیرهٔ دوبارهٔ استوری‌بورد (و نسخهٔ قدیمیِ آن) از دست نمی‌رود؛ لحنِ نامعتبر نرمال می‌شود."""
    from instai.story import services
    from instai.story.models import Episode
    from tests.test_pipeline_e2e import build_episode

    page, sid, ep_id = build_episode(api, worker)
    ep = Episode.objects.get(pk=ep_id)
    sb = services.storyboard_dict(ep)
    assert all("tone" not in sh for sc in sb["scenes"] for sh in sc["shots"])                 # nothing stored: the old shape
    sb["scenes"][0]["shots"][0]["tone"] = {"emotion": "هیجان", "intensity": 9, "bogus": 1}
    services.save_storyboard(ep, sb)
    first = services.all_shots(ep)[0]
    assert first.tone == {"emotion": "excited", "intensity": 1.0}
    assert services.storyboard_dict(ep)["scenes"][0]["shots"][0]["tone"] == {"emotion": "excited", "intensity": 1.0}
    services.save_storyboard(ep, services.storyboard_dict(ep))                                # saved again unchanged: still there
    assert services.all_shots(ep)[0].tone == {"emotion": "excited", "intensity": 1.0}
    assert api.get(f"/api/episodes/{ep_id}").json()["scenes"][0]["shots"][0]["tone"] == {"emotion": "excited", "intensity": 1.0}



# ------------------------------------------------------------------ review fixes of 0.26.0 (0.27.0)

NM_TONE_KEYS = ["neutral", "warm_friendly", "cheerful_energetic", "calm_assured", "serious_formal", "excited", "empathetic_sad", "storyteller", "promo_hype"]


def _mini_episode(page_id, lines, speaker=""):
    """تابعِ کمکیِ آزمون: یک قسمتِ کوچکِ دارای استوری‌بورد (یک صحنه، یک نما برای هر خط) با دادهٔ ساختگی."""
    from instai.pages.models import ContentPage
    from instai.story import services
    from instai.story.models import Episode, Scene, Shot

    page = ContentPage.objects.get(pk=page_id)
    series = page.series.first() or services.create_series(page, {"title": "سریالِ آزمون"})
    ep = Episode.objects.create(series=series, number=Episode.objects.filter(series=series).count() + 1, title="قسمتِ آزمون", state="storyboarding", duration_sec=10,
                                script={"blocks": [{"id": i + 1, "speaker": speaker, "text": t} for i, t in enumerate(lines)]})
    sc = Scene.objects.create(episode=ep, index=1)
    for i, t in enumerate(lines):
        Shot.objects.create(scene=sc, index=i + 1, narration=t, speaker=speaker)
    return ep


def test_ready_tones_and_intensity_steps_share_nmarketing_names(api):
    """آزمون: «لحن‌های آماده» همان ۹ کلید و نامِ فارسیِ لحن‌های NMarketing‌اند و هرکدام به یک حالتِ این فهرست می‌رسند؛ کلید/نامِ NMarketing با `canonical` شناخته می‌شود؛
    شدت سه پلهٔ «کم / متوسط / زیاد» را می‌پذیرد؛ API هر دو را می‌دهد (بازبینیِ 0.26.0: نام‌ها جدا بودند)."""
    from instai.voicetone import catalog

    assert [p.key for p in catalog.PRESETS] == NM_TONE_KEYS
    fa = {p.key: p.fa for p in catalog.PRESETS}
    assert fa["warm_friendly"] == "گرم و صمیمی" == catalog.EMOTIONS["warm"].fa and fa["storyteller"] == "قصه‌گو" == catalog.EMOTIONS["storyteller"].fa
    assert fa["serious_formal"] == catalog.EMOTIONS["serious"].fa == "جدی و رسمی" and fa["promo_hype"] == "تبلیغاتیِ پرشور" and fa["empathetic_sad"] == "غمگین و همدلانه"
    assert all(p.as_tone()["emotion"] in catalog.EMOTIONS for p in catalog.PRESETS)
    for key, emo in {"warm_friendly": "warm", "cheerful_energetic": "happy", "calm_assured": "calm", "serious_formal": "serious", "empathetic_sad": "sad",
                     "storyteller": "storyteller", "promo_hype": "excited"}.items():
        assert catalog.canonical(key) == emo, key
        assert catalog.canonical(fa[key]) == emo, key
    assert catalog.canonical("قصه‌گو") == "storyteller" and catalog.canonical("تبلیغاتی پرشور") == "excited" and catalog.canonical("narrator") is None
    assert [s[1] for s in catalog.INTENSITY_STEPS] == ["کم", "متوسط", "زیاد"]
    assert catalog.normalize_tone({"intensity": "high"})["intensity"] == 0.9 and catalog.normalize_tone({"intensity": "کم"}, partial=True) == {"intensity": 0.3}
    assert [catalog.intensity_step(x) for x in (0.1, 0.6, 0.95)] == ["low", "medium", "high"]
    j = api.get("/api/voice-tones").json()
    assert [p["key"] for p in j["presets"]] == NM_TONE_KEYS and j["presets"][1]["tone"] == {"emotion": "warm", "intensity": 0.6}
    assert [s["key"] for s in j["intensity_steps"]] == ["low", "medium", "high"] and j["intensity_steps"][1]["fa"] == "متوسط"


def test_auto_engine_is_explained_per_real_engine_never_as_the_test_engine(api, monkeypatch):
    """آزمون: روی سرورِ سبک «خودکار» برای MOSS و Piper جدا توضیح داده می‌شود و یادداشتِ «صدای آزمایشی» نمی‌آید؛ موتورِ صریح همان خودش است؛ روی رایانه‌ای که هنوز موتورِ آماده ندارد هم همین (بازبینیِ 0.26.0)."""
    from instai.core import lightmode
    from instai.production import voices

    monkeypatch.setattr(lightmode, "is_light", lambda: True)
    p = api.get("/api/voice-tones/plan?engine=auto&language=fa&emotion=sad").json()
    how = p["how"]
    assert how["engine"] == "auto" and [a["engine"] for a in how["alternatives"]] == ["moss", "piper"] and how["native"] == [] and how["reference_supported"]
    assert "آزمایشی" not in how["note"] and "MOSS-TTS" in how["note"] and "Piper" in how["note"] and p["step"] == "medium"
    moss, piper = how["alternatives"]
    assert "tempo" in piper["post"] and "tempo" in moss["post"] and "variation" in moss["native"]      # 0.30: speed is post-processed for every engine
    assert api.get("/api/voice-tones/plan?engine=edge&emotion=sad").json()["how"]["engine"] == "edge"          # an explicit engine is itself
    monkeypatch.setattr(lightmode, "is_light", lambda: False)
    monkeypatch.setattr(voices, "effective_engine", lambda engine, language: "auto")                           # the owner's PC before any engine is installed
    assert api.get("/api/voice-tones/plan?engine=auto&emotion=sad").json()["how"]["engine"] == "auto"
    monkeypatch.setattr(voices, "effective_engine", lambda engine, language: "piper")
    assert api.get("/api/voice-tones/plan?engine=auto&emotion=sad").json()["how"]["engine"] == "piper"         # a ready engine is described as itself


def test_legacy_cast_speed_is_applied_but_keeps_the_old_narration_hash(api):
    """آزمون: سرعتِ قدیمیِ انتخابِ صدا (۰٫۹) هنگامِ گفتن اعمال می‌شود ولی هشِ روایت همان فرمولِ پیش از 0.26 است (روایتِ قسمت‌های ساخته‌شده کهنه نمی‌شود)؛
    لحنِ واقعیِ شخصیت هش را عوض می‌کند (بازبینیِ 0.26.0)."""
    from instai.pages.models import Character
    from instai.production import pipeline
    from instai.production.models import VoiceCast
    from instai.story.models import Episode
    from instai.voicetone import resolve

    page, ch = mk_character(api)
    assert api.put(f"/api/characters/{ch['id']}/voices/fa", {"engine": "piper", "speed": 0.9}, format="json").status_code == 200
    c = Character.objects.get(pk=ch["id"])
    ep = _mini_episode(page["id"], ["سلام دوستان، امروز یک خبرِ خوب دارم"], speaker=c.name)
    sh = pipeline.services.all_shots(ep)[0]
    voice = pipeline.voice_for(sh, ep)
    assert voice["speed"] == 0.9                                                       # the speed was already part of the hashed voice before 0.26
    assert pipeline.narration_hash(sh, ep) == pipeline._h("tts", sh.narration, voice, ep.series.page.language)
    assert resolve.for_shot(sh, ep)["tone"]["speed"] == 0.9                             # and it is applied when the line is spoken
    VoiceCast.objects.filter(character=c).update(tone={"emotion": "sad"})
    ep = Episode.objects.get(pk=ep.pk)
    assert pipeline.narration_hash(sh, ep) != pipeline._h("tts", sh.narration, voice, ep.series.page.language)


def test_the_animatic_reads_every_line_with_its_tone(api, monkeypatch, ffmpeg_available):
    """آزمون: روایتِ آزمایشیِ انیماتیک از همان لحنِ روایتِ نهایی می‌گذرد (`speak_line` با گفتارِ مستقیمِ خودِ انیماتیک)، پس لحنِ غمگین زمان‌بندی را بلندتر می‌کند؛
    لحن در هشِ انیماتیک هم هست و لحنِ پیش‌فرض هش را عوض نمی‌کند (بازبینیِ 0.26.0)."""
    from types import SimpleNamespace

    from instai.core import settings_store
    from instai.story.models import Episode
    from instai.studio import animatic, preprod
    from instai.voicetone import speak

    settings_store.set_setting("tts_engine", "fake")
    page, _ = mk_character(api)
    ep = _mini_episode(page["id"], ["سلام دوستان، امروز یک داستانِ کوتاه داریم", "و این هم خطِ دومِ همین داستان است"])
    h0 = preprod.animatic_hash(ep)
    seen, durs = [], []
    real = speak.speak_line

    def spy(*a, **k):
        """تابعِ کمکیِ آزمون: لحن و تابعِ گفتار را ثبت می‌کند و همان مسیرِ واقعی را اجرا می‌کند."""
        seen.append((a[7]["tone"]["emotion"], k.get("speak")))
        return real(*a, **k)

    def fake_assemble(specs, clips, opts, final, work, ctx=None, on_progress=None):
        """تابعِ کمکیِ آزمون: به‌جای مونتاژِ واقعی فقط طولِ صدای هر نما را ثبت می‌کند."""
        durs.append([s.audio_duration for s in specs])
        Path(final).write_bytes(b"mp4")
        return {"duration": sum(s.duration for s in specs)}

    monkeypatch.setattr(speak, "speak_line", spy)
    monkeypatch.setattr(animatic.asm, "render_shot_clip", lambda spec, opts, out, duration=None, ctx=None: Path(out).write_bytes(b"x"))
    monkeypatch.setattr(animatic.asm, "assemble", fake_assemble)
    ctx = SimpleNamespace(job=SimpleNamespace(pk=1), check=lambda: None, progress=lambda *a, **k: None, live=lambda **k: None)
    animatic.build(ctx, ep)
    assert preprod.animatic_hash(Episode.objects.get(pk=ep.pk)) == h0                  # the default tone adds nothing to the animatic hash
    api.put(f"/api/pages/{page['id']}/voice-tone", {"tone": {"emotion": "sad", "intensity": 1.0}}, format="json")
    ep = Episode.objects.get(pk=ep.pk)
    assert preprod.animatic_hash(ep) != h0
    out = animatic.build(ctx, ep)
    assert [e for e, _ in seen] == ["neutral", "neutral", "sad", "sad"] and all(fn is animatic._direct_speak for _, fn in seen)
    assert all(b > a * 1.05 for a, b in zip(durs[0], durs[1])), durs
    assert out["scratch_audio"] == "tts"


def test_the_voice_tone_self_test_runs_the_real_engine_path(monkeypatch, tmp_path, ffmpeg_available):
    """آزمون: بررسیِ خودکارِ «لحنِ صدا» (گروهِ GPU) با موتورِ واقعی پنج نمونه می‌سازد، طول و بلندی را می‌سنجد و فایل‌ها را برای شنیدن نگه می‌دارد؛ با موتورِ آزمایشی skip است."""
    from instai.providers import tts as tts_mod
    from instai.studio import selftest

    monkeypatch.setattr(selftest, "report_path", lambda: tmp_path / "selftest" / "studio.json")

    class PiperLike(tts_mod.FakeTTS):
        """موتورِ ساختگی با شناسهٔ Piper: مثلِ Piperِ واقعی `length_scale` (سرعتِ بومی) را خودش اعمال می‌کند؛ بقیه همان صدای ساختگی و مسیرِ واقعیِ گفتار است."""

        id = "piper"

        def synthesize(self, text, out_path, *, voice=None, language="fa", seed=None, reference=None, tone=None):
            """تابعِ کمکیِ آزمون: صدای ساختگی، سپس کشیدن/فشردنِ زمان به اندازهٔ `length_scale` (همان کاری که Piper می‌کند)."""
            import dataclasses

            from instai.render import prosody

            res = super().synthesize(text, out_path, voice=voice, language=language, seed=seed, reference=reference, tone=tone)
            ls = (tone or {}).get("length_scale")
            if not ls:
                return res
            raw = Path(str(out_path) + ".raw.wav")
            Path(out_path).replace(raw)
            info = prosody.process(raw, Path(out_path), {"tempo": 1.0 / float(ls)})
            raw.unlink()
            return dataclasses.replace(res, seconds=float(info["seconds_after"] or res.seconds))

    monkeypatch.setattr(tts_mod, "get_tts", lambda engine=None: PiperLike())
    assert "voice_tone" in selftest.gpu_ready_keys()
    rows = {r["key"]: r for r in selftest.run(None, gpu=True, only=["voice_tone"])["checks"]}
    row = rows["voice_tone"]
    assert row["verdict"] == "ok", row
    m = row["metrics"]
    assert m["engine"] == "piper" and set(m["samples"]) == set(selftest.TONE_EMOTIONS) and m["expectations"]["sad_slower"] and m["expectations"]["excited_quicker"]
    assert m["samples"]["sad"]["seconds"] > m["samples"]["neutral"]["seconds"] and "tempo" in m["samples"]["sad"]["applied"] and "gain_db" in m["samples"]["sad"]["applied"]  # 0.30: tempo is post-processed for every engine
    assert all((selftest.voice_tone_samples_dir() / f"piper-{e}.wav").exists() for e in selftest.TONE_EMOTIONS)
    assert not any(c in row["reason_fa"] for c in "0123456789")                          # Persian digits in the Persian sentence
    monkeypatch.setattr(tts_mod, "get_tts", lambda engine=None: tts_mod.FakeTTS())
    assert "voice_tone" not in selftest.gpu_ready_keys()
    assert {r["key"]: r for r in selftest.run(None, gpu=True, only=["voice_tone"])["checks"]}["voice_tone"]["verdict"] == "skip"


def test_a_filter_missing_in_this_ffmpeg_skips_only_its_own_change(tmp_path, monkeypatch, ffmpeg_available):
    """ffmpegِ کوچک (مثلِ ffmpegِ همراهِ Remotion) فیلترِ `bass` ندارد: فقط «bass_db» کنار می‌رود و دلیل دارد؛ بلندی و سرعت هنوز اعمال می‌شود
    (پیش از این کلِ زنجیره شکست می‌خورد و هیچ تغییری اعمال نمی‌شد - یافتهٔ اجرای واقعی روی رایانهٔ پردازش، 0.27.1)."""
    from instai.render import prosody

    full = prosody.ffmpeg_filters()
    if not full or "bass" not in full:
        pytest.skip("this ffmpeg build is too small for the test")
    small = frozenset(full - {"bass"})
    monkeypatch.setattr(prosody, "ffmpeg_filters", lambda: small)
    src = speechlike(tmp_path / "a.wav")
    info = prosody.process(src, tmp_path / "b.wav", {"tempo": 1.25, "bass_db": 3.0, "gain_db": -6.0})
    assert "bass_db" in info["skipped"] and "bass" in info["skipped"]["bass_db"]
    assert info["applied"].get("gain_db") == -6.0 and info["applied"].get("tempo") == 1.25
    assert info["seconds_after"] < info["seconds_before"] * 0.85


def test_drop_missing_keeps_unknown_builds_and_groups_pitch():
    """فهرستِ نامعلوم (None) ⇐ بی‌تغییر؛ نبودِ atempo ⇐ همهٔ زیروبمی/سرعت کنار، بقیه می‌ماند؛ فقط محدودکننده ماند ⇐ زنجیرهٔ خالی."""
    from instai.render import prosody

    f, applied = prosody.build_filters({"tempo": 1.1, "pitch_st": 2, "gain_db": -3}, 24000, rubberband=False)
    assert prosody.drop_missing(f, applied, None) == (f, applied, {})
    every = {n.split("=", 1)[0] for n in f}
    f2, a2, sk = prosody.drop_missing(f, applied, frozenset(every - {"atempo"}))
    assert not any(x.startswith(("asetrate", "aresample", "atempo")) for x in f2)
    assert set(sk) >= {"tempo", "pitch_st"} and a2 == {"gain_db": -3.0}
    f3, a3, _ = prosody.drop_missing(["volume=-3.00dB", "alimiter=limit=0.97:level=0"], {"gain_db": -3.0}, frozenset({"alimiter"}))
    assert f3 == [] and a3 == {}
