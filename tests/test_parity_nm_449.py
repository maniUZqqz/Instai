"""هم‌ارزِ نسخهٔ ۴٫۴۹ ِ NMarketing: قولِ عنوان، پوششِ آدم‌ها، سقفِ حجمِ ویدیو و ارسالِ پس‌زمینه.

Counterparts of NMarketing 4.49 (the sister code base); each test fails without its change.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from instai.agents import roles
from instai.agents.promise import promised_points
from instai.providers.base import LLMResult
from instai.styles.modest import modest_negative, modest_people

# وارد کردنِ عاملِ سیستمِ پردازش، INSTAI_WORKER_MODE را در محیطِ همین پروسه روشن می‌کند (آن رایانه دیتابیس ندارد). در آزمون
# همان لحظه پسش می‌گیریم، وگرنه بقیهٔ آزمون‌های همین اجرا «بی‌دیتابیس» می‌شوند و بی‌دلیل رد می‌شوند.
# Importing the agent turns worker mode on for this whole process; undo it at once so the other tests keep their database.
_worker_mode = os.environ.get("INSTAI_WORKER_MODE")
from instai.remote import agent as remote_agent  # noqa: E402

if _worker_mode is None:
    os.environ.pop("INSTAI_WORKER_MODE", None)

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- the promise of the title
def test_the_promise_is_read_in_persian_and_english():
    """«سه عادت»، «۵ نکته» و «three habits» عدد می‌دهند؛ متنِ بی‌قول صفر."""
    assert promised_points("سه عادتِ کوچک برای تمرین") == 3
    assert promised_points("۵ نکتهٔ خواب") == 5
    assert promised_points("Three habits of strong people") == 3
    assert promised_points("داستانِ یک قهرمان") == 0


class Writer:
    """مدلِ ساختگی: بارِ اول نکته‌ها را نمی‌گوید و بارِ دوم می‌گوید. / Names the items only when asked again."""

    name, model = "fake", "fake"

    def __init__(self, stubborn: bool = False):
        """stubborn = هیچ‌وقت نکته‌ها را نمی‌گوید."""
        self.calls, self.stubborn = [], stubborn

    def generate(self, messages, **kw):
        """جوابِ فیلم‌نامه؛ پیام‌ها برای آزمون نگه داشته می‌شوند."""
        self.calls.append(list(messages))
        points = [] if self.stubborn or len(self.calls) == 1 else ["خوابِ کافی", "آبِ کافی", "یادداشتِ وزنه"]
        blocks = [{"speaker": "راوی", "text": "هر روز سرِ ساعت بخواب و هشت ساعت استراحتِ کامل به بدن بده تا قوی‌تر برگردی"} for _ in range(4)]
        return LLMResult(text=json.dumps({"title": "سه عادت", "hook": "سه عادتِ ساده", "blocks": blocks, "cta": "ذخیره کن", "points": points}, ensure_ascii=False),
                         provider="fake", model="fake")


def test_a_script_that_promises_three_habits_must_name_them():
    """قول در دستورِ مدل می‌آید و جوابِ بی‌نکته یک بارِ دیگر پرسیده می‌شود."""
    w = Writer()
    res = roles.scriptwriter({"episode": {"title": "سه عادتِ کوچک"}, "language": "fa", "duration_sec": 30}, provider=w)
    assert "PROMISES 3 items" in w.calls[0][0]["content"]
    assert len(w.calls) == 2 and len(res.data["points"]) == 3


def test_a_small_model_that_never_names_them_does_not_lose_the_episode():
    """مدلِ ضعیف: فقط یک بار دوباره پرسیده می‌شود، بعد همان فیلم‌نامه پذیرفته می‌شود."""
    w = Writer(stubborn=True)
    res = roles.scriptwriter({"episode": {"title": "سه عادتِ کوچک"}, "language": "fa", "duration_sec": 30}, provider=w)
    assert len(w.calls) == 2 and res.data["blocks"]


def test_a_script_without_a_promise_is_written_once():
    """بی‌قول: نه قاعدهٔ اضافه، نه پرسشِ دوباره."""
    w = Writer(stubborn=True)
    roles.scriptwriter({"episode": {"title": "داستانِ یک قهرمان"}, "language": "fa", "duration_sec": 30}, provider=w)
    assert len(w.calls) == 1 and "PROMISES" not in w.calls[0][0]["content"]


# ---------------------------------------------------------------- dressed people
def test_people_are_dressed_and_things_are_left_alone(monkeypatch):
    """آدم ⇒ لباسِ کامل و بی‌واژهٔ برهنگی؛ منظره و کالا بی‌تغییر؛ متغیرِ محیطی خاموشش می‌کند."""
    out = modest_people("a shirtless athlete lifting a barbell, dramatic light")
    assert "shirtless" not in out and "fully clothed" in out
    assert modest_people("a mountain at sunrise, no people") == "a mountain at sunrise, no people"
    assert modest_people(out) == out
    assert modest_negative("blurry").startswith("blurry, shirtless") and modest_negative(modest_negative("")) == modest_negative("")
    monkeypatch.setenv("INSTAI_MODEST_PEOPLE", "0")
    assert modest_people("a shirtless athlete") == "a shirtless athlete" and modest_negative("blurry") == "blurry"


def test_every_picture_and_clip_request_uses_the_rule():
    """کیفریم، کلیپ و برگهٔ شخصیت هر سه از همین قاعده رد می‌شوند."""
    pipe = (ROOT / "instai/production/pipeline.py").read_text(encoding="utf-8")
    assert pipe.count("modest_people(") == 3 and pipe.count("modest_negative(") == 3          # کی‌فریم، کلیپِ Wan، مجریِ حرف‌زن
    assert "modest_people(prompt)" in (ROOT / "instai/identity/jobs.py").read_text(encoding="utf-8")


# ---------------------------------------------------------------- the size of a video
def test_the_bitrate_limit_follows_the_picture_size():
    """ریلزِ کامل حدودِ ۷ مگابیت؛ کوچک ۲٫۵؛ عددِ خودِ کار جایگزین می‌شود؛ صفر = بی‌سقف."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed here")
    text = (ROOT / "remotion/render.mjs").read_text(encoding="utf-8")
    fn = re.search(r"/\* BITRATE-CAP-BEGIN \*/(.*?)/\* BITRATE-CAP-END \*/", text, re.S).group(1)
    script = fn + "\nconsole.log(JSON.stringify([bitrateCap(1080,1920,30), bitrateCap(270,480,30), bitrateCap(1080,1920,30,4000), bitrateCap(1080,1920,30,0)]))"
    reel, small, own, off = json.loads(subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=60, check=True).stdout)
    assert 6500 <= int(reel["encodingMaxRate"][:-1]) <= 8000
    assert small["encodingMaxRate"] == "2500k" and own["encodingMaxRate"] == "4000k" and off == {}
    assert "...bitrateCap(" in text


