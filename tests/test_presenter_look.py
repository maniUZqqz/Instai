"""آزمونِ «مجری کیست و کجاست»: نقش از ایدهٔ قسمت، جا از صحنه، زن یا مرد هماهنگ با صدای راوی."""
from types import SimpleNamespace as NS

import pytest

from instai.production import depth_shots, presenter_look

IDEA = "باغداری که با این آب‌پاش باغش را یکنواخت آبیاری می‌کند؛ در پایان خودش رو به دوربین می‌گوید چرا راضی است"
CASES = [
    ("باغداری که با این آب‌پاش باغش را یکنواخت آبیاری می‌کند؛ در پایان خودش رو به دوربین می‌گوید چرا راضی است", "male", "man, a farmer"),
    ("یک حرکتِ کششی برای کارمندی که پشتِ میز می‌نشیند؛ همان مربی رو به دوربین دعوت می‌کند", "male", "man, a sports coach"),
    ("مربیِ خانم حرکت را نشان می‌دهد", "male", "woman, a sports coach"),
    ("خانمِ آشپزی که با این قابلمه غذا می‌پزد", "male", "woman, a chef"),
    ("معرفیِ آب‌پاش برای کشاورزان و مردمِ شهر", "", "friendly Iranian presenter in"),
    ("معرفیِ آب‌پاش", "female", "woman, a presenter"),
    ("ویدیو برای خانم‌ها دربارهٔ کرم", "male", "man, a presenter"),
]


def shot(text="Close-up of a sprinkler on a stone ledge.", idea=IDEA, location="crop field"):
    """نمای ساختگی."""
    return NS(technique="talking_video", image_prompt=text, speaker="", scene=NS(index=1, location=location, episode=NS(title="", goal="", logline=idea)))


@pytest.mark.parametrize("idea,voice,wanted", CASES)
def test_the_role_and_the_gender_come_from_the_idea(idea, voice, wanted):
    assert wanted in presenter_look.look(idea, voice)


def test_the_gardener_stands_in_his_field():
    text = depth_shots.picture(shot())
    assert "a farmer" in text and "crop field" in text and "sprinkler" not in text


def test_a_described_person_keeps_their_own_look_and_room():
    text = depth_shots.picture(shot("Photo of an Iranian woman with a headscarf. She smiles, in a sunny kitchen."))
    assert "headscarf" in text and "sunny kitchen" in text and "farmer" not in text and "crop field" not in text


def test_the_presenter_follows_the_voice(monkeypatch):
    for gender, noun in (("female", "Iranian woman, a presenter"), ("male", "Iranian man, a presenter"), ("", "Iranian presenter in")):
        monkeypatch.setattr(depth_shots, "voice_gender", lambda s, g=gender: g)
        assert noun in depth_shots.picture(shot(idea="معرفیِ آب‌پاش", location="مزرعه"))


@pytest.mark.django_db
def test_the_gender_of_the_voice_is_read_from_the_engine(monkeypatch):
    from instai.production import voices
    from instai.providers import tts

    monkeypatch.setattr(voices, "language_of", lambda page: "fa")
    monkeypatch.setattr(voices, "effective_engine", lambda engine, language: engine)
    s = NS(speaker="", scene=NS(episode=NS(series=NS(page=NS(characters=None)))))
    for voice, wanted in (("fa-IR-FaridNeural", "male"), ("", "female")):                 # خالی ⇒ صدای پیش‌فرضِ موتور
        monkeypatch.setattr(voices, "resolve", lambda character, language, page=None, v=voice: {"engine": "edge", "voice": v})
        assert depth_shots.voice_gender(s) == wanted
    monkeypatch.setattr(tts, "all_engines", lambda: 1 / 0)
    assert depth_shots.voice_gender(s) == ""
