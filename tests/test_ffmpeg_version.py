"""گزینه‌های ffmpeg با نسخهٔ واقعی: نسخه‌های کهنه، تازه و ساختِ روزانه.

The ffmpeg options follow the installed version."""
import pytest

from instai.core import runtime
from instai.render import ffmpeg


@pytest.mark.parametrize("text,want", [("4.4.2-0ubuntu0.22.04.1", (4, 4)), ("n8.1.3-18-g46d899d7a0-20261018", (8, 1)), ("7.1-essentials_build-www.gyan.dev", (7, 1)),
                                       ("9.0.1-full_build-www.gyan.dev", (9, 0)), ("N-127650-geceaa54a38-20261018", (99, 0)), (None, (0, 0)), ("weird", (0, 0))])
def test_the_version_is_read(monkeypatch, text, want):
    """آزمون: همهٔ شکل‌هایی که روی سرور، سیستمِ پردازش و رایانهٔ مشتری دیده‌ایم."""
    monkeypatch.setattr(runtime, "ffmpeg_info", lambda: {"ffmpeg": "x", "ffprobe": None, "version": text, "features": {}})
    assert ffmpeg.version() == want


def test_option_names_follow_the_version(monkeypatch, tmp_path):
    """آزمون: نسخهٔ ۴ نامِ کهنه را می‌گیرد، ۵٫۱ به بعد `-fps_mode` و ۷ به بعد `-/filter_complex`."""
    seen = {}
    for text in ("4.4.2", "5.0.1", "5.1", "n8.1.3-18-g4", "9.0.1", "N-127650-g"):
        monkeypatch.setattr(runtime, "ffmpeg_info", lambda t=text: {"ffmpeg": "x", "ffprobe": None, "version": t, "features": {}})
        seen[text] = (ffmpeg.fps_mode_args()[0], ffmpeg.filter_complex_args(tmp_path / "f")[0])
    old = "-filter_complex_script"
    assert seen == {"4.4.2": ("-vsync", old), "5.0.1": ("-vsync", old), "5.1": ("-fps_mode", old), "n8.1.3-18-g4": ("-fps_mode", "-/filter_complex"),
                    "9.0.1": ("-fps_mode", "-/filter_complex"), "N-127650-g": ("-fps_mode", "-/filter_complex")}


def test_the_installed_ffmpeg_takes_the_options(tmp_path, ffmpeg_available):
    """آزمون: ffmpeg ِ همین رایانه واقعاً با این گزینه یک قاب بیرون می‌دهد."""
    ffmpeg.run(["-f", "lavfi", "-i", "testsrc=d=1:s=64x64", "-vf", "select=eq(n\\,3)", *ffmpeg.fps_mode_args(), "-frames:v", "1", str(tmp_path / "f.png")])
    assert (tmp_path / "f.png").exists()
