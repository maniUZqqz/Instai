"""کسی که حرف می‌زند لبش هم تکان می‌خورد (`production/speaking.py`)."""
from types import SimpleNamespace as NS

import pytest

from instai.agents.motions import TOGETHER
from instai.production import hero, speaking

COACH = "a man about 38 years old with short black hair, a trimmed black beard, an athletic build, a plain dark green t-shirt, black training trousers and black trainers"
SINA = "a slim man about 24 years old with curly brown hair, clean-shaven, a plain light grey t-shirt, dark blue training trousers and white trainers"


def test_the_speaker_is_named_by_what_is_seen():
    """نامِ فارسی به مدلِ ویدیو نمی‌رسد؛ مو و پیراهن می‌رسد."""
    assert speaking.called(COACH) == "the man with short black hair in the plain dark green t-shirt"
    assert speaking.called("") == ""


def test_in_a_dialogue_one_talks_and_the_other_listens():
    """دو نفر در قاب: گوینده با ظاهرش نشان داده می‌شود و دیگری دهانش بسته است."""
    said = speaking.add(TOGETHER, f"Main character: {COACH}. Second character: {SINA}. Waist-up shot. The first man faces the second man.", SINA)
    assert said.startswith("the slim man with curly brown hair in the plain light grey t-shirt is talking, his lips open and close")
    assert "the other one listens with a closed mouth" in said and "hands keep still" in said and "nods" not in said


def test_one_person_goes_on_with_the_action_and_talks():
    """کارِ خودِ عکس می‌ماند و حرف زدن به آن اضافه می‌شود."""
    said = speaking.add("The man rubs his chin, the camera pushes in very slowly", f"Main character: {SINA}. Close-up. The man looks thoughtful.", SINA)
    assert said.startswith("The man rubs his chin") and "he is talking, his lips open and close in small speaking movements all the time" in said and said.find("is talking") < (said + ", the camera").find("the camera")


@pytest.mark.parametrize("picture", ["Wide shot. The man sits slumped on a bench, head in his hands.", "The man lies asleep in bed.", "The man is seen from behind at the window.", "Close-up of the hands of the man on a bar."])
def test_a_hidden_face_is_left_alone(picture):
    """صورتی که پیدا نیست لب ندارد."""
    assert speaking.add("the man breathes", f"Main character: {SINA}. {picture}", SINA) == "the man breathes"


def test_a_voice_from_outside_the_picture_changes_nothing():
    """راوی، یا شخصیتی که در این نما نیست."""
    assert speaking.add("the man breathes", f"Main character: {SINA}. The man stands.", COACH) == "the man breathes"
    assert speaking.add("the man breathes", f"Main character: {SINA}. The man stands.", "") == "the man breathes"
    shot = NS(image_prompt=f"Main character: {SINA}. The man stands.", description="", motion="the man breathes", camera={}, speaker="راوی")
    assert "lips" not in hero.video_prompt(shot)


def test_a_speaker_does_not_stare_at_a_mirror():
    """«به تصویرش در آینه خیره می‌ماند» با حرف زدن جور نیست: آینه می‌رود و به‌جای خیره شدن سر با حرف تکان می‌خورد (نمای سومِ «دفترچهٔ سینا»)."""
    from instai.production import framing

    assert framing.no_mirror("The man stares intently at his reflection in a gym mirror, a look of disappointment on his face.") == "The man looks ahead, a look of disappointment on his face."
    move = framing.tucked("The man continues to gaze intently at his reflection", "The man stands.")
    assert move == "The man continues to look ahead" and framing.no_mirror("She looks at her reflection in the lake.") == "She looks at her reflection in the lake."
    said = speaking.add(move, f"Main character: {SINA}. Waist-up shot. The man looks ahead.", SINA)
    assert said.startswith("The man nods slightly with the words, he is talking, his lips open and close") and "look ahead" not in said
