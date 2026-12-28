"""آزمونِ پستِ چندعکسی (publishing/carousel.py): برگ‌های پیشنهادی همهٔ حرفِ قسمت را دارند، ویرایش می‌ماند، برگ‌ها با فارسیِ درست کشیده و به‌ترتیب دانلود می‌شوند.

The carousel post: the suggested cards carry the whole narration, edits are kept, the cards are drawn and downloaded in order."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from instai.assets import storage
from instai.assets.models import Asset
from instai.core.errors import DomainError
from instai.publishing import carousel
from instai.publishing.models import Carousel, PublishTarget
from tests.conftest import finish

pytestmark = [pytest.mark.django_db(transaction=True)]


def _photo(shot, color=(200, 120, 60)):
    """یک عکسِ واقعی (با طرح، نه یک‌دست) برای نما ثبت می‌کند."""
    from django.conf import settings

    p = Path(settings.MEDIA_ROOT) / f"tmp-{shot.pk}-{color[0]}.png"
    p.parent.mkdir(parents=True, exist_ok=True)
    img = Image.effect_mandelbrot((720, 1280), (-2, -1.5, 1, 1.5), 40).convert("RGB")
    Image.blend(img, Image.new("RGB", img.size, color), 0.5).save(p)
    return storage.register(p, f"episodes/{shot.scene.episode_id}/kf-{shot.pk}-{color[0]}.png", kind="image", role="keyframe", episode=shot.scene.episode, shot=shot)


@pytest.fixture
def ep():
    """قسمتِ سه‌نمایی با روایت؛ عکس ندارد."""
    from instai.pages.models import ContentPage
    from instai.story.models import Episode, Scene, Series, Shot

    page = ContentPage.objects.create(name="باغِ من", languages=["fa"])
    PublishTarget.objects.create(page=page, platform="instagram", handle="baghe_man")
    e = Episode.objects.create(series=Series.objects.create(page=page, title="آبیاری"), number=3, title="چرا گیاه با آبِ زیاد می‌میرد؟")
    sc = Scene.objects.create(episode=e, index=1, title="الف")
    for i, t in enumerate(("ریشه هم نفس می‌کشد.", "", "زیرگلدانی را خالی کن."), 1):
        Shot.objects.create(scene=sc, index=i, narration=t, duration_sec=4)
    return e


def test_the_suggested_cards_say_what_the_episode_says(ep):
    """جلد = عنوان، یک برگ برای هر نمای روایت‌دار (نمای بی‌حرف برگ ندارد) و برگِ آخر؛ بی عکس ⇒ «فقط متن»."""
    spec = carousel.default_spec(ep)
    assert [s["kind"] for s in spec["slides"]] == ["cover", "body", "body", "end"]
    assert [s["text"] for s in spec["slides"][:3]] == [ep.title, "ریشه هم نفس می‌کشد.", "زیرگلدانی را خالی کن."]
    assert spec["look"] == "text"


def test_the_cover_and_the_next_card_have_different_pictures(ep):
    """با دو عکس، جلد عکسِ نمای آخر را می‌گیرد تا پشتِ‌سرِهم یک عکس دیده نشود."""
    from instai.story import services

    shots = services.all_shots(ep)
    _photo(shots[0])
    _photo(shots[2])
    spec = carousel.default_spec(ep)
    assert spec["look"] == "photo" and [s["shot"] for s in spec["slides"]] == [shots[2].pk, shots[0].pk, shots[2].pk, None]


def test_a_long_episode_is_merged_not_cut(ep):
    """۲۰ نما در ۱۰ برگ: نماهای همسایه با هم می‌روند، حرفِ هر نما در یک برگ هست و هیچ جمله‌ای وسطش بریده نمی‌شود."""
    from instai.story.models import Shot

    sc = ep.scenes.first()
    for i in range(4, 21):
        Shot.objects.create(scene=sc, index=i, narration=f"نکتهٔ شمارهٔ {i} این است.", duration_sec=3)
    slides = carousel.default_slides(ep)
    assert len(slides) == carousel.MAX_SLIDES
    text = " ".join(s["text"] for s in slides)
    assert all(f"نکتهٔ شمارهٔ {i} این است." in text for i in range(4, 21))


def test_a_sentence_is_never_cut_in_the_middle():
    """متنِ بلند تا آخرین جملهٔ کاملی که جا می‌شود می‌آید؛ جملهٔ اولِ خیلی بلند کامل می‌ماند."""
    assert carousel.fit_text("یک دو سه. چهار پنج شش. هفت هشت نه.", 24) == "یک دو سه. چهار پنج شش."
    long = "کلمه " * 60 + "پایان."
    assert carousel.fit_text(long, 100).endswith("پایان.")


@pytest.mark.parametrize("slides, word", [([{"text": "الف"}], "برگ داشته باشد"), ([{"text": "الف"}, {"text": "  "}], "متن ندارد"), ([{"text": "الف"}, {"text": "ب" * 500}], "بلند"),
                                          ([{"text": "الف"}] * 11, "برگ داشته باشد")])
def test_a_wrong_plan_is_refused_in_plain_words(ep, slides, word):
    """طرحِ ناجور با یک جملهٔ روشن رد می‌شود."""
    with pytest.raises(DomainError) as e:
        carousel.clean_spec(ep, {"slides": slides})
    assert word in str(e.value.message if hasattr(e.value, "message") else e.value)


def test_a_picture_of_another_episode_is_never_used(ep):
    """نمای قسمتِ دیگر پذیرفته نمی‌شود."""
    from instai.story.models import Episode, Scene, Shot

    other = Shot.objects.create(scene=Scene.objects.create(episode=Episode.objects.create(series=ep.series, number=9, title="دیگر"), index=1), index=1)
    spec = carousel.clean_spec(ep, {"slides": [{"text": "الف", "shot": other.pk}, {"text": "ب"}]})
    assert spec["slides"][0]["shot"] is None


@pytest.mark.parametrize("size", list(carousel.SIZES))
@pytest.mark.parametrize("look", carousel.LOOKS)
def test_every_card_is_readable(size, look):
    """در هر اندازه و هر نما، برگ همان اندازه است و متن واقعاً روی آن دیده می‌شود (برگِ با متن با برگِ متنِ دیگر فرق دارد)."""
    colors = carousel.pal.from_theme(["#f7f3e8", "#1f6f54", "#e9c46a", "#f4a261", "#264653", "#fff7e6"])
    pic = Image.effect_mandelbrot((720, 1280), (-2, -1.5, 1, 1.5), 40).convert("RGB") if look == "photo" else None
    for kind in carousel.KINDS:
        a, b = (carousel.draw_slide({"kind": kind, "text": t}, 2, 5, size=carousel.SIZES[size], look=look, colors=colors, picture=pic, handle="@x", series="سری")
                for t in ("ریشه هم نفس می‌کشد.", "انگشتت را دو بند در خاک فرو کن. " * 6))
        assert a.size == carousel.SIZES[size] and a.mode == "RGB" and a.tobytes() != b.tobytes()


def test_make_edit_and_download(api, worker, ep):
    """پیشنهاد ⇐ ویرایش ⇐ ساخت ⇐ دانلود؛ عوض شدنِ متن یا عکس برگ‌ها را «کهنه» می‌کند و برگِ کهنه به بستهٔ انتشار نمی‌رود."""
    from instai.story import services

    shots = services.all_shots(ep)
    _photo(shots[0])
    url = f"/api/episodes/{ep.pk}/carousel"
    st = api.get(url).json()
    assert st["saved"] is False and st["made"] == [] and Carousel.objects.count() == 0          # نگاه کردن چیزی نمی‌سازد
    assert api.get(url + ".zip").status_code == 404
    spec = {**st["spec"], "look": "photo"}
    spec["slides"][1]["text"] = "ریشه هوا می‌خواهد."
    job = finish(api, worker, api.post(url, {"spec": spec}, format="json"))
    assert job["result"]["slides"] == 4 and job["result"]["without_picture"] == [3]                # نمای سوم عکس ندارد و متنی کشیده می‌شود
    st = api.get(url).json()
    assert st["fresh"] and len(st["made"]) == 4 and st["spec"]["slides"][1]["text"] == "ریشه هوا می‌خواهد."

    z = zipfile.ZipFile(io.BytesIO(api.get(url + ".zip").content))
    assert z.namelist() == ["01.jpg", "02.jpg", "03.jpg", "04.jpg", "texts.txt"]
    assert Image.open(io.BytesIO(z.read("02.jpg"))).size == (1080, 1350)
    assert "ریشه هوا می‌خواهد." in z.read("texts.txt").decode("utf-8")
    assert [n for n, _ in carousel.entries(ep)] == [f"carousel/{i:02d}.jpg" for i in range(1, 5)]

    _photo(shots[0], (20, 90, 200))
    assert not api.get(url).json()["fresh"] and carousel.entries(ep) == []
    st = api.put(url, {"reset": True}, format="json").json()
    assert st["spec"]["slides"][1]["text"] == "ریشه هم نفس می‌کشد." and len(st["made"]) == 4       # برگ‌های قبلی تا ساختِ دوباره می‌مانند


def test_a_lost_file_hides_the_whole_post(ep):
    """اگر فایلِ یک برگ نیست، پستِ ناقص نشان داده نمی‌شود."""
    carousel.save_spec(ep, carousel.default_spec(ep))
    carousel.render(ep)
    row = carousel.get(ep)
    assert len(carousel.made(row)) == 4
    storage.storage.path_for(Asset.objects.get(pk=row.slides[2]).path).unlink()
    assert carousel.made(row) == [] and not carousel.fresh(ep, row)
