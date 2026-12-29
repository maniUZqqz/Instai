"""آزمونِ بلندیِ یکسانِ جمله‌ها (voicetone/loud.py): گویندهٔ آرام و بلند به یک اندازه می‌رسند و قله بریده نمی‌شود."""
from __future__ import annotations

import math
import wave

import numpy as np
import pytest

from instai.render import loudness
from instai.voicetone import loud


def _talk(path, level: float, seconds: float = 2.5) -> None:
    """یک صدای گفتارمانند (زیر و بم و مکث) با بلندیِ `level`."""
    t = np.arange(int(24000 * seconds)) / 24000
    x = level * np.sin(2 * math.pi * 180 * t) * (0.6 + 0.4 * np.sin(2 * math.pi * 3 * t))
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 24000, 0, "NONE", ""))
        w.writeframes((x * 32767).astype("<i2").tobytes())


def test_how_much_is_changed():
    """آزمون: تا هدف، ولی نه بالاتر از سقفِ قله؛ تفاوتِ کوچک دست نمی‌خورد؛ جملهٔ تقریباً ساکت بی‌حساب بلند نمی‌شود."""
    assert loud.gain_for(-27.0, -12.0) == 9.0
    assert loud.gain_for(-27.0, -8.0) == 6.5                      # قله
    assert loud.gain_for(-12.0, -1.0) == -6.0
    assert loud.gain_for(-18.4, -6.0) == 0.0 and loud.gain_for(None, None) == 0.0
    assert loud.gain_for(-60.0, -50.0) == loud.MOST


def test_a_quiet_and_a_loud_voice_meet(tmp_path, ffmpeg_available):
    """آزمون: دو صدای با ۱۲ دسی‌بل فاصله بعد از این به فاصلهٔ کمتر از یک دسی‌بل می‌رسند و طولشان عوض نمی‌شود."""
    rows = []
    for name, level in (("quiet", 0.06), ("loud", 0.24)):
        p = tmp_path / f"{name}.wav"
        _talk(p, level)
        assert loud.even(p) != 0.0
        with wave.open(str(p), "rb") as w:
            assert w.getnframes() == 60000
        rows.append(loudness.measure(p))
    assert abs(rows[0]["lufs"] - rows[1]["lufs"]) < 0.8 and all(abs(r["lufs"] - loud.TARGET) < 1.0 and r["tp"] <= loud.PEAK + 0.3 for r in rows)


def test_an_unreadable_file_stays_as_it_is(tmp_path):
    """آزمون: فایلِ خراب نه خطا می‌دهد و نه عوض می‌شود."""
    p = tmp_path / "x.wav"
    p.write_bytes(b"not a sound")
    assert loud.even(p) == 0.0 and p.read_bytes() == b"not a sound"


@pytest.mark.parametrize("tone", [None, {"emotion": "calm", "speed": 0.9}])
def test_every_spoken_line_goes_through_it(tmp_path, monkeypatch, settings, tone):
    """آزمون: جملهٔ بی‌لحن و بالحن هر دو یک بار یکسان می‌شوند، پیش از لحن."""
    from types import SimpleNamespace

    from instai.providers.tts import TTSResult
    from instai.voicetone import catalog, plan, speak

    settings.MEDIA_ROOT = str(tmp_path)
    order = []

    def say(ctx, tts, text, out, voice, lang, seed, tone=None):
        """یک گویندهٔ ساختگی."""
        _talk(out, 0.1)
        order.append("say")
        return TTSResult(out, 2.5, "moss", "arash", 24000)

    monkeypatch.setattr(loud, "even", lambda p: order.append("even") or 0.0)
    monkeypatch.setattr(speak.prosody, "process", lambda src, out, post, **kw: (order.append("tone"), _talk(out, 0.1), {"applied": {}, "skipped": {}, "seconds_after": 2.5})[2])
    ctx = None
    if tone:
        clean = catalog.normalize_tone(tone)
        ctx = {"tone": clean, "plan": plan.build_plan(clean), "clips": {}}
    speak.speak_line(None, SimpleNamespace(id="moss", needs_reference=False), "سلام.", tmp_path / "o.wav", {"voice": "arash"}, "fa", 1, ctx, speak=say)
    assert order == (["say", "even", "tone"] if tone else ["say", "even"])
