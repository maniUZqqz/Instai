"""آزمونِ صدای شخصیت‌ها: مرد با صدای مرد، زن با صدای زن، دو نفرِ یک گفت‌وگو با دو صدا (production/voices.suit و صداهای آمادهٔ MOSS)."""
from __future__ import annotations

import wave

import pytest

from instai.agents import cast
from instai.production import voices
from instai.providers import tts

MAN = "a man in his late thirties with short dark hair and a neatly trimmed beard, wearing a navy blue polo shirt, dark trousers and brown shoes"
YOUNG = "a young man with curly brown hair, clean-shaven, wearing a red sweater, blue jeans and white sneakers"
WOMAN = "a woman in her early twenties with a light brown headscarf, wearing a cream blouse, a dark grey long skirt and black shoes"
HOST = "a woman about 35 years old with a pink headscarf, wearing a white coat, blue trousers and brown shoes"


@pytest.fixture
def page(db):
    """یک صفحهٔ فارسیِ خالی."""
    from instai.pages.models import ContentPage

    return ContentPage.objects.create(name="آزمونِ صدا", languages=["fa"])


def test_every_ready_voice_is_a_real_clip_with_a_free_licence():
    """آزمون: فایلِ هر صدای آماده هست، ۳ تا ۳۰ ثانیه است و مجوزش استفادهٔ تجاری را می‌پذیرد؛ دستِ کم یک زن و سه مرد."""
    rows = tts.moss_presets()
    for r in rows.values():
        assert r["license"] in ("CC0", "MIT", "Apache-2.0") and r["gender"] in ("female", "male")
        with wave.open(str(tts.VOICE_DIR / r["file"]), "rb") as w:
            assert 3.0 <= w.getnframes() / w.getframerate() <= 30.0 and w.getnchannels() == 1
    assert sum(r["gender"] == "male" for r in rows.values()) >= 3 and any(r["gender"] == "female" for r in rows.values())
    listed = tts.MossTTS().voices("fa")
    assert [v["id"] for v in listed] == ["lora", *rows] and [v["id"] for v in tts.MossTTS().voices("en")] == ["lora"]


@pytest.mark.parametrize("look, wanted", [
    (MAN, "male"), (YOUNG, "male"), (WOMAN, "female"), ("a boy about 9 years old, with curly brown hair, wearing a red t-shirt", "female"),
    ("a tiny sparrow with brown feathers and a yellow beak", "female"), ("an old brown bear with a blue scarf and small round glasses", "male"),
    ("a friendly cartoon character with big eyes, wearing a green apron", ""), ("", "")])
def test_the_voice_that_fits_a_look(look, wanted):
    """آزمون: جنسِ صدا از روی ظاهر؛ بچه و جانورِ کوچک صدای زیر، و ظاهرِ نامعلوم صدای راوی."""
    assert voices.kind_of(look) == wanted


def test_two_people_of_a_talk_do_not_share_a_voice(page):
    """آزمون: مرد و زنِ گفت‌وگو و مردِ دوم هر کدام صدای خودشان را دارند و هیچ‌کدام صدای راوی نیست؛ مجری با صدای راوی می‌ماند."""
    cast.remember(page, [{"name": n, "look": look, "shots": [1, 2]} for n, look in (("رضا", MAN), ("سارا", WOMAN), ("امید", YOUNG), ("مجری (خانم)", HOST))])
    rows = {c.name: c for c in page.characters.all()}
    said = {n: voices.resolve(c, "fa", page) for n, c in rows.items()}
    assert voices.gender(rows["رضا"], page) == voices.gender(rows["امید"], page) == "male" and voices.gender(rows["سارا"], page) == "female"
    assert len({said[n]["voice"] for n in ("رضا", "سارا", "امید")}) == 3 and "lora" not in {said[n]["voice"] for n in ("رضا", "سارا", "امید")}
    assert said["رضا"]["source"] == "look" and said["مجری (خانم)"]["voice"] == voices.resolve(None, "fa", page)["voice"]


def test_the_choice_of_the_owner_wins(page):
    """آزمون: صدایی که صاحبِ صفحه انتخاب کرده دست نمی‌خورد؛ راوی که صدای مرد دارد، مردِ داستان صدای دیگری می‌گیرد."""
    from instai.pages.models import Character
    from instai.production.models import VoiceCast

    mine = Character.objects.create(page=page, name="رضا", appearance="", voice={"engine": "piper", "voice_id": "fa_IR-gyro-medium"})
    other = Character.objects.create(page=page, name="امید", appearance="")
    VoiceCast.objects.create(character=other, language="fa", engine="moss", voice_id="kaveh")
    assert voices.suit(mine, MAN, page) == voices.suit(other, YOUNG, page) == ""
    assert voices.resolve(mine, "fa", page)["voice"] == "fa_IR-gyro-medium" and voices.resolve(other, "fa", page)["voice"] == "kaveh"
    page.set_profile("audio", {"narration_voice": "arash"})
    third = Character.objects.create(page=page, name="مرتضی", appearance="")
    assert voices.suit(third, MAN, page) not in ("", "arash")
    page.set_profile("audio", {"narration_engine": "piper"})
    assert voices.resolve(third, "fa", page)["voice"] == "arash"                    # موتورِ دیگری انتخاب شده: صدای خودِ صفحه


