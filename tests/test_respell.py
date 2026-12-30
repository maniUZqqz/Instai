"""شنیدنِ ضبط: غلط‌گیرِ هم‌صدا (`voicetone/respell.py`) و بریدن سرِ مکث‌ها (`voice_servers/asr_pieces.py`)؛ هر دو با NMarketing یکی است."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from instai.voicetone import respell

sys.path.insert(0, str(Path(respell.__file__).resolve().parent.parent / "voice_servers"))


@pytest.mark.parametrize("heard, spelled", [r.split() for r in (
    "قراعت قرائت|سبت ثبت|نواهی نواحی|خرشیدی خورشیدی|اتحامات اتهامات|بخورد برخورد|رحبر رهبر|ازام اعزام|استخان استخوان|اناسور عناصر|حیات حیاط|رتوبت رطوبت|پولیس پلیس|بد بعد|"
    "درجی درجه|قرانتینه قرنطینه|میکند می‌کند|ملداوی مولداوی|شمسیست شمسی‌است").split("|")])
def test_the_same_sound_may_be_spelled_right(heard, spelled):
    """آزمون: غلطِ املاییِ هم‌صدا درست می‌شود."""
    assert respell.same_sound(heard, spelled)


@pytest.mark.parametrize("heard, other", [r.split() for r in (
    "می‌تواند نمی‌تواند|رفت نرفت|خوب بد|۳ ۴|خانه منزل|می‌شود می‌شد|می‌کند می‌کنند|شد شود|بد بود|گذشت گذاشت|دارد ندارد|گفت گرفت|شنبه یکشنبه|کتاب کتب").split("|")])
def test_the_speakers_words_never_change(heard, other):
    """آزمون: نفی، عدد، زمانِ فعل و هم‌معنا پذیرفته نمی‌شود، حتی اگر مدل پیشنهاد بدهد."""
    assert not respell.same_sound(heard, other)


def _words(text):
    """واژه‌های زمان‌دارِ آزمایشی، هر کدام نیم ثانیه."""
    return [{"w": w, "s": k * 0.5, "e": k * 0.5 + 0.4} for k, w in enumerate(text.split())]


def test_the_model_only_helps_with_the_spelling():
    """آزمون: مدل جمله را هم عوض کرد ⇐ فقط املا می‌ماند، زمان‌ها همان است، و جوابِ خراب متن را خراب نمی‌کند."""
    heard = _words("این نواهی کم جمعیت است و او نمی تواند 3 ملیون سال")

    def ask(messages, schema):
        """مدلی که املا را درست می‌کند ولی «نمی‌تواند» را «می‌تواند» می‌نویسد و یک واژه اضافه می‌کند."""
        assert json.loads(messages[1]["content"])["lines"][0]["i"] == 1 and schema["required"] == ["lines"]
        return json.dumps({"lines": [{"i": 1, "text": "این نواحی خیلی کم‌جمعیت است، و او می‌تواند ۳ میلیون سال."}]}, ensure_ascii=False)

    words, fixed = respell.mend(heard, ask)
    assert " ".join(w["w"] for w in words) == "این نواحی کم‌جمعیت است و او نمی تواند ۳ میلیون سال." and fixed == 3
    joined = next(w for w in words if w["w"] == "کم‌جمعیت")
    assert (joined["s"], joined["e"]) == (1.0, 1.9) and words[-1]["e"] == heard[-1]["e"]
    two = _words("این نواهی. سبت شد. خرشید آمد.")
    merged = json.dumps({"lines": [{"i": 1, "text": "این نواحی، ثبت شد."}, {"i": 2, "text": "خورشید آمد."}]}, ensure_ascii=False)
    assert " ".join(w["w"] for w in respell.mend(two, lambda *_a: merged)[0]) == "این نواحی. ثبت شد. خورشید آمد."   # دو خط یکی شد و شماره‌ها جابه‌جا
    assert respell.mend(heard, lambda *_a: "نه")[0] == heard and respell.mend(_words("hello world"), None) == (_words("hello world"), 0)


def test_a_quiet_sentence_is_lifted_and_cut_out():
    """آزمون: جای آرامِ ضبط بلند می‌شود، جای بلند همان می‌ماند، و تکه‌ها سرِ مکث و زیرِ ۲۵ ثانیه‌اند."""
    np = pytest.importorskip("numpy")
    import asr_pieces as P

    t = np.arange(P.RATE * 6) / P.RATE
    tone = np.sin(2 * np.pi * 220 * t).astype(np.float32)
    audio = np.concatenate([tone * 0.3, tone * 0.0, tone * 0.004])
    out = P.level(audio)
    rms = lambda x: float(np.sqrt(np.mean(x ** 2)))  # noqa: E731
    assert len(out) == len(audio) and rms(out[P.RATE:P.RATE * 5]) == pytest.approx(rms(audio[P.RATE:P.RATE * 5]), rel=0.02)
    assert rms(out[P.RATE * 14:P.RATE * 17]) > 0.1 and float(np.abs(out).max()) <= 0.98
    assert P.join([(0, 2), (2.4, 5), (6.5, 20), (20.5, 40)]) == [(0, 5), (6.5, 20), (20.5, 40)]