# ---------------------------------------------------------------- sending in the background
class SlowServer:
    """رایانهٔ اصلیِ ساختگی: گرفتنِ فایل تا `gate` باز نشود طول می‌کشد. / Takes a file only after the gate opens."""

    base = "http://unit"

    def __init__(self):
        """بی‌فایل و با دروازهٔ بسته."""
        self.gate, self.log = threading.Event(), []

    def call(self, method, path, **kw):
        """یک درخواست را یادداشت می‌کند؛ PUT صبر می‌کند."""
        if method == "PUT":
            self.gate.wait(20)
        self.log.append((method, path.split("/tasks/")[-1], (kw.get("json_body") or {}).get("ok")))
        return SimpleNamespace(status_code=200, text="", json=lambda: {})


def run_two(monkeypatch, tmp_path, size: int):
    """دو کار پشتِ سرِ هم؛ خروجیِ اولی `size` بایت است. خروجی: (سرور، عامل، ترتیبِ اجرا)."""
    from instai.gpu import arbiter, executors
    order = []

    def fake_run(kind, payload, io):
        """اجرای ساختگی: یک فایل می‌نویسد."""
        order.append(payload["n"])
        (io.out_dir / "v.mp4").write_bytes(b"x" * (size if payload["n"] == 1 else 10))
        return {}

    monkeypatch.setattr(executors, "run", fake_run)
    monkeypatch.setattr(arbiter.ARBITER, "hold", lambda *a, **k: __import__("contextlib").nullcontext())
    srv = SlowServer()
    ag = remote_agent.Agent(srv, tmp_path, "unit")
    monkeypatch.setattr(ag, "download_inputs", lambda task, d: d.mkdir(parents=True, exist_ok=True))
    return srv, ag, order


