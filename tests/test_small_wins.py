"""آزمونِ کارهای کوچکِ ۰٫۳۷: موسیقیِ خودِ کاربر، واضح‌سازیِ کلیپ، ویکی‌پدیای پیش‌فرض، جدول و تاریخچهٔ داستانِ انتخابی.

Small wins of 0.37: the user's own music, the finishing pass of generated clips, Wikipedia as the default source, the schedule and history routes."""
import base64
import subprocess

import pytest

from instai.core import runtime, settings_store
from instai.production import mixing, pipeline
from instai.render import assemble as asm
from instai.render import enhance, ffmpeg

pytestmark = pytest.mark.django_db

has_ffmpeg = pytest.mark.skipif(not runtime.ffmpeg_info().get("ffmpeg"), reason="ffmpeg is not installed")


@pytest.fixture
def episode():
    """یک قسمتِ خالی روی یک صفحهٔ تازه."""
    from instai.pages.models import ContentPage
    from instai.story.models import Episode, Series

    page = ContentPage.objects.create(name="آزمون")
    series = Series.objects.create(page=page, title="سری")
    return Episode.objects.create(series=series, number=1, title="یک")


def tone(path, seconds=3):
    """یک بوقِ کوتاه در قالبِ پسوندِ `path` می‌سازد."""
    subprocess.run([runtime.ffmpeg_info()["ffmpeg"], "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=330:duration={seconds}", str(path)], check=True)
    return base64.b64encode(path.read_bytes()).decode()


@has_ffmpeg
def test_own_music_becomes_a_ready_track(api, episode, tmp_path):
    """فایلِ کاربر ترکِ آماده می‌شود، جای موسیقیِ قبلی می‌نشیند و فضاسازی دست نمی‌خورد."""
    episode.mix_tracks.create(kind="music", label="قبلی", prompt="calm")
    episode.mix_tracks.create(kind="ambience", label="باد", prompt="wind")
    r = api.post(f"/api/episodes/{episode.pk}/mix/upload", {"data": tone(tmp_path / "a.mp3"), "filename": "آهنگِ من.mp3"}, format="json")
    assert r.status_code == 201, r.content
    row = r.json()
    assert (row["kind"], row["status"], row["label"], row["duck"]) == ("music", "ready", "آهنگِ من", True)
    assert sorted(t.kind for t in episode.mix_tracks.all()) == ["ambience", "music"]
    assert episode.mix_tracks.get(kind="music").asset.provenance["licence"] == "owner"


@has_ffmpeg
def test_own_music_can_sit_beside_the_old_one(api, episode, tmp_path):
    """replace=False ⇒ هر دو موسیقی می‌مانند."""
    episode.mix_tracks.create(kind="music", label="قبلی", prompt="calm")
    api.post(f"/api/episodes/{episode.pk}/mix/upload", {"data": tone(tmp_path / "a.wav"), "filename": "a.wav", "replace": False}, format="json")
    assert episode.mix_tracks.filter(kind="music").count() == 2


@pytest.mark.parametrize("body", [{"data": "", "filename": "a.mp3"}, {"data": base64.b64encode(b"not a sound").decode(), "filename": "a.mp3"},
                                  {"data": base64.b64encode(b"MZ").decode(), "filename": "a.exe"}])
def test_bad_audio_is_refused_and_nothing_is_lost(api, episode, body):
    """فایلِ خالی، خراب یا نوعِ دیگر ⇒ ۴۰۰ و موسیقیِ قبلی سرِ جایش است."""
    episode.mix_tracks.create(kind="music", label="قبلی", prompt="calm")
    assert api.post(f"/api/episodes/{episode.pk}/mix/upload", body, format="json").status_code == 400
    assert episode.mix_tracks.get().label == "قبلی"


def test_finishing_chain_only_for_small_clips():
    """کلیپِ Wan زنجیرهٔ کامل می‌گیرد؛ کلیپِ هم‌اندازهٔ خروجی هیچ؛ سبکِ کم‌فریم فریمِ میانی نمی‌گیرد."""
    small = {"width": 480, "height": 832, "fps": 16.0}
    full = enhance.chain(small, 1080, 1920, 30)
    assert "minterpolate=fps=30" in full and "flags=lanczos" in full and full.endswith(enhance.SHARPEN)
    assert "minterpolate" not in enhance.chain(small, 1080, 1920, 30, smooth=False)
    assert enhance.chain({"width": 1080, "height": 1920, "fps": 30}, 1080, 1920, 30) == ""
    assert enhance.chain({}, 1080, 1920, 30) == ""


