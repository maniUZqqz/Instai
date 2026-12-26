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