def test_a_draft_character_with_only_our_voice_is_still_a_draft(page):
    """آزمون: صدایی که برنامه گذاشته دست‌خوردگی نیست و پیش‌نویسِ کهنه همچنان برداشته می‌شود؛ صدایی که آدم گذاشته نگهش می‌دارد."""
    cast.remember(page, [{"name": "رضا", "look": MAN, "shots": [1]}, {"name": "امید", "look": YOUNG, "shots": [1]}])
    a, b = page.characters.get(name="رضا"), page.characters.get(name="امید")
    b.voice = {**b.voice, "engine": "moss", "voice_id": "amir"}
    b.save()
    assert cast.forget({a.pk, b.pk}) == 1 and [c.name for c in page.characters.all()] == ["امید"]


def test_moss_speaks_from_the_right_clip_and_other_engines_do_not_get_the_name(monkeypatch, tmp_path):
    """آزمون: «arash» کلیپِ خودش را به سرورِ MOSS می‌برد؛ ضبطِ خودِ مشتری مقدم است؛ Piperِ پشتیبان این نام را نمی‌بیند."""
    sent = []

    class Answer:
        """جوابِ ساختگیِ سرور."""

        def raise_for_status(self):
            """همیشه درست."""

        def json(self):
            """یک جوابِ درست."""
            return {"ok": True, "sample_rate": 24000}

    def post(_url, json, timeout):                                                   # noqa: A002 - نامِ پارامترِ requests
        """درخواست را نگه می‌دارد و یک wavِ کوتاه می‌نویسد."""
        sent.append(json["reference"])
        with wave.open(json["out"], "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(b"\0\0" * 2400)
        return Answer()

    monkeypatch.setattr(tts.requests, "post", post)
    moss = tts.MossTTS(url="http://127.0.0.1:9")
    moss.synthesize("سلام", tmp_path / "a.wav", voice="arash")
    moss.synthesize("سلام", tmp_path / "b.wav", voice="arash", reference=str(tmp_path / "mine.wav"))
    assert sent[0].endswith("piper-ganji.wav") and sent[1].endswith("mine.wav")
    assert tts.voice_of_engine("piper", "arash") is None and tts.voice_of_engine("moss", "arash") == "arash" and tts.voice_of_engine("piper", "fa_IR-gyro-medium") == "fa_IR-gyro-medium"


def test_the_casting_card_names_the_automatic_voice(page):
    """آزمون: کارتِ «انتخاب صدا» برای صدای خودکار نامش را می‌گوید و «صدا ندارد» نمی‌نویسد؛ بعد از انتخابِ صاحبِ صفحه، خودکار کنار می‌رود."""
    from instai.story.models import Episode, Scene, Series, Shot
    from instai.studio import preprod

    cast.remember(page, [{"name": "رضا", "look": MAN, "shots": [1, 2]}])
    ep = Episode.objects.create(series=Series.objects.create(page=page, title="س"), title="ق", number=1)
    scene = Scene.objects.create(episode=ep, index=1)
    Shot.objects.create(scene=scene, index=1, narration="سلام، خوبی؟", speaker="رضا", duration_sec=3)
    row = preprod.casting_rows(ep)[0]
    assert row["has_voice"] and row["auto"]["gender"] == "male" and "مرد" in row["auto"]["label"] and not row["voice_id"]
    ids = [v["id"] for v in preprod.voice_options("fa")]
    assert "moss:lora" in ids and "moss:arash" in ids, "names of the voices are listed even while the speech engine is off"
    preprod.set_voice(page.characters.get(name="رضا"), "moss:kaveh")
    row = preprod.casting_rows(ep)[0]
    assert row["voice_id"] == "kaveh" and row["has_voice"] and row["auto"] == {}


def test_the_narration_plan_never_writes_a_voice_without_a_name(page):
    """آزمون: خطِ شخصیتی که فقط صدای خودکار دارد در طرحِ روایت «auto» است، نه «:»."""
    from instai.story.models import Episode, Scene, Series, Shot
    from instai.studio import ladder_bridge

    cast.remember(page, [{"name": "رضا", "look": MAN, "shots": [1, 2]}])
    series = Series.objects.create(page=page, title="س")
    ep = Episode.objects.create(series=series, title="ق", number=1)
    Shot.objects.create(scene=Scene.objects.create(episode=ep, index=1), index=1, narration="سلام، خوبی؟", speaker="رضا", duration_sec=3)
    assert [r["voice"] for r in ladder_bridge.derive_narration(series, ep)["lines"]] == ["auto"]
