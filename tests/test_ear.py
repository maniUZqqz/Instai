"""گوشِ گوینده: آنچه فرستاده می‌شود، حلقهٔ «بگو، بشنو، دوباره بگو» در خودِ رایانهٔ کارگر، و رفتار وقتی مدلِ شنیدن نصب نیست."""
from __future__ import annotations

import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

from instai.gpu import executors
from instai.providers.tts import TTSResult
from instai.voicetone import ear, hear


def _wav(path: Path, seconds: float) -> None:
    """یک WAVِ ساکت."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
        w.writeframes(b"\0\0" * int(8000 * seconds))


class _Voice:
    """گویندهٔ ساختگی: هر برداشت به طولِ شمارهٔ خودش."""

    id, resource, accepts_tone = "moss", "gpu", False

    def __init__(self):
        self.said = []

    def synthesize(self, text, out, **kw):
        """یک برداشت."""
        self.said.append((text, kw.get("seed")))
        _wav(out, len(self.said))
        return TTSResult(out, float(len(self.said)), "moss", "arash", 8000)


@pytest.fixture
def task(tmp_path, monkeypatch):
    """کارِ گفتار با گوینده و گوشِ ساختگی."""
    voice = _Voice()
    monkeypatch.setattr("instai.providers.tts.get_tts", lambda *_a: voice)
    io = SimpleNamespace(out_dir=tmp_path, in_dir=tmp_path, input=lambda n: tmp_path / n, progress=lambda *a: None, cancelled=lambda: False)

    def run(heard, **payload):
        """اجرا با فهرستِ آنچه «شنیده» می‌شود؛ None = نصب نیست."""
        lines = list(heard or [])
        fake = SimpleNamespace(available=lambda: heard is not None, hear=lambda _p: lines.pop(0) if lines else None)
        monkeypatch.setattr(ear, "ear", lambda: fake)
        return executors.run_voice_tts({"engine": "moss", "text": "کشتی آمد", "seed": 5, **payload}, io), voice, tmp_path
    return run


def test_the_wanted_text_has_no_marks():
    """متنِ خواسته‌شده بی اعراب است و زبانِ دیگر شنیده نمی‌شود."""
    check = ear.check_for("کُشتی به بَندر رسید")
    assert check["want"] == "کشتی به بندر رسید" and check["takes"] == 3 and "کُشتی به بَندر رسید" not in check["alts"]
    assert ear.check_for("hello", "en") is None and ear.check_for(" ") is None


def test_a_wrong_word_is_spoken_again_and_the_best_take_stays(task):
    """برداشتِ اول غلط، دوم درست: دومی می‌ماند و مدتش درست است."""
    res, voice, out = task(["کاشی آمد", "کشتی آمد"], check={"want": "کشتی آمد", "alts": ["کِشتی آمد"], "takes": 3})
    assert res["heard"]["takes"] == 2 and res["heard"]["wrong"] == [] and len(voice.said) == 2
    assert res["seconds"] == 2.0 and res["files"][0]["name"] == "speech.wav" and [p.name for p in out.glob("*.wav")] == ["speech.wav"]
    assert ear.heard_of(res)["score"] > 0.9


def test_a_worse_retake_does_not_replace_the_first(task):
    """برداشتِ بدتر جای بهتر را نمی‌گیرد و مدت از خودِ فایل است."""
    res, voice, _out = task(["کشتی آمده", "بله", "نه"], check={"want": "کشتی سفید آمد", "takes": 3})
    assert len(voice.said) == 3 and res["seconds"] == 1.0 and res["heard"]["wrong"]


@pytest.mark.parametrize("heard,payload", [(None, {"check": {"want": "کشتی آمد"}}), (["x"], {}), ([], {"check": {"want": "کشتی آمد"}})])
def test_without_a_recogniser_speech_is_unchanged(task, heard, payload):
    """نصب نبودن، نخواستن یا خرابیِ شنیدن ⇒ یک برداشت، بی هشدار."""
    res, voice, _out = task(heard, **payload)
    assert len(voice.said) == 1 and "heard" not in res and ear.heard_of(res) is None and res["seconds"] == 1.0


def test_the_recogniser_is_found_beside_the_app(tmp_path, monkeypatch, settings):
    """محیط و مدل در پوشهٔ مشترکِ سیستمِ پردازش پیدا می‌شوند؛ مدلِ کوچک به کار نمی‌رود."""
    monkeypatch.delenv("INSTAI_ASR_PYTHON", raising=False); monkeypatch.delenv("INSTAI_ASR_MODEL", raising=False)
    settings.BASE_DIR = tmp_path / "instai"
    assert ear.command() is None
    data = tmp_path / "node-data"
    for p in ("venvs/asr/Scripts/python.exe", "models/faster-whisper-small/model.bin"):
        (data / p).parent.mkdir(parents=True); (data / p).write_bytes(b"x")
    assert ear.command() is None
    (data / "models/faster-whisper-large-v3-turbo").mkdir(); (data / "models/faster-whisper-large-v3-turbo/model.bin").write_bytes(b"x")
    cmd = ear.command()
    assert cmd[2] == "--serve" and "turbo" in cmd[-1] and Path(cmd[1]).is_file()


def test_same_core_as_nmarketing():
    """هستهٔ مشترک تابع‌های قراردادی را دارد."""
    assert hear.compare("کشتی آمد", "کشتی آمد")["score"] == 1.0 and hear.compare("کافی", "کاشی")["wrong"] == ["کافی"]
