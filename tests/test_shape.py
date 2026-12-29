"""شکلِ قابِ صفحه در همهٔ مرحله‌ها یکی است و ۹:۱۶ مثلِ قبل مانده."""
import pytest

from instai.pages import profiles
from instai.production import hero, pipeline, shape
from instai.render import assemble as asm


def test_vertical_sizes_are_the_old_ones():
    assert pipeline.KF_SIZE == {"preview": (448, 800), "final": (832, 1472)}
    assert shape.video_size("9:16") == (480, 832) and shape.sheet_size("9:16") == (576, 1024)
    p, f = asm.RenderOptions.for_mode("preview"), asm.RenderOptions.for_mode("final")
    assert (p.width, p.height, f.width, f.height) == (360, 640, 1080, 1920)


@pytest.mark.parametrize("aspect", shape.ASPECTS)
def test_every_size_has_the_shape_and_fits_the_engines(aspect):
    w, h = (int(x) for x in aspect.split(":"))
    sizes = [shape.keyframe_size(aspect, "preview"), shape.keyframe_size(aspect, "final"), shape.video_size(aspect), shape.sheet_size(aspect)]
    for x, y in sizes:
        assert x % 16 == 0 and y % 16 == 0 and abs(x / y - w / h) < 0.05
    for mode in ("preview", "final"):
        o = asm.RenderOptions.for_mode(mode, aspect=aspect)
        assert o.width % 2 == 0 and o.height % 2 == 0 and abs(o.width / o.height - w / h) < 0.02
    assert aspect in shape.frame_words(aspect)


def test_a_shape_that_is_not_offered_becomes_vertical():
    assert profiles.normalize("visual", {"aspect_ratio": "4:5"})["aspect_ratio"] == "9:16"
    assert profiles.normalize("visual", {"aspect_ratio": "16:9"})["aspect_ratio"] == "16:9"


@pytest.mark.django_db
def test_the_page_shape_reaches_keyframe_render_and_video(monkeypatch):
    from instai.story import services as story

    page = story.create_page({"name": "p", "format": "story_series", "languages": ["fa"]})
    series = story.create_series(page, {"title": "s", "premise": "x", "target_episodes": 1})
    from instai.story.models import Episode

    ep = series.episodes.first() or Episode.objects.create(series=series, number=1)
    assert pipeline.kf_size(ep, "final") == (832, 1472)
    page.set_profile("visual", {**page.profile("visual"), "aspect_ratio": "16:9"})
    ep.refresh_from_db()
    assert pipeline.kf_size(ep, "final") == (1472, 832)
    o = pipeline.render_options(ep, "final")
    assert (o.width, o.height) == (1920, 1080)
    assert shape.video_size(shape.of_page(page)) == (832, 480)
