"""آزمونِ دورِ دومِ «لحنِ صدا + هویتِ کانال» (۰٫۳۰، voicech2): تطبیقِ واژهٔ کامل با پسوندِ صرفی (جنگ ≠ جنگل)، اصلاحِ یک‌کلیکیِ «بیرون از زمینه»
(بازنویسیِ کپشن به سمتِ ستون‌ها)، ۴۰۰ به‌جای ۵۰۰ برای بدنهٔ آرایه‌ای، اعتبارسنجیِ سبکِ هویت با کتابخانهٔ سبک، سرعتِ هر موتور همیشه با پس‌پردازش،
و ابزارِ آزمونِ MOSS روی رایانهٔ پردازش (`scripts/voicetone_moss_probe.py`). دادهٔ ساختگی؛ بی‌شبکه و بی‌مدل.

Round 2 of voice tone + channel identity (0.30): whole-word matching, the refocus fix, 400s for array bodies, style validation, tempo always post-processed,
and the MOSS probe tool. Synthetic data only."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_chanid import FITNESS, mk_episode, mk_page, save_identity

ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------ whole-word matching

def test_whole_word_matching_keeps_inflections_but_not_other_words():
    """آزمون: «جنگ» در «جنگل» پیدا نمی‌شود؛ «جنگی»، «جنگ‌ها»، «ورزشی»، «ورزشکار» و sports پیدا می‌شوند؛ واژهٔ کوتاه فقط کامل."""
    from instai.chanid import texts

    assert texts.find_terms("پیاده‌روی و تمرین در جنگل", ["جنگ"]) == []
    assert texts.find_terms("فیلم‌های جنگی و جنگ‌ها", ["جنگ"]) == ["جنگ"]
    assert texts.find_terms("تمرینِ ورزشی برای ورزشکاران", ["ورزش"]) == ["ورزش"]
    assert texts.find_terms("کارتون برای بچه‌ها", ["کار"]) == []
    assert texts.find_terms("new sports drills", ["sport"]) == ["sport"] and texts.find_terms("a sportive day", ["sport"]) == []
    assert texts.find_terms("دارو", ["دا"]) == [] and texts.find_terms("دا رو", ["دا"]) == ["دا"]


@pytest.mark.django_db(transaction=True)
def test_forest_episode_is_not_blocked_by_war_topic(api):
    """آزمون: موضوعِ ممنوعِ «جنگ» قسمتِ «پیاده‌روی و تمرین در جنگل» را بلوکه نمی‌کند (پیش‌تر topic_out با سطحِ block)."""
    page = mk_page(api)
    data = json.loads(json.dumps(FITNESS))
    data["niche"]["topics_out"] = ["جنگ"]
    save_identity(api, page, data)
    ep = mk_episode(page, "پیاده‌روی و تمرین در جنگل", ["امروز در جنگل تمرینِ ورزشی می‌کنیم"], cta="برای دوستت بفرست")
    rep = api.get(f"/api/episodes/{ep.pk}/identity-check").json()
    assert "topic_out" not in {f["code"] for f in rep["findings"]}, rep
    ep2 = mk_episode(page, "خبرهای جنگ", ["امروز دربارهٔ جنگ حرف می‌زنیم"], cta="برای دوستت بفرست")
    rep2 = api.get(f"/api/episodes/{ep2.pk}/identity-check").json()
    assert "topic_out" in {f["code"] for f in rep2["findings"]}


# ------------------------------------------------------------------ refocus fix

@pytest.mark.django_db(transaction=True)
def test_off_niche_caption_has_a_one_click_refocus(api, monkeypatch):
    """آزمون: یافتهٔ «با زمینهٔ کانال نمی‌خواند» (niche) وقتی انتشار هست اصلاحِ یک‌کلیکیِ refocus_caption دارد؛ بی‌مدلِ متن، کپشن با جملهٔ ستون
    آغاز می‌شود و یافته برطرف می‌شود؛ با مدلِ متن، خروجیِ مدل جای کپشن می‌نشیند."""
    from instai.agents import llm
    from instai.providers.base import LLMResult

    page = mk_page(api)
    save_identity(api, page)
    ep = mk_episode(page, "دستورِ کیکِ شکلاتی", ["امروز یک کیکِ شکلاتی می‌پزیم"], caption="کیکِ شکلاتیِ خوشمزه برای تولد", hashtags=["#ورزش_خانگی"],
                    cta="برای دوستت بفرست")
    rep = api.get(f"/api/episodes/{ep.pk}/identity-check").json()
    niche = next(f for f in rep["findings"] if f["code"] == "niche")
    assert niche["fix"]["action"] == "refocus_caption" and "ستون" in niche["fix"]["label_fa"]

    def boom(page, task):
        """مدلِ متن در دسترس نیست (مثلِ سرورِ سبک)."""
        raise RuntimeError("no text model")

    monkeypatch.setattr(llm, "resolve", boom)
    r = api.post(f"/api/episodes/{ep.pk}/identity-check/fix", {"finding": niche["id"]}, format="json")
    assert r.status_code == 200, r.content
    body = r.json()
    assert "ستون" in body["message_fa"]
    assert "niche" not in {f["code"] for f in body["report"]["findings"]}
    ep.publications.update(caption="کیکِ شکلاتی")

    class Fake:
        """مدلِ متنِ ساختگی: کپشنِ درون‌زمینه برمی‌گرداند."""

        def generate(self, messages, **kw):
            """خروجیِ ثابت (و بررسیِ اینکه بندِ هویت در پیامِ سیستم هست)."""
            assert "CHANNEL IDENTITY" in messages[0]["content"]
            return LLMResult(text="یک حرکتِ ورزشیِ ساده برای تمرین در خانه", provider="fake", model="t")

    monkeypatch.setattr(llm, "resolve", lambda page, task: Fake())
    rep = api.get(f"/api/episodes/{ep.pk}/identity-check").json()
    niche = next(f for f in rep["findings"] if f["code"] == "niche")
    body = api.post(f"/api/episodes/{ep.pk}/identity-check/fix", {"finding": niche["id"]}, format="json").json()
    assert "مدلِ متن" in body["message_fa"] and ep.publications.first().caption.startswith("یک حرکتِ ورزشی")


# ------------------------------------------------------------------ 400 instead of 500, style validation

@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("body", [[], ["warm"], {"tone": []}, {"tone": "warm"}])
def test_voice_tone_put_with_a_wrong_body_is_400(api, body):
    """آزمون: PUT /api/pages/<pk>/voice-tone با بدنهٔ آرایه یا لحنِ غیرِشیء ⇒ ۴۰۰ با پیامِ فارسی (پیش‌تر ۵۰۰)."""
    page = mk_page(api)
    r = api.put(f"/api/pages/{page.pk}/voice-tone", body, format="json")
    assert r.status_code == 400, r.content
    assert "لحن" in json.dumps(r.json(), ensure_ascii=False)
    ok = api.put(f"/api/pages/{page.pk}/voice-tone", {"tone": {"emotion": "warm"}}, format="json")
    assert ok.status_code == 200 and ok.json()["tone"]["emotion"] == "warm"


@pytest.mark.django_db(transaction=True)
def test_identity_style_key_must_be_in_the_style_library(api):
    """آزمون: سبکِ ناشناخته (حتی رشتهٔ HTML) ⇒ ۴۰۰؛ سبکِ کتابخانه ذخیره می‌شود؛ بدنهٔ آرایه ⇒ ۴۰۰."""
    page = mk_page(api)
    bad = json.loads(json.dumps(FITNESS))
    bad["visual"]["style_key"] = "<img src=x onerror=alert(1)>"
    r = api.put(f"/api/pages/{page.pk}/identity", {"data": bad}, format="json")
    assert r.status_code == 400 and "سبک" in json.dumps(r.json(), ensure_ascii=False)
    assert api.put(f"/api/pages/{page.pk}/identity", [], format="json").status_code == 400
    assert save_identity(api, page)["data"]["visual"]["style_key"] == "modern_tv_anime"


# ------------------------------------------------------------------ tempo always post-processed

def test_tempo_is_post_processed_for_every_engine():
    """آزمون: هیچ موتوری سرعت را «بومی» نمی‌گیرد؛ سرعتِ لحن همیشه در پس‌پردازش است (Piperِ واقعی از length_scale پیروی نکرد)."""
    from instai.voicetone.plan import ENGINE_SUPPORT, TEMPO_GAIN, build_plan, engine_params, split_for_engine

    plan = build_plan({"emotion": "excited", "intensity": 1.0})
    for engine in ENGINE_SUPPORT:
        native, post, _ = split_for_engine(engine, plan)
        want = 1.0 + 0.12 * TEMPO_GAIN.get(engine, 1.0)          # 0.32: no engine has a gain (x1.5 on MOSS overshot the setting)
        assert "speed" not in ENGINE_SUPPORT[engine]["native"] and "tempo" not in native and post["tempo"] == pytest.approx(want), engine
    native, _, _ = split_for_engine("piper", plan)
    assert "length_scale" not in engine_params("piper", native) and "noise_scale" in engine_params("piper", native)
    native, _, _ = split_for_engine("edge", plan)
    assert set(engine_params("edge", native)) == {"pitch", "volume"}


def test_piper_like_engine_gets_the_tempo_from_post_processing(tmp_path, ffmpeg_available):
    """آزمون: مسیرِ واقعیِ گفتار با موتورِ ساختگیِ Piper (که length_scale را نادیده می‌گیرد، مثلِ اجرای واقعیِ رایانهٔ پردازش): «هیجان‌زده» کوتاه‌تر و
    «غمگین» بلندتر از خنثی است، چون سرعت را پس‌پردازش می‌دهد."""
    from instai.providers import tts as tts_mod
    from instai.voicetone import catalog, speak
    from instai.voicetone.plan import build_plan

    class PiperDeaf(tts_mod.FakeTTS):
        """موتورِ ساختگی با شناسهٔ Piper که پارامترِ سرعت را نادیده می‌گیرد."""

        id = "piper"

    def direct(ctx, tts, text, out, voice, lang, seed, tone=None):
        """همان امضای `pipeline._speak`: مستقیم موتور را صدا می‌زند (بی‌کار و بی‌صف)."""
        return tts.synthesize(text, out, language=lang, tone=tone)

    eng = PiperDeaf()
    secs = {}
    for emo in ("neutral", "excited", "sad"):
        out = tmp_path / f"{emo}.wav"
        tone = catalog.merge({"emotion": emo, "intensity": 1.0})
        res = speak.speak_line(None, eng, "سلام! این یک جملهٔ آزمایشی برای سنجشِ سرعت است.", out, {}, "fa", 1, {"tone": tone, "plan": build_plan(tone)}, speak=direct)
        secs[emo] = float(res.seconds)
        if emo != "neutral":
            assert "tempo" in res.tone["applied"] and "length_scale" not in res.tone["native"], res.tone
    assert secs["excited"] < secs["neutral"] < secs["sad"], secs


# ------------------------------------------------------------------ MOSS probe tool (plan + report, no model)

def test_moss_probe_plan_and_report_on_synthetic_takes(tmp_path, ffmpeg_available):
    """آزمون: `voicetone_moss_probe.py plan` نمونهٔ مرجعِ هر احساس و ردیف‌های بی‌نمونه/با‌نمونه می‌سازد؛ `report` روی فایل‌های ساختگی (پس‌پردازشِ
    همان نمونه به‌جای خروجیِ MOSS) جهتِ سرعت/زیروبمی را درست تشخیص می‌دهد."""
    from instai.providers.tts import FakeTTS
    from instai.render import prosody

    ref = tmp_path / "ref.wav"
    FakeTTS().synthesize("سلام! این صدای مرجعِ خنثی برای آزمون است و چند جمله دارد. جملهٔ دوم هم هست.", ref, language="fa")
    probe = tmp_path / "probe"
    cmd = [sys.executable, "-X", "utf8", str(ROOT / "scripts" / "voicetone_moss_probe.py")]
    subprocess.run(cmd + ["plan", "--ref", str(ref), "--out", str(probe), "--emotions", "excited,sad", "--intensities", "1.0"], check=True, cwd=ROOT)
    plan = json.loads((probe / "plan.json").read_text(encoding="utf-8"))
    ids = [r["id"] for r in plan["tones"]]
    assert ids == ["ia-neutral", "ia-excited@1", "ia-excited@1+clip", "ia-sad@1", "ia-sad@1+clip"]
    assert (probe / "clip-excited.wav").exists() and plan["tones"][1]["temperature"] > 0.8
    out = tmp_path / "out"
    out.mkdir()
    shutil.copyfile(ref, out / "ia-neutral.wav")
    for rid in ids[1:]:                                   # «خروجیِ MOSS» = خودِ نمونهٔ مرجعِ همان احساس (موتوری که کاملاً از نمونه پیروی می‌کند)
        emo = rid.split("@")[0][3:]
        shutil.copyfile(probe / f"clip-{emo}.wav", out / f"{rid}.wav")
    res = subprocess.run(cmd + ["report", "--dir", str(out), "--plan", str(probe / "plan.json")], check=True, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    rep = json.loads(res.stdout)
    assert rep["rows"]["ia-excited@1"]["raw"]["checks"]["rate"]["ok"] and rep["rows"]["ia-sad@1"]["raw"]["checks"]["rate"]["ok"]
    assert rep["rows"]["ia-sad@1"]["final"]["checks"]["rate"]["measured_pct"] < 0
    assert "clip_effect" in rep["rows"]["ia-excited@1+clip"] and (out / "final" / "ia-sad@1.wav").exists()
    assert prosody.analyze(out / "final" / "ia-sad@1.wav")["seconds"] > prosody.analyze(out / "ia-sad@1.wav")["seconds"]


# ------------------------------------------------------------------ 0.30: mapping fixed after the REAL MOSS run on the processing PC (docs/BENCHMARKS.md)

def _moss_like(path, seconds=4.0, sr=24000, f0=210.0):
    """سیگنالِ ساختگیِ شبیهِ خروجیِ MOSS (هارمونیک با هجا + نوارِ پرانرژیِ ۹ تا ۱۲kHz که جابه‌جاییِ زیروبمی می‌بُرد)؛ wavِ ۱۶ بیتی."""
    import numpy as np

    from instai.render import prosody

    rng = np.random.default_rng(7)
    t = np.arange(int(seconds * sr)) / sr
    sig = sum(np.sin(2 * np.pi * f0 * k * t) / k for k in range(1, 20))
    spec = np.fft.rfft(rng.standard_normal(t.size))
    freqs = np.fft.rfftfreq(t.size, 1.0 / sr)
    spec[(freqs < 9000) | (freqs > 11800)] = 0
    hiss = np.fft.irfft(spec, n=t.size)
    sig = sig / np.max(np.abs(sig)) + 0.6 * hiss / np.max(np.abs(hiss))
    env = 0.55 + 0.45 * np.sin(2 * np.pi * 4.0 * t - np.pi / 2)
    prosody.write_wav(Path(path), (0.25 * sig / np.max(np.abs(sig)) * env).astype("float32"), sr)
    return Path(path)


def test_air_fix_math():
    """آزمون: جبران = هدف − تغییرِ رسیده؛ زیرِ ۰٫۵dB ⇒ ۰؛ سقفِ ±۸؛ سنجشِ ناموفق ⇒ ۰."""
    from instai.render.prosody import air_fix_db

    assert air_fix_db(-14.0, -20.5) == pytest.approx(6.5)
    assert air_fix_db(-14.0, -14.3) == 0.0
    assert air_fix_db(-14.0, -30.0) == pytest.approx(8.0)
    assert air_fix_db(-14.0, -12.0, target=-1.0) == pytest.approx(-3.0)
    assert air_fix_db(None, -12.0) == 0.0


def test_moss_split_uses_the_measured_gains_and_keeps_the_full_post_with_a_clip():
    """آزمون: MOSS روشنی را ۱٫۴ و سرعت را بی‌ضریب (۰٫۳۲) می‌گیرد و با نمونهٔ مرجع پس‌پردازش را نصف نمی‌کند (اثرِ نمونه روی MOSS کم و ناپایدار بود)؛
    موتورهای دیگر همان رفتارِ پیشین (نصف با نمونه، بی‌ضریب)."""
    from instai.voicetone.plan import BRIGHT_GAIN, TEMPO_GAIN, build_plan, split_for_engine

    plan = build_plan({"emotion": "warm", "intensity": 1.0})
    base = plan.post_dict()
    _, moss, notes = split_for_engine("moss", plan)
    assert moss["treble_db"] == pytest.approx(base["treble_db"] * BRIGHT_GAIN["moss"]) and moss["bass_db"] == pytest.approx(base["bass_db"] * BRIGHT_GAIN["moss"])
    assert moss["tempo"] == pytest.approx(1.0 + (base["tempo"] - 1.0) * TEMPO_GAIN.get("moss", 1.0)) and notes["bright_gain"] == BRIGHT_GAIN["moss"]
    _, moss_clip, notes_clip = split_for_engine("moss", plan, ref_matched=True)
    assert moss_clip == moss and notes_clip["reference_post_share"] == 1.0
    _, pocket, _ = split_for_engine("pocket", plan)
    assert pocket["treble_db"] == pytest.approx(base["treble_db"]) and pocket["tempo"] == pytest.approx(base["tempo"])
    _, pocket_clip, _ = split_for_engine("pocket", plan, ref_matched=True)
    assert pocket_clip["treble_db"] == pytest.approx(base["treble_db"] * 0.5)


def test_pitch_shift_and_compressor_no_longer_change_the_brightness(tmp_path, ffmpeg_available):
    """آزمون: روی سیگنالِ شبیهِ MOSS، تغییرِ روشنیِ کلِ زنجیره همان اثرِ EQ ِ تنها است (±۱٫۵dB) — جابه‌جاییِ زیروبمی دیگر «هیجان‌زده» را تیره
    و فشرده‌سازِ «گرم» دیگر روشن نمی‌کند؛ `air_fix_db` در «applied» گزارش می‌شود."""
    from instai.render import prosody
    from instai.voicetone.plan import build_plan, split_for_engine

    src = _moss_like(tmp_path / "in.wav")
    d0, sr = prosody.read_wav(src)
    t0 = prosody.spectral_tilt(d0, sr)
    for emo in ("excited", "sad", "warm", "calm"):
        _, post, _ = split_for_engine("moss", build_plan({"emotion": emo, "intensity": 1.0}))
        eq_only = {k: v for k, v in post.items() if k in ("bass_db", "treble_db", "presence_db")}
        prosody.process(src, tmp_path / f"{emo}-eq.wav", eq_only)
        res = prosody.process(src, tmp_path / f"{emo}.wav", post)
        want = prosody.spectral_tilt(*prosody.read_wav(tmp_path / f"{emo}-eq.wav")) - t0
        got = prosody.spectral_tilt(*prosody.read_wav(tmp_path / f"{emo}.wav")) - t0
        assert got == pytest.approx(want, abs=1.5), (emo, got, want, res["applied"])
        if abs(post.get("pitch_st", 0)) >= 0.5 and "air_fix_db" not in res["applied"]:
            # ffmpeg ِ ۹ زیروبمی را بی تیره کردنِ صدا جابه‌جا می‌کند: آن‌جا چیزی برای جبران نمی‌ماند
            assert got == pytest.approx(want, abs=prosody.AIR_FIX_MIN_DB), (emo, got, want, res["applied"])


def test_moss_probe_median_pitch_is_stable(tmp_path):
    """آزمون: سنجهٔ زیروبمیِ گزارشِ آزمون (میانهٔ همهٔ قاب‌ها) زیروبمیِ یک صدای هارمونیکِ معلوم را درست می‌خواند (خطای کمتر از ۲٪)."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("vmp", ROOT / "scripts" / "voicetone_moss_probe.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    f0 = mod.median_f0(_moss_like(tmp_path / "v.wav", f0=180.0))
    assert f0 == pytest.approx(180.0, rel=0.02)


