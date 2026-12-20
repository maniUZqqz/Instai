"""آزمونِ کلاینتِ کتابخانهٔ حرکتِ NMarketing برای عروسک (instai/render/puppet/motionlib.py): تبدیل، کَش، کار بی‌شبکه، ثبت و قلابِ برنامه‌ریزِ نما.
یک لایهٔ HTTP ِ ساختگی جای NMarketing می‌نشیند — بی‌شبکه، بی‌GPU.

NMarketing motion-library client for the puppet (instai/render/puppet/motionlib.py): conversion, cache, offline fallback, registration and the
shot planner hook. A fake HTTP layer stands in for NMarketing - no network, no GPU."""
import io
import json
import urllib.error
from types import SimpleNamespace

import pytest

from instai.production import puppet as production_puppet
from instai.render.puppet import motionlib, motions


def payload(loopable=False, in_place=True, speed=0.0):
    """تابعِ کمکی: پاسخِ pose2d به شکلِ پاسخِ NMarketing (کی‌فریم‌های ۱۲ بر ثانیه، دستِ راستِ بالا و در حالِ تکان، بدنِ بالا-پایین‌رونده).

    A pose2d answer shaped like NMarketing's: 12 fps keyframes, the right arm raised and waving, a bobbing body."""
    kf = []
    for i in range(24):
        t = i / 12.0
        kf.append({"t": round(t, 4), "pose": {
            "arm_r": {"rot": -100.0 - 30.0 * (i % 4 < 2)},
            "body": {"rot": 0.0, "dy": 3.0 * (i % 6) / 5.0},
            "head": {"rot": 0.0},
            "leg_l": {"rot": 0.0, "dy": 0.0}}})
    return {"slug": "nm_wave_hello", "fps": 12.0, "duration": 2.0, "loopable": loopable, "keyframes": kf, "licence": "NM-Original", "attribution": "NM",
            "in_place": in_place, "root_speed_px": speed}


