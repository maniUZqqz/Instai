"""مدلِ ویدیو باید بداند چه چیزی حرکت می‌کند (تا ۰٫۳۶٫۴ فقط پرامپتِ تصویر می‌رفت و آدم‌ها خشک می‌ماندند).

The video model must be told what MOVES: until 0.36.4 it got the picture prompt only and people stood like statues."""
import re
from types import SimpleNamespace

import pytest

from instai.agents import moves
from instai.production import hero


def shot(image="", motion="", move="zoom_in", description=""):
    """یک نمای ساختگی. A stand-in shot."""
    return SimpleNamespace(image_prompt=image, motion=motion, camera={"move": move}, description=description)


def test_every_checked_movement_has_its_own_steps():
    """هر حرکتِ ورزشی دستورِ خودش را دارد و مدل همان را اول می‌شنود."""
    assert {m[4] for m in moves.MOVES} == set(moves.MOTION)
    for _kind, _parts, _text, picture, guide in moves.MOVES:
        p = hero.video_prompt(shot(f"{moves._MAN} {picture}, anime look"), "slow cinematic camera move")
        assert p.lower().startswith(moves.MOTION[guide].lower()[:40]), guide
        assert "slow cinematic camera move" in p


def test_what_the_owner_wrote_wins():
    """چیزی که کاربر در استوری‌بورد نوشته مقدم است."""
    picture = next(m[3] for m in moves.MOVES if m[4] == "squat")
    assert hero.video_prompt(shot(f"A man {picture}", "he waves at the camera")).startswith("He waves at the camera")


def test_a_person_is_alive_and_a_place_has_air():
    """بی دستورِ حرکت هم آدم نفس می‌کشد و صحنه مرده نیست؛ دوربین همانی است که نما دارد."""
    p = hero.video_prompt(shot("An old craftsman, a man at his bench", move="pan_left"))
    assert "breathes" in p and "pans slowly to the left" in p
    p = hero.video_prompt(shot("a castle above the clouds", move="zoom_out"))
    assert "person" not in p and "pulls back" in p


def test_the_picture_is_not_described_at_length_again():
    """صحنه کوتاه می‌شود؛ عکس خودش آن را نشان می‌دهد."""
    p = hero.video_prompt(shot("word " * 90, "the leaves sway"))
    assert len(re.findall(r"\bword\b", p)) == hero.VIDEO_SCENE_WORDS


@pytest.mark.django_db
def test_motion_is_kept_edited_and_only_then_changes_the_clip():
    """ذخیره، ویرایش و هش: کلیپِ نمای بی «حرکت» کهنه نمی‌شود، نمای ویرایش‌شده می‌شود."""
    from instai.pages.models import ContentPage
    from instai.production import pipeline
    from instai.story import services
    from instai.story.models import Episode, Series

    page = ContentPage.objects.create(name="p")
    ep = Episode.objects.create(series=Series.objects.create(page=page, title="s"), number=1, title="e")
    services.save_storyboard(ep, {"scenes": [{"title": "a", "shots": [
        {"description": "d", "image_prompt": "a man", "motion": "he turns his head", "technique": "wan_i2v", "duration_sec": 4},
        {"description": "d", "image_prompt": "a hill", "technique": "wan_i2v", "duration_sec": 4}]}]})
    one, two = services.all_shots(ep)
    assert (one.motion, two.motion) == ("he turns his head", "")
    assert services.storyboard_dict(ep)["scenes"][0]["shots"][0]["motion"] == "he turns his head"
    kf = SimpleNamespace(sha256="x")
    before = pipeline.clip_hash(two, kf)
    services.update_shot(two, {"motion": "grass sways"})
    assert pipeline.clip_hash(two, kf) != before