# ------------------------------------------------------------------ 0.32: ambiguous suffixes, topic_out fix, negated tone words

def test_ambiguous_suffixes_do_not_match():
    """آزمون (۰٫۳۲): «کار» در «کارت»، «مرد» در «مردم» و واژه‌های مستقلِ هم‌شکل (باران، بازی، شکلات) پیدا نمی‌شود؛ صرفِ واقعی می‌شود."""
    from instai.chanid import texts

    for text, term in (("کارتِ ویزیت", "کار"), ("مردم شهر", "مرد"), ("بارشِ برف", "بار"), ("بازیِ امروز", "باز"), ("شکلاتِ تلخ", "شکل"), ("شهرت و پول", "شهر")):
        assert texts.find_terms(text, [term]) == [], (text, term)
    for text, term in (("مردها آمدند", "مرد"), ("کاری تازه", "کار"), ("کتابم کجاست", "کتاب"), ("بازی‌ها", "بازی"), ("کارت و کار", "کار"), ("کارت‌ها", "کارت")):
        assert texts.find_terms(text, [term]) == [term], (text, term)


@pytest.mark.django_db(transaction=True)
def test_topic_out_only_in_caption_has_a_one_click_fix(api):
    """آزمون (۰٫۳۲): موضوعِ ممنوعی که فقط در کپشن است اصلاحِ یک‌کلیکی دارد و جملهٔ «جنگل» می‌ماند؛ در فیلم‌نامه ⇐ بی‌اصلاحِ خودکار."""
    from instai.chanid import analysis

    page = mk_page(api)
    data = json.loads(json.dumps(FITNESS))
    data["niche"]["topics_out"] = ["جنگ"]
    save_identity(api, page, data)
    ep = mk_episode(page, "تمرین در جنگل", ["امروز تمرینِ ورزشی می‌کنیم"], caption="تمرین در جنگل عالی است. خبرِ جنگ را هم ببین.", cta="برای دوستت بفرست")
    f = next(x for x in api.get(f"/api/episodes/{ep.pk}/identity-check").json()["findings"] if x["code"] == "topic_out")
    assert f["fix"]["action"] == "scrub_caption"
    assert api.post(f"/api/episodes/{ep.pk}/identity-check/fix", {"finding": f["id"]}, format="json").status_code == 200
    caption = analysis.latest_publication(ep).caption
    assert "جنگل" in caption and "خبر" not in caption
    ep2 = mk_episode(page, "خبرهای جنگ", ["امروز دربارهٔ جنگ حرف می‌زنیم"], caption="تمرین", cta="برای دوستت بفرست")
    f2 = next(x for x in api.get(f"/api/episodes/{ep2.pk}/identity-check").json()["findings"] if x["code"] == "topic_out")
    assert f2["fix"] is None