class FakeResp(io.BytesIO):
    """پاسخِ ساختگیِ urlopen(): خواندنی و قابلِ استفاده با with.

    urlopen() result: readable and a context manager."""

    def __enter__(self):
        """ورود به with: خودش را برمی‌گرداند."""
        return self

    def __exit__(self, *a):
        """خروج از with: می‌بندد."""
        self.close()


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    """پوشهٔ کَشِ جدا، بی‌نشتِ متغیرِ محیط، و پاک کردنِ ثبت‌های lib:* پس از هر آزمون.

    Isolated cache dir, no env leakage, and the lib:* registrations removed after every test."""
    monkeypatch.setenv("INSTAI_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(motionlib, "cache_dir", lambda: tmp_path)
    monkeypatch.delenv(motionlib.ENV_URL, raising=False)
    monkeypatch.delenv(motionlib.ENV_KEY, raising=False)
    base_before = set(motions.BASE_MOTIONS)
    yield
    for k in [k for k in motions.MOTIONS if k.startswith(motionlib.PREFIX)]:
        del motions.MOTIONS[k]
    motions.BASE_MOTIONS.intersection_update(base_before)


def serve(monkeypatch, body=None, error=None, seen=None):
    """urlopen را جایگزین می‌کند: body را به‌صورتِ JSON برمی‌گرداند یا error را می‌اندازد؛ درخواست‌ها در seen ثبت می‌شوند.

    Patch urlopen: returns `body` as JSON, or raises `error`; records the requests in `seen`."""
    def fake(req, timeout=None):
        """urlopen ِ ساختگی."""
        if seen is not None:
            seen.append((req.full_url, dict(req.header_items())))
        if error:
            raise error
        return FakeResp(json.dumps(body).encode("utf-8"))

    monkeypatch.setattr(motionlib.urllib.request, "urlopen", fake)


def test_to_motion_shape_and_values():
    """تبدیل: شکلِ حرکتِ عروسک، کی‌فریم‌های خطی، حذفِ قطعه/کانالِ بی‌حرکت، مجوز."""
    m = motionlib.to_motion(payload())
    assert set(m) >= {"duration", "loop", "tracks", "license"}
    assert m["loop"] is False and m["duration"] == pytest.approx(23 / 12.0, abs=1e-3)
    keys = m["tracks"]["arm_r"]["rot"]
    assert len(keys) == 24 and keys[0][2] == "linear" and keys[0][1] == -130.0
    assert "leg_l" not in m["tracks"] and "head" not in m["tracks"]           # parts that never move are dropped
    assert "rot" not in m["tracks"]["body"] and "dy" in m["tracks"]["body"]    # constant channels are dropped
    assert m["license"]["licence"] == "NM-Original"
    assert "root_speed" not in m


def test_loop_and_root_speed():
    """حلقه و سرعتِ ریشه (حرکتِ درجا نیست)؛ پارامترِ loop حلقه را خاموش می‌کند."""
    m = motionlib.to_motion(payload(loopable=True, in_place=False, speed=190.0))
    assert m["loop"] is True and m["duration"] == pytest.approx(2.0, abs=1e-3) and m["root_speed"] == 190.0
    assert motionlib.to_motion(payload(loopable=True), loop=False)["loop"] is False


@pytest.mark.parametrize("bad", [None, {}, {"keyframes": []}, {"keyframes": "x"}, "nope"])
def test_malformed_payload_raises(bad):
    """پاسخِ خراب ⇒ LibraryError."""
    with pytest.raises(motionlib.LibraryError):
        motionlib.to_motion(bad)


def test_fetch_builds_url_and_sends_key(monkeypatch):
    """نشانیِ درخواست و سرآیندِ X-Api-Key درست ساخته می‌شوند."""
    monkeypatch.setenv(motionlib.ENV_URL, "http://nm.local:8040/")
    monkeypatch.setenv(motionlib.ENV_KEY, "up_live_test")
    seen = []
    serve(monkeypatch, payload(), seen=seen)
    out = motionlib.fetch_pose2d("nm_wave_hello", yaw=10, fps=12)
    assert out["slug"] == "nm_wave_hello"
    url, headers = seen[0]
    assert url == "http://nm.local:8040/api/v1/motionlib/clips/nm_wave_hello/pose2d/?yaw=10&fps=12"
    assert headers["X-api-key"] == "up_live_test"


def test_fetch_errors_become_library_errors(monkeypatch):
    """خطای شبکه، شناسهٔ بد و نبودِ نشانی همه LibraryError می‌شوند."""
    monkeypatch.setenv(motionlib.ENV_URL, "http://nm.local")
    serve(monkeypatch, error=urllib.error.URLError("down"))
    with pytest.raises(motionlib.LibraryError):
        motionlib.fetch_pose2d("nm_wave_hello")
    for bad in ("../etc/passwd", "", "UPPER", "a b"):
        with pytest.raises(motionlib.LibraryError):
            motionlib.fetch_pose2d(bad)
    monkeypatch.delenv(motionlib.ENV_URL)
    with pytest.raises(motionlib.LibraryError):
        motionlib.fetch_pose2d("nm_wave_hello")


def test_register_caches_on_disk_and_works_offline(monkeypatch, tmp_path):
    """ثبت کَشِ روی دیسک می‌نویسد و بعد بی‌شبکه هم کار می‌کند."""
    monkeypatch.setenv(motionlib.ENV_URL, "http://nm.local")
    serve(monkeypatch, payload())
    assert motionlib.register("nm_wave_hello") == "lib:nm_wave_hello"
    assert (tmp_path / "nm_wave_hello.pose2d.json").exists()
    del motions.MOTIONS["lib:nm_wave_hello"]
    serve(monkeypatch, error=urllib.error.URLError("offline"))      # the cache is enough
    assert motionlib.register("nm_wave_hello") == "lib:nm_wave_hello"
    assert motions.MOTIONS["lib:nm_wave_hello"]["tracks"]["arm_r"]


def test_registered_motion_plays_in_timeline(monkeypatch):
    """حرکتِ ثبت‌شده در Timeline پخش می‌شود (دست بالا و در حالِ حرکت)."""
    monkeypatch.setenv(motionlib.ENV_URL, "http://nm.local")
    serve(monkeypatch, payload())
    name = motionlib.register("nm_wave_hello")
    tl = motions.Timeline.from_spec(3.0, [{"layer": "overlay", "clips": [{"motion": name, "start": 0.0, "end": 2.0, "blend": 0.0}]}])
    a, b = tl.pose(0.0)["arm_r"][2], tl.pose(0.2)["arm_r"][2]
    assert a < -90 and b < -90                                        # the arm is raised (clockwise-negative = forward/up)
    assert any(abs(tl.pose(t / 10)["arm_r"][2] - a) > 5 for t in range(1, 20))    # and it moves


def test_motion_for_falls_back_to_builtin(monkeypatch):
    """خاموش، در دسترس‌نبودن یا حرکتِ بی‌جایگزین ⇒ همان حرکتِ داخلی؛ در دسترس ⇒ lib:."""
    assert motionlib.motion_for("wave") == "wave"                      # disabled
    monkeypatch.setenv(motionlib.ENV_URL, "http://nm.local")
    serve(monkeypatch, error=urllib.error.URLError("down"))
    assert motionlib.motion_for("wave") == "wave"                      # enabled but unreachable
    assert motionlib.motion_for("no_such_motion") == "no_such_motion"
    serve(monkeypatch, payload())
    assert motionlib.motion_for("wave") == "lib:nm_wave_hello"


def test_base_replacement_is_a_base_motion(monkeypatch):
    """جایگزینِ حرکتِ پایه (idle/walk/sit) خودش هم «پایه» ثبت می‌شود تا فهرستِ حرکت‌ها و استودیو آن را پایه ببینند."""
    monkeypatch.setenv(motionlib.ENV_URL, "http://nm.local")
    serve(monkeypatch, payload(loopable=True))
    name = motionlib.motion_for("idle")
    assert name == "lib:nm_idle_neutral" and name in motions.BASE_MOTIONS
    assert motionlib.motion_for("wave") not in motions.BASE_MOTIONS


def test_plan_motion_uses_library_when_available(monkeypatch):
    """برنامه‌ریزِ نما با کتابخانهٔ در دسترس حرکت‌های طبیعی را برمی‌دارد و کلِ برنامه قابلِ رندر است."""
    shot = SimpleNamespace(description="She waves hello and then points at the board", image_prompt="")
    monkeypatch.setenv(motionlib.ENV_URL, "http://nm.local")
    serve(monkeypatch, payload())
    spec = production_puppet.plan_motion(shot, 6.0, (0.5, 4.0))
    names = {c["motion"] for layer in spec for c in layer["clips"]}
    assert "lib:nm_wave_hello" in names and "lib:nm_point_forward" in names
    assert all(n in motions.MOTIONS for n in names)
    assert motions.Timeline.from_spec(6.0, spec).pose(1.0)                # the whole plan is renderable
    assert {a["motion"] for a in motionlib.attributions()} >= {"lib:nm_wave_hello"}


def test_plan_motion_unchanged_without_library():
    """بی‌کتابخانه همان رفتارِ قدیم (idle، talk، wave)."""
    shot = SimpleNamespace(description="He waves hello", image_prompt="")
    spec = production_puppet.plan_motion(shot, 4.0, (0.2, 3.0))
    names = {c["motion"] for layer in spec for c in layer["clips"]}
    assert names == {"idle", "talk", "wave"}
