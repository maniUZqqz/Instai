"""دو اصلاحِ مشترک با NMarketing: «عدد و تلفن به حروف گفته می‌شود» و «مدلِ خیلی سنگین اجرا نمی‌شود».

Two fixes shared with NMarketing: what is spoken is written out as words, and a model that would freeze the PC is not run."""
from __future__ import annotations

from pathlib import Path

import pytest

from instai.providers import ollama_fit
from instai.providers.ollama import OllamaProvider
from instai.providers.tts import TTSResult
from instai.voicetone import speak
from instai.voicetone.spoken import spoken_text

pytestmark = pytest.mark.django_db(transaction=True)


def test_phones_codes_prices_and_dates_are_said_not_counted():
    """شماره، کد، قیمت و تاریخ «مقدار» خوانده نمی‌شوند."""
    for line in ("با ۰۹۱۲۳۴۵۶۷۸۹ تماس بگیرید", "تلفن ۰۲۱-۱۲۳۴۵۶۷۸", "شماره 09121234567"):
        said = spoken_text(line)
        assert "صفر" in said and "میلیون" not in said and not any(c.isdigit() for c in said)
    assert spoken_text("کد ۰۴۵۰") == "کد صفر چهار پنج صفر"
    assert "هزار و چهارصد و پنج" in spoken_text("۱۴۰۵/۱۰/۰۵")
    assert spoken_text("قیمت ۱،۲۵۰،۰۰۰ تومان") == spoken_text("قیمت ۱٬۲۵۰٬۰۰۰ تومان") == "قیمت یک میلیون و دویست و پنجاه هزار تومان"


def test_latin_codes_and_other_languages_are_left_alone():
    """کدِ لاتین و متنِ غیرفارسی دست نمی‌خورد."""
    assert spoken_text("گوشی A52 و فایل MP4") == "گوشی A52 و فایل MP4"
    assert spoken_text("Call 09121234567", "en") == "Call 09121234567"


@pytest.mark.parametrize("tone", [None, "default"])
def test_the_engine_gets_words_and_the_captions_keep_the_digits(tmp_path, tone, monkeypatch):
    """موتور متنِ به‌حروف می‌گیرد و زمانِ واژه‌های آن (که به زیرنویس می‌رسید) کنار گذاشته می‌شود."""
    got = []

    def engine(ctx, tts, text, out, voice, lang, seed, tone=None):
        """موتورِ ساختگی: متن را نگه می‌دارد و زمانِ واژه می‌دهد."""
        got.append(text)
        return TTSResult(path=Path(out), seconds=1.0, engine="fake", voice="v", sample_rate=24000, words=[{"w": text, "s": 0, "e": 1}])

    monkeypatch.setattr(speak.catalog, "is_default", lambda t: True)
    res = speak.speak_line(None, None, "تماس: ۰۹۱۲۳۴۵۶۷۸۹", tmp_path / "a.wav", {}, "fa", 1,
                           {"tone": tone, "plan": None} if tone else None, speak=engine)
    assert got[0].startswith("تماس: صفر") and res.words == []


def _provider(monkeypatch, model: str, sizes: dict, vram=12288, ram=16384):
    """ارائه‌دهنده با کارت، رم و مدل‌های ساختگی."""
    from instai.core import hardware

    monkeypatch.setattr(OllamaProvider, "_vram_mb", staticmethod(lambda: vram))
    monkeypatch.setattr(hardware, "ram_info", lambda: {"total_mb": ram, "available_mb": ram})
    rows = [{"name": n, "size_mb": s, "params_b": p, "kind": "text", "reasoner": False, **ollama_fit.fit_model(s, p, 8192, vram)}
            for n, (s, p) in sizes.items()]
    monkeypatch.setattr(ollama_fit, "fetch_models", lambda *a, **k: rows)
    return OllamaProvider("http://127.0.0.1:1", model)


def test_a_model_that_would_freeze_the_pc_is_replaced(monkeypatch):
    """مدلِ ۱۹ گیگی روی ۱۲ گیگ کارت و ۱۶ گیگ رم ⇐ مدلی که جا می‌شود؛ با رمِ زیاد همان مدل."""
    sizes = {"qwen3:30b": (19000, 30.5), "qwen3:8b": (5000, 8.2)}
    p = _provider(monkeypatch, "qwen3:30b", sizes)
    assert p.effective_model() == "qwen3:8b" and p._pick_model("qwen3:30b") == "qwen3:8b" and p.heavy_reason("qwen3:30b")
    assert _provider(monkeypatch, "qwen3:30b", sizes, ram=65536).effective_model() == "qwen3:30b"
    assert _provider(monkeypatch, "qwen3:30b", {"qwen3:30b": (19000, 30.5)}).effective_model() == "qwen3:30b"
    assert not ollama_fit.too_heavy(5000, 12288, 16384) and not ollama_fit.too_heavy(19000, None, 16384)