def test_a_big_result_travels_in_the_background(monkeypatch, tmp_path):
    """خروجیِ بزرگ: کارِ دوم پیش از رسیدنِ فایلِ اول اجرا می‌شود و هر دو سرانجام تحویل می‌شوند."""
    srv, ag, order = run_two(monkeypatch, tmp_path, int(remote_agent.SEND_LATER_MB * 1e6) + 1000)
    ag.execute({"id": 1, "kind": "remotion.render", "payload": {"n": 1}})        # returns at once, the file is still travelling
    assert not any(m == "PUT" for m, _, _ in srv.log) and ag.done == 0
    threading.Timer(0.3, srv.gate.set).start()
    ag.execute({"id": 2, "kind": "remotion.render", "payload": {"n": 2}})
    end = time.time() + 15
    while ag.done < 2 and time.time() < end:
        time.sleep(0.05)
    assert order == [1, 2] and ag.done == 2
    assert ("POST", "1/finish", True) in srv.log and ("POST", "2/finish", True) in srv.log
    assert not (tmp_path / "work" / "1").exists()


def test_a_small_result_is_sent_right_away(monkeypatch, tmp_path):
    """خروجیِ کوچک مثلِ قبل: execute تا تحویل صبر می‌کند."""
    srv, ag, _ = run_two(monkeypatch, tmp_path, 100)
    srv.gate.set()
    ag.execute({"id": 1, "kind": "remotion.render", "payload": {"n": 1}})
    assert ag.done == 1 and ("POST", "1/finish", True) in srv.log


def test_a_described_body_does_not_undress_the_athlete():
    """وصفِ عضله و عرق لباس را از تنِ ورزشکار درنمی‌آورد. / Words about skin and muscles go, the clothes are said next to the athlete."""
    from instai.styles import modest

    out = modest.modest_people("A muscular male athlete, torso and arms visible, lifting a barbell. Side light, highlighting his physique and the sheen of the "
                               "weights. Sharp, defined muscles, sweat glistening on his skin.")
    assert out.startswith("A muscular male athlete wearing a plain t-shirt and plain long trousers, lifting a barbell"), out
    assert "torso" not in out and "physique" not in out and "his skin" not in out and "fully clothed" in out
    king = modest.modest_people("An old king on a throne")
    assert king.startswith("An old king on a throne,") and "t-shirt" not in king


def test_the_motion_engine_measures_text_after_its_font_arrives():
    """موتورِ موشن اندازهٔ متن را پس از رسیدنِ فونت دوباره می‌سنجد و نامِ برند را تمام‌بزرگ نمی‌کند. / Same engine fixes as NMarketing 4.51."""
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "remotion" / "src" / "components"
    assert "__INSTAI_FONTS_GEN" in (src / "fit.tsx").read_text(encoding="utf-8")
    assert "canUpper" in (src / "util.ts").read_text(encoding="utf-8")
    assert "canUpper(" in (src / "text.tsx").read_text(encoding="utf-8")


def test_the_model_window_grows_with_a_long_prompt():
    """پرامپتِ کوتاه پنجره را عوض نمی‌کند، بلند آن را پله‌ای تا سقف باز می‌کند (هم‌ارزِ NM 4.51).

    A short prompt keeps the configured window; a long one opens it in steps, up to the top."""
    from instai.providers.ollama import CTX_TOP, room_for

    assert room_for(6000, 8192, 4096) == 8192
    assert room_for(20000, 8192, 4096) == 12288
    assert room_for(90000, 8192, 4096) == CTX_TOP
    assert room_for(1000, 32768, 4096) == 32768


def test_sportswear_is_named_plainly():
    """«sports t-shirt» و «training trousers» نشانِ یک برندِ خارجی روی لباس می‌آورد (کلیپِ خبرِ ورزشی، ۱۴۰۵/۱۰/۰۹). همتای NM: services/tests_modest.py."""
    out = modest_people("A man in a navy sports t-shirt, dark blue training trousers and grey training shoes on a running track")
    assert "a plain navy t-shirt, plain dark blue trousers and plain grey shoes on a running track" in out
    assert modest_people(out) == out
