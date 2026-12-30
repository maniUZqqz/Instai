"""آزمون‌های زمینهٔ کارت‌ها از قابِ خودِ فیلم (`motion_plan/film_backdrop.py`): کدام قاب، چقدر تیره، و اینکه سبک‌های بی‌تصویر صفحهٔ خودشان را نگه می‌دارند.

The background of a number / text card comes from the neighbouring shot of the film."""
from __future__ import annotations

import base64
import io
from pathlib import Path

import pytest

from tests.test_motion_pipeline import motion_episode

REMOTION = Path(__file__).resolve().parents[1] / "remotion"


def picture(path: Path, colour, spot=(255, 255, 255)) -> Path:
    """یک عکسِ آزمایشی با یک لکهٔ روشن می‌سازد."""
    from PIL import Image

    im = Image.new("RGB", (480, 832), colour)
    im.paste(spot, (150, 200, 330, 420))
    im.save(path)
    return path


def test_white_text_reads_on_the_brightest_spot_and_the_room_keeps_its_colour(tmp_path):
    """آزمون: متنِ سفید روی روشن‌ترین نقطهٔ زمینه هم خواناست و ته‌رنگِ اتاق می‌ماند."""
    from PIL import Image

    from instai.motion_plan import film_backdrop as fb

    uri, mean = fb.soft(picture(tmp_path / "a.png", (240, 170, 215)))
    im = Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1]))).convert("RGB")
    assert max(im.size) == 832 and len(uri) < 120_000
    brightest = max(fb._luminance(px) for px in im.resize((60, 104)).getdata())
    assert 1.05 / (brightest + 0.05) >= fb.CONTRAST - 0.5                                      # کمی جا برای فشرده‌سازیِ JPEG
    r, g, _b = (int(mean[i:i + 2], 16) for i in (1, 3, 5))
    assert r > g + 8, "a pink room stays pink"


@pytest.mark.django_db
def test_a_card_stands_in_front_of_the_shot_before_it(api, worker, settings):
    """آزمون: کارت قابِ نمای پیش از خودش را می‌گیرد؛ عکسِ جانشین و کارتِ دیگر حساب نیست و با عوض شدنِ آن قاب، هشِ کارت هم عوض می‌شود."""
    from instai.assets import storage
    from instai.motion_plan import film_backdrop as fb

    ep_id, picked, shots = motion_episode(api, worker)
    ep = shots[0].scene.episode
    card = picked[-1]
    at = [s.pk for s in shots].index(card.pk)
    before = next(s for s in reversed(shots[:at]) if s.technique != "motion_graphics")

    def frame(shot, provider, colour):
        """یک کیفریم با سازندهٔ دلخواه برای نما ثبت می‌کند."""
        tmp = picture(Path(settings.MEDIA_ROOT) / f"t{shot.pk}-{provider}-{colour[0]}.png", colour)
        return storage.register(tmp, f"episodes/{ep.pk}/keyframes/t{shot.pk}-{provider}-{colour[0]}.png", kind="image", role="keyframe", page=ep.series.page, episode=ep, shot=shot,
                                input_hash=f"{provider}{colour[0]}", provenance={"provider": provider})

    kit = {"family": "anime", "palette": {}}
    assert fb.frame_of(card, ep) is None and fb.mark(card, ep, kit) == [], "nothing drawn yet: the style's own page, and old hashes stay"
    frame(before, "placeholder", (10, 10, 10))
    assert fb.frame_of(card, ep) is None, "a stand-in picture is not the film"
    a = frame(before, "comfyui", (200, 120, 180))
    assert fb.frame_of(card, ep).pk == a.pk
    first = fb.mark(card, ep, kit)
    assert first and fb.mark(card, ep, {"family": "graphic"}) == [], "a flat graphic style keeps its own page"
    frame(before, "comfyui", (90, 120, 180))
    assert fb.mark(card, ep, kit) != first


@pytest.mark.django_db
def test_the_kit_of_a_card_has_light_text_on_the_film(api, worker, settings, monkeypatch):
    """آزمون: کیتِ کارت عکسِ محو و رنگ‌های تیرهٔ خودِ فیلم را دارد؛ عکسِ خراب کارت را نمی‌اندازد."""
    from types import SimpleNamespace

    from instai.assets import storage
    from instai.motion_plan import film_backdrop as fb
    from instai.motion_plan import shots as motion

    pic = picture(Path(settings.MEDIA_ROOT) / "k.png", (200, 120, 180))
    asset = SimpleNamespace(pk=1, path="k.png", input_hash="x")
    base = {"family": "anime", "palette": {"background": "#DDE6FA", "primary": "#8899CC", "secondary": "#FF6F91", "accent": "#FFC857", "shadow": "#22335A", "highlight": "#FFFFFF"}}
    monkeypatch.setattr(motion, "kit_of_episode", lambda ep: base)
    monkeypatch.setattr(fb, "frame_of", lambda shot, ep: asset)
    monkeypatch.setattr(storage.storage, "path_for", lambda p: pic)
    kit = fb.kit_for(object(), None)
    assert kit["backdrop_image"].startswith("data:image/jpeg;base64,") and kit["palette"]["accent"] == "#FFC857" and base["palette"]["background"] == "#DDE6FA"
    bg = [int(kit["palette"]["background"][i:i + 2], 16) for i in (1, 3, 5)]
    assert 1.05 / (fb._luminance(bg) + 0.05) >= 6
    pic.write_bytes(b"not a picture")
    assert fb.kit_for(object(), None) is base


def test_the_scene_draws_the_picture_and_takes_only_pictures():
    """آزمون: صحنهٔ Remotion عکس را پشتِ کارت می‌کشد و چیزی جز data:image نمی‌پذیرد."""
    stage = (REMOTION / "src" / "kit" / "Stage.tsx").read_text(encoding="utf-8")
    theme = (REMOTION / "src" / "kit" / "theme.ts").read_text(encoding="utf-8")
    assert "kit.backdrop_image" in stage and "<Img" in stage and "backdrop && !film ? lookFor(" in stage
    assert "startsWith('data:image/')" in theme