def test_the_vision_model_really_sees_and_fits(monkeypatch):
    """مدلِ بینایی از روی قابلیتِ واقعی انتخاب می‌شود نه نام؛ مدلی که رایانه را از کار می‌اندازد هرگز."""
    from instai.providers import ollama_fit as fit

    def row(name, size_mb, kind, card):
        """یک ردیفِ `fetch_models`."""
        return {"name": name, "size_mb": size_mb, "kind": kind, "fit": card, "est_gpu_pct": 100 if card == "gpu" else 40}

    blind, seeing, big = row("gemma3:12b", 7000, "text", "gpu"), row("gemma3:12b-vision", 7900, "vision", "gpu"), row("qwen3-vl:30b", 19000, "vision", "cpu")
    monkeypatch.setattr(fit, "sees", lambda url, name, timeout=5.0: name != "gemma3:12b")
    assert fit.pick_vision("http://x", [big, blind, seeing], 12288, 16000) == "gemma3:12b-vision"
    assert fit.pick_vision("http://x", [big, blind], 12288, 16000) == ""             # 19 GB on 16 GB of RAM would freeze the PC
    assert fit.pick_vision("http://x", [big, blind], 12288, 64000) == "qwen3-vl:30b"
    monkeypatch.setattr(fit, "sees", lambda url, name, timeout=5.0: None)             # an old Ollama does not say: the name decides
    assert fit.pick_vision("http://x", [seeing], 12288, 16000) == "gemma3:12b-vision"


def test_music_has_no_silent_tail(tmp_path):
    """سکوتِ آخرِ موسیقی بریده می‌شود و طول همان است که خواسته شده بود."""
    import subprocess
    import wave

    import pytest

    from instai.core import runtime
    from instai.production import mixing

    exe = runtime.ffmpeg_info().get("ffmpeg")
    if not exe:
        pytest.skip("no ffmpeg")
    f = tmp_path / "a.wav"
    subprocess.run([exe, "-y", "-v", "error", "-f", "lavfi", "-i", "sine=440:d=12", "-af", "apad=pad_dur=4", str(f)], check=True)
    assert mixing.trim_music(f, 10.0)
    with wave.open(str(f)) as w:
        assert abs(w.getnframes() / w.getframerate() - 10.0) < 0.1
    assert [p.name for p in tmp_path.iterdir()] == ["a.wav"]
    quiet = tmp_path / "q.wav"
    subprocess.run([exe, "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "5", str(quiet)], check=True)
    before = quiet.read_bytes()
    assert not mixing.trim_music(quiet, 5.0) and quiet.read_bytes() == before


def test_music_travels_compressed_and_is_opened_again(tmp_path):
    """موسیقیِ گره m4a فرستاده و سمتِ سایت باز می‌شود؛ فایلِ خراب کار را برای امتحانِ دوباره برمی‌گرداند (هم‌تراز با NM ۴٫۵۶)."""
    import math
    import struct
    import wave

    from instai.core import runtime
    from instai.gpu.executors import _compact
    from instai.production import mixing
    from instai.providers.base import ProviderError

    if not runtime.ffmpeg_info().get("ffmpeg"):
        pytest.skip("no ffmpeg here")
    src = tmp_path / "music.wav"
    with wave.open(str(src), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(48000)
        w.writeframes(b"".join(struct.pack("<hh", v, v) for v in (int(9000 * math.sin(i / 20)) for i in range(48000 * 6))))
    size = src.stat().st_size
    assert _compact(src) == "music.m4a" and not src.exists()
    packed = tmp_path / "music.m4a"
    assert packed.stat().st_size < size / 4
    out = tmp_path / "a.wav"
    mixing.unpack(packed, out)
    with wave.open(str(out)) as w:
        assert abs(w.getnframes() / w.getframerate() - 6.0) < 0.15
    bad = tmp_path / "bad.m4a"
    bad.write_bytes(b"not music")
    with pytest.raises(ProviderError):
        mixing.unpack(bad, tmp_path / "b.wav")
    broken = tmp_path / "x.wav"
    broken.write_bytes(b"not a wav")
    assert _compact(broken) == "x.wav" and broken.exists(), "a file that cannot be packed is sent as it is"


def test_music_with_a_silent_start_is_cut_and_carried_on(tmp_path):
    """هفده ثانیه سکوتِ اولِ یک موسیقیِ واقعی: بریده می‌شود و قطعهٔ کوتاه‌شده با همپوشانی به طولِ خواسته‌شده می‌رسد (هم‌تراز با NM ۴٫۵۶)."""
    import subprocess
    import wave

    from instai.core import runtime
    from instai.production import mixing

    exe = runtime.ffmpeg_info().get("ffmpeg")
    if not exe:
        pytest.skip("no ffmpeg here")
    f = tmp_path / "late.wav"
    subprocess.run([exe, "-nostdin", "-y", "-v", "error", "-f", "lavfi", "-i", "anoisesrc=d=6:a=0.002:r=44100", "-f", "lavfi", "-i", "sine=frequency=330:duration=14:sample_rate=44100",
                    "-f", "lavfi", "-i", "anoisesrc=d=5:a=0.002:r=44100", "-filter_complex", "[0][1][2]concat=n=3:v=0:a=1", str(f)], check=True)
    assert mixing.trim_music(f, 24.0)
    with wave.open(str(f)) as w:
        assert abs(w.getnframes() / w.getframerate() - 24.0) < 0.3
    said = subprocess.run([exe, "-nostdin", "-i", str(f), "-af", "atrim=0:22,silencedetect=n=-40dB:d=0.5", "-f", "null", "-"], capture_output=True, text=True).stderr
    assert "silence_start" not in said
    assert [x.name for x in tmp_path.iterdir()] == ["late.wav"]
