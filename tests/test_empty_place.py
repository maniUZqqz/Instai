"""آزمونِ نمای بی‌آدم: سبکِ «ژستِ پویا» در خیابانِ خالی آدم نمی‌کشد، و نمای آدم‌دار دست نمی‌خورد (`instai/styles/empty_place.py`)."""
from __future__ import annotations

import pytest

from instai.styles import empty_place
from instai.styles.builtin_styles import BUILTIN_STYLES


@pytest.mark.parametrize("text, empty", [
    ("The streetlight continues to burn, but in the deep shadows at the edges of the frame, several pairs of glowing eyes begin to appear.", True),
    ("A single street lamp shines brightly at the end of a long, dark alleyway, the wet asphalt reflecting its light.", True),
    ("A black barbell with round plates on the rubber floor of a gym.", True),
    ("Main character: a gigantic demon made of black smoke. The demon fills the frame.", False),
    ("Close-up of two hands wrapping a white bandage.", False),
    ("Wide shot. The man stands on the wet asphalt.", False),
    ("A grey cat sleeps on a warm car.", False),
    ("", False),
])
def test_a_place_is_told_from_a_scene_with_somebody(text, empty):
    """آزمون: جای خالی شناخته می‌شود؛ آدم، دست، حیوان و هیولا یعنی «خالی نیست»."""
    assert empty_place.applies(text) is empty


def test_the_action_style_keeps_its_drawing_and_loses_its_poses():
    """آزمون: از سبکِ اکشن ژست، خطِ سرعت و ضربه می‌رود؛ دستِ نقاشی، رنگ و نور می‌ماند."""
    said = empty_place.style("shonen action anime, dynamic foreshortened poses, thick expressive linework, speed lines, impact flashes, saturated colours, dramatic low angle")
    assert said == "shonen action anime, thick expressive linework, saturated colours, dramatic low angle"


def test_every_style_still_says_how_it_is_drawn():
    """آزمون: هیچ سبکِ آماده‌ای در نمای بی‌آدم خالی نمی‌شود."""
    for key, row in BUILTIN_STYLES.items():
        words = row.get("image_positive") or ""
        if words:
            assert len(empty_place.style(words).split(",")) >= 2, (key, empty_place.style(words))


@pytest.mark.django_db
def test_an_empty_street_is_drawn_without_the_words_for_bodies(monkeypatch):
    """آزمون: متنِ سبک برای نمای خیابان بی ژست است و برای نمای آدم‌دار همان است."""
    from types import SimpleNamespace

    from instai.production import pipeline

    monkeypatch.setattr(pipeline, "style_prompt", lambda _ep: "shonen action anime, dynamic foreshortened poses, saturated colours")
    street = SimpleNamespace(image_prompt="A wet empty street at night with one burning lamp.", technique="parallax_25d")
    man = SimpleNamespace(image_prompt="A man stands under a lamp.", technique="wan_i2v")
    assert pipeline.shot_style(street, None) == "shonen action anime, saturated colours"
    assert "poses" in pipeline.shot_style(man, None)
