"""تلفظِ فارسی در InstAI: همان لایه و واژه‌نامهٔ NM. Persian pronunciation: NMarketing's layer and lexicon."""
from types import SimpleNamespace

import pytest

from instai.voicetone import fa_pron, pronounce


@pytest.fixture
def lexicon(monkeypatch):
    """عمقِ «lexicon» برای همهٔ موتورها. The deep setting for every engine."""
    monkeypatch.setattr(fa_pron, "DEFAULT_DEPTH", {"moss": "lexicon", "plain": "normalize", "edge": "normalize", "piper": "lexicon"})


def test_hard_words_get_marks_and_keep_their_letters(lexicon):
    """اعراب اضافه می‌شود، املا عوض نمی‌شود."""
    out = pronounce.engine_text("مصاحبه با قهرمان کشتی هر روز صبح", "moss")
    assert "مُصاحِبِه" in out and "کُشتی" in out and "صُبح" in out
    assert "".join(c for c in out if not 0x64B <= ord(c) <= 0x652) == "مصاحبه با قهرمان کشتی هر روز صبح"


def test_other_languages_and_other_engines_are_left_alone(lexicon):
    """انگلیسی و موتورهایی که با اعراب بدتر می‌شوند دست نمی‌خورند."""
    assert pronounce.engine_text("Good morning", "moss", "en") == "Good morning"
    for engine in ("edge", "pocket", "piper"):
        assert pronounce.engine_text("هر روز صبح", engine) == "هر روز صبح"


def test_a_broken_layer_never_stops_the_voice(lexicon, monkeypatch):
    """خطای لایه ⇒ همان متن گفته می‌شود."""
    monkeypatch.setattr(fa_pron, "prepare", lambda *a, **k: 1 / 0)
    assert pronounce.engine_text("هر روز صبح", "moss") == "هر روز صبح"


def test_the_library_fills_gaps(lexicon, tmp_path, monkeypatch):
    """واژه‌ای که در واژه‌نامهٔ دست‌چین نیست از کتابخانه می‌آید."""
    csv = tmp_path / "k.csv"
    csv.write_text("grapheme,phoneme\nزرافه,\"['zarrAfe']\"\n", encoding="utf-8")
    fa_pron.library.build(csv, tmp_path / fa_pron.library.FILENAME)
    monkeypatch.setattr(pronounce, "settings", SimpleNamespace(DATA_DIR=tmp_path))
    assert "زَرّافِه" in pronounce.engine_text("یک زرافه دیدم", "moss").replace("زَر\u0651", "زَرّ")


def test_captions_keep_the_written_text(monkeypatch, tmp_path):
    """متنِ زیرنویس همان نوشته است: وقتی موتور متنِ اعراب‌دار می‌گیرد، زمان‌های واژه‌ایِ آن متن به زیرنویس نمی‌رسد."""
    from instai.providers.tts import TTSResult
    from instai.voicetone import pronounce, speak

    got = []
    monkeypatch.setattr(pronounce, "engine_text", lambda text, engine, lang: text.replace("صبح", "صُبح"))

    def fake(ctx, tts, text, out, voice, lang, seed):
        got.append(text)
        return TTSResult(path=out, seconds=1.0, engine="x", voice="v", sample_rate=24000, words=[{"w": text, "s": 0, "e": 1}])

    res = speak.speak_line(None, None, "صبح بخیر", tmp_path / "a.wav", {}, "fa", 1, None, speak=fake)
    assert got == ["صُبح بخیر"] and res.words == []


def test_a_joined_compound_is_said_in_two_parts_only_by_moss():
    """«آبپاش» برای MOSS «آب پاش» نوشته می‌شود (۱۲/۲۸: از ۸ غلط به ۱)؛ موتورهای دیگر و واژه‌های دیگر دست نمی‌خورند."""
    from instai.voicetone import fa_pron
    from instai.voicetone.fa_pron.render import split_compounds

    text = "آبپاشِ ما آب را یکنواخت پخش می‌کند."
    assert fa_pron.for_engine(text, "moss").text == "آب پاشِ ما آب را یک نواخت پخش می‌کند."
    assert "آبپاشِ" in fa_pron.for_engine(text, "plain").text
    assert split_compounds("یِکنَواختی آب‌پاش‌ها") == "یِک نَواختی آب پاش‌ها"
    assert all(split_compounds(w) == w for w in ("گلاب پاشیدن", "کتابپاش", "باغ‌ها"))
