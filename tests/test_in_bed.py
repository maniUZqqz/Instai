"""آدمِ خوابیده: سر روی بالش و پتو تا سینه؛ بدنِ درازکشیده را مدلِ عکس خراب می‌کشید (۱۴۰۵/۱۰/۰۸)."""
import pytest

from instai.production import framing


@pytest.mark.parametrize("text, lying", [
    ("A cartoon man is sleeping peacefully on a comfortable bed, his mouth slightly open.", True), ("The sleeping person is now smiling and waving goodbye.", True),
    ("She is still lying in bed in the bright bedroom.", True), ("Wide shot. A woman lies on a sofa under a lamp.", True), ("Photo of a man about 45, asleep in his bed. The man snores.", True),
    ("A woman watches her sleeping child from the door.", False), ("The doctor holds a box of sleeping pills.", False), ("A man lies on his back on a yoga mat and lifts his legs.", False),
    ("A cat is sleeping on a pillow.", False), ("A man sits on the edge of the bed.", False), ("Close-up of the hands of a sleeping woman.", False), ("A healthy lung resting on a pillow in a bedroom.", False)])
def test_who_is_in_bed(text, lying):
    """فقط آدمی که خودش خوابیده؛ نه بیننده‌اش، نه گربه، نه حرکتِ روی زمین."""
    assert framing.in_bed(text) is lying and (framing.kind(text) == "bed") is lying


def test_the_order_for_a_sleeper():
    """یک اندازه گفته می‌شود، پابرهنه گفته نمی‌شود و دستِ مشغول زیرِ پتو نمی‌رود."""
    text = "Wide shot of a man sleeping in his bed."
    assert framing.bed(text) == framing.sentence(text) + " A man sleeping in his bed." and "under the blanket" in framing.sentence(text)
    assert "under the blanket" not in framing.sentence("The sleeping woman is now waving goodbye.")
    assert framing.look("a cartoon man, with short hair, wearing light grey pajamas, and bare feet", text) == "a cartoon man, with short hair, wearing light grey pajamas"
    assert framing.bed("A man waters a plant.") == "A man waters a plant."


def test_klein_keeps_its_defaults():
    """چهار گام و اندازهٔ قاب پیش‌فرضِ مدل است؛ یک بار پشتِ یک توضیح جا مانده و خاموش شده بود."""
    from instai.providers.comfy.workflows import get_workflow

    assert get_workflow("flux2_klein_refs").defaults == {"seed": None, "steps": 4, "width": 832, "height": 1472}


def test_the_movement_is_calm():
    """لرزش، عرق و دیوارِ موج‌دار از جملهٔ حرکت می‌رود؛ برگ می‌لرزد و کارِ اصلی می‌ماند."""
    calm = framing.calm
    assert calm("The man raises his finger slowly, a subtle twitch in his hand. A leaf trembles in the pot.") == "The man raises his finger slowly. A leaf trembles in the pot."
    assert calm("A ripple passes through the wall, the woman nods shakily and smiles, her hands tremble") == "the woman nods and smiles"
    assert calm("The man's hands tremble.") == "The man's hands tremble."
    assert calm("The farmer pours water on the soil; the water shines.") == "The farmer pours water on the soil; the water shines."


@pytest.mark.parametrize("text, said", [("A young woman sits at a desk. She holds a mug of tea.", True), ("A doctor examines a patient.", False), ("A vase on a table.", False),
                                        ("Close-up of the hands of a woman.", False), ("A couple walks in a park.", False), ("A cat sleeps on a sofa.", False)])
def test_one_person_has_two_arms(text, said):
    """شمارِ دست فقط برای نمای یک‌نفره گفته می‌شود."""
    from instai.production import same_person

    assert bool(same_person.one_body(text)) is said


def test_both_hands_are_at_the_cup():
    """چیزی در دست دارد و کارِ دیگری نمی‌کند ⇐ هر دو دست روی همان؛ اشاره، نوشتن یا یک‌دستی ⇐ فقط شمارِ دست؛ خوابیده ⇐ هیچ."""
    assert framing.both_hands("She holds a steaming mug of tea.") and framing.BOTH_HANDS in framing.arms("A man reads a book.")
    for text in ("He holds a cup in one hand and waves.", "She holds a pen and writes.", "A man walks in a park.", "The doctor holds a stethoscope and points to a chart."):
        assert framing.arms(text) == "One person with two arms and two hands."
    assert framing.arms("A man is sleeping in his bed, holding a pillow.") == ""