def test_negated_tone_word_is_not_that_tone():
    """آزمون (۰٫۳۲): «غیر رسمی و دوستانه» و «نه جدی، گرم» ⇐ گرم؛ «رسمی» همچنان جدی است."""
    from instai.voicetone import catalog

    assert catalog.canonical("غیر رسمی و دوستانه") == "warm"
    assert catalog.canonical("نه جدی، گرم") == "warm"
    assert catalog.canonical("غیر رسمی") is None
    assert catalog.canonical("رسمی") == "serious"


# ------------------------------------------------------------------ 0.32: MOSS brightness leveller and multi-take reports

LEVEL_TEXT = "سلام! محصول تازهٔ ما همین امروز رسیده و می‌توانید با ارسال رایگان سفارش بدهید."


def test_moss_level_pulls_a_take_towards_the_typical_brightness():
    """آزمون (۰٫۳۲): ترازِ روشنی فقط برای MOSS و فقط متنِ فارسیِ به‌اندازهٔ کافی بلند؛ روشن ⇐ منفی، تیره ⇐ مثبت، با سقف."""
    from instai.voicetone import moss_level, plan

    typical = moss_level.expected_tilt(LEVEL_TEXT)
    assert moss_level.level_db(LEVEL_TEXT, typical + 3) < 0 < moss_level.level_db(LEVEL_TEXT, typical - 3)
    assert moss_level.level_db(LEVEL_TEXT, typical - 60) == moss_level.MAX_DB and moss_level.level_db(LEVEL_TEXT, None) == 0.0
    assert plan.bright_level("moss", LEVEL_TEXT) is not None
    assert plan.bright_level("piper", LEVEL_TEXT) is None and plan.bright_level("moss", "سلام") is None and plan.bright_level("moss", "plain english text here") is None