@has_ffmpeg
def test_finished_clip_keeps_size_length_and_rate(tmp_path, monkeypatch):
    """خروجیِ واقعیِ ffmpeg: اندازه، مدت و نرخِ درست؛ زنجیرهٔ خراب ⇒ همان کلیپِ ساده و بی خطا."""
    src = tmp_path / "s.mp4"
    subprocess.run([runtime.ffmpeg_info()["ffmpeg"], "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=96x160:rate=16:duration=1", "-pix_fmt", "yuv420p", str(src)], check=True)
    spec = asm.ShotSpec(key="1", duration=1.5, video=str(src))
    opts = asm.RenderOptions(width=180, height=320, fps=30, mode="final")
    assert "cas=" in asm.finishing(spec, opts)
    for n, chain in enumerate((None, "nosuchfilter=1")):
        if chain:
            monkeypatch.setattr(asm, "finishing", lambda *a: chain)
        out = asm.render_shot_clip(spec, opts, tmp_path / f"o{n}.mp4")
        info = ffmpeg.probe(out)
        assert (info["width"], info["height"], round(info["fps"])) == (180, 320, 30) and abs(info["duration"] - 1.5) < 0.1
    assert asm.RenderOptions.for_mode("preview").mode == "preview"


def test_preview_is_never_finished(tmp_path):
    """پیش‌نمایش باید تند بماند."""
    f = tmp_path / "v.mp4"
    f.write_bytes(b"x")
    assert asm.finishing(asm.ShotSpec(key="1", duration=1, video=str(f)), asm.RenderOptions.for_mode("preview")) == ""


def test_low_frame_styles_are_left_alone(episode, monkeypatch):
    """سبکِ ۱۲ فریمی نرم نمی‌شود؛ ۲۴ فریمی می‌شود؛ صفحهٔ بی سبک هم."""
    for feel, want in ((12, False), (24, True), (None, True)):
        monkeypatch.setattr(pipeline.style_library, "get_style", lambda key, feel=feel: {"fps_feel": feel} if feel else None)
        assert pipeline.smooth_motion(episode) is want


def test_wikipedia_is_the_default_source():
    """پیش‌فرضِ برنامه ویکی‌پدیاست (در آزمون‌ها متغیرِ محیطی fake است و به شبکه نمی‌رود)."""
    assert settings_store.DEFAULTS["research_fetch"][1] == "wikipedia"
    assert mixing.OWN_MAX > 10_000_000


def test_choice_story_history_and_schedule(api):
    """راه‌هایی که صفحه تازه از آن‌ها استفاده می‌کند: جدولِ ارسال با روزِ شروعِ دلخواه، نسخه‌ها، برگرداندن."""
    from instai.pages.models import ContentPage

    page = ContentPage.objects.create(name="آزمون")
    s = api.post(f"/api/pages/{page.pk}/choice-stories", {"template": "prison_escape"}, format="json").json()
    posts = api.get(f"/api/choice-stories/{s['id']}/schedule?start=2026-12-30").json()["posts"]
    assert posts[0]["local"].startswith("2026-12-30") and [p["number"] for p in posts] == sorted(p["number"] for p in posts)
    node = s["graph"]["nodes"][0]
    api.post(f"/api/choice-stories/{s['id']}/ops", {"op": "update_node", "id": node["id"], "fields": {"title": "عوض شد"}}, format="json")
    kept = api.get(f"/api/choice-stories/{s['id']}/versions").json()
    assert kept and kept[0]["posts"] == len(s["graph"]["nodes"])
    back = api.post(f"/api/choice-stories/{s['id']}/restore", {"number": kept[0]["number"]}, format="json").json()
    assert next(n for n in back["graph"]["nodes"] if n["id"] == node["id"])["title"] == node["title"]
