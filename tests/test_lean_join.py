"""مونتاژِ آخر روی سرورِ کوچکِ سایت: همان کیفیت با حافظهٔ کمتر (`assemble._lean_encoder`)، و روی رایانهٔ خودِ مالک هیچ تغییری."""
import pytest

from instai.render import assemble


def test_the_small_server_gets_a_one_thread_encoder_with_a_short_look_ahead():
    """فیلمِ آخر: یک رشته و نگاهِ کوتاه، و crf پایین‌تر تا کیفیت پایین نیاید؛ پیش‌نمایش تنظیمِ سبکِ خودش را نگه می‌دارد."""
    final = assemble._lean_encoder(assemble.RenderOptions(mode="final", crf=20))
    assert final[final.index("-threads") + 1] == "1" and int(final[final.index("-crf") + 1]) == 17
    assert "rc-lookahead=8" in final[final.index("-x264-params") + 1]
    assert assemble._lean_encoder(assemble.RenderOptions(mode="preview", crf=30)) == ["-threads", "1"]


@pytest.mark.parametrize("light", [True, False])
def test_only_the_small_server_uses_it(light, settings, monkeypatch, tmp_path):
    """دستورِ ffmpeg ِ مونتاژِ آخر: روی سرورِ کوچک گزینه‌های کم‌حافظه بعد از گزینه‌های معمول می‌آیند (آخری برنده است)؛ جای دیگر اصلاً نیستند."""
    settings.LIGHT_MODE = light
    seen = []
    monkeypatch.setattr(assemble.ffmpeg, "run", lambda args, **kw: seen.append([str(a) for a in args]))
    shots = [assemble.ShotSpec(key=str(n), duration=2.0) for n in range(2)]
    assemble.assemble(shots, [tmp_path / f"{n}.mp4" for n in range(2)], assemble.RenderOptions(mode="final"), tmp_path / "out.mp4", tmp_path / "work")
    last = seen[-1]
    assert last.count("-crf") == (2 if light else 1)
    assert ("-filter_threads" in last) is light