def test_a_low_voice_keeps_its_own_darkness():
    """آزمون (۰٫۴۲): تیرگیِ ذاتیِ صدای بم جبران نمی‌شود (وگرنه هر لحنِ صدای مرد ۳dB روشن می‌شد)؛ همان تیرگی در صدای زیر جبران می‌شود؛ زیروبمی درست شنیده می‌شود."""
    import numpy as np

    from instai.render import prosody
    from instai.voicetone import moss_level, plan

    typical = moss_level.expected_tilt(LEVEL_TEXT)
    level = plan.bright_level("moss", LEVEL_TEXT)
    assert [level(typical + own, 130.0) for own in (-1.7, -4.5, -6.5)] == [0.0, 0.0, 0.0]
    assert level(typical - 6.5, 220.0) > 3.0 and level(typical - 6.5) > 3.0
    assert abs(level(typical - 9.5, 130.0) - 1.0) < 1e-6 and abs(level(typical + 2.5, 130.0) + 2.0) < 1e-6
    t = np.arange(24000 * 2) / 24000
    for hz in (120.0, 220.0):
        x = sum(np.sin(2 * np.pi * hz * k * t) / k for k in range(1, 9)).astype(np.float32) * 0.2
        assert abs(prosody.voice_hz(x, 24000) - hz) < 5
    assert prosody.voice_hz(np.zeros(24000, np.float32), 24000) is None


def test_level_brings_bright_and_dark_takes_together(tmp_path, ffmpeg_available):
    """آزمون (۰٫۳۲): دو اجرای یک جمله با چند dB اختلافِ روشنی، پس از لحنِ «گرم» با تراز به هم نزدیک می‌شوند و `level_db` گزارش می‌شود؛ برنامهٔ خنثی دست نمی‌خورد."""
    from instai.render import prosody
    from instai.voicetone.plan import bright_level, build_plan, split_for_engine

    def tilt(p):
        """شیبِ طیفیِ یک فایل."""
        return prosody.spectral_tilt(*prosody.read_wav(p))

    a = _moss_like(tmp_path / "a.wav")
    b = tmp_path / "b.wav"
    subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-y", "-i", str(a), "-af", "highshelf=f=4000:g=-6", "-c:a", "pcm_s16le", str(b)], check=True)
    _, post, _ = split_for_engine("moss", build_plan({"emotion": "warm", "intensity": 0.5}))
    gaps = {}
    for name, lv in (("plain", None), ("level", bright_level("moss", LEVEL_TEXT))):
        infos = [prosody.process(src, tmp_path / f"{name}-{src.stem}.wav", post, bright_level=lv) for src in (a, b)]
        gaps[name] = abs(tilt(tmp_path / f"{name}-a.wav") - tilt(tmp_path / f"{name}-b.wav"))
    assert gaps["level"] < gaps["plain"] * 0.65, gaps
    assert any("level_db" in i["applied"] for i in infos)
    prosody.process(a, tmp_path / "n.wav", {}, bright_level=bright_level("moss", LEVEL_TEXT))
    assert (tmp_path / "n.wav").read_bytes() == a.read_bytes()


def test_probe_summary_judges_the_median_and_neutral_base_is_a_median():
    """آزمون (۰٫۳۲): پایه = میانهٔ خنثی‌ها؛ حکم روی میانهٔ چند گزارش، و تعدادِ قبول/کل جدا گزارش می‌شود."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("vmp2", ROOT / "scripts" / "voicetone_moss_probe.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.neutral_base([{"tilt_db": -10.0}, {"tilt_db": -15.0}, {"tilt_db": -14.0}]) == {"tilt_db": -14.0} and mod.neutral_base([]) is None

    def rep(v):
        """گزارشِ ساختگیِ یک ردیفِ «گرم + نمونه»."""
        return {"rows": {"x": {"emotion": "warm", "intensity": 0.5, "clip": True, "final": {"checks": {"bright": {"expected_db": -1.0, "measured_db": v, "ok": v < 0}}}}}}

    got = mod.summarise([rep(-1.2), rep(0.8), rep(-0.9)])
    a = got["rows"]["warm@0.5+clip"]["axes"]["bright"]
    assert got["ok"] and (a["median"], a["passed"], a["takes"]) == (-0.9, 2, 3)
