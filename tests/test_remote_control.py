"""کنترلِ عاملِ کارگر از کنسولِ همان رایانه (remote/control.py) و نوبتِ کارها در سایتِ وصل‌شده (gpu/compute.py).

The worker of a processing PC tells what it is doing, can be held and closed by files next to its data; more important work goes first."""
from __future__ import annotations

import json
import threading
import time
from types import SimpleNamespace

import pytest

from instai.gpu import compute
from instai.jobs import queue
from instai.jobs.models import RemoteTask
from instai.providers.base import ProviderError
from instai.remote import control
from tests.test_connected_site import connected, pc  # noqa: F401 - `connected` is an autouse fixture there, asked for by name here
from tests.test_workers import job_ctx

pytestmark = pytest.mark.django_db(transaction=True)


def read(folder):
    """now.json."""
    return json.loads((folder / control.NOW).read_text(encoding="utf-8"))


def test_the_console_sees_the_work_and_its_end(tmp_path):
    """شروع، پیشرفت و پایانِ کار در now.json دیده می‌شود، با نامِ فارسی."""
    c = control.Control(tmp_path, "https://example.test", "0.40.0")
    c.write()
    assert read(tmp_path)["state"] == "idle" and read(tmp_path)["version"] == "0.40.0"
    c.began({"id": 5, "kind": "text.chat"})
    c.progress(0.4, "writing the text")
    c.write()
    now = read(tmp_path)
    assert now["state"] == "working" and now["task"]["title"] == "نوشتنِ متن" and now["task"]["progress"] == 0.4 and now["task"]["text"] == "writing the text"
    c.ended(False, "boom")
    now = read(tmp_path)
    assert now["task"] is None and now["recent"][0]["outcome"] == "failed" and now["recent"][0]["error"] == "boom"
    for i in range(30):
        c.began({"id": i, "kind": "voice.tts"})
        c.ended(True)
    assert len(read(tmp_path)["recent"]) == control.KEEP_RECENT and read(tmp_path)["recent"][0]["title"] == "ساختنِ صدا"


def test_pause_resume_and_quit(tmp_path):
    """مکث تا ساعتِ معلوم یا تا «ادامه»؛ فایلِ خراب بی‌اثر است؛ quit یک‌بارمصرف است و مکث را پاک نمی‌کند."""
    c = control.Control(tmp_path)

    def say(**kw):
        """فرمانِ همسایه."""
        (tmp_path / control.CONTROL).write_text(json.dumps(kw), encoding="utf-8")
        c._read_at = 0.0

    assert c.paused() is None and not c.should_quit()
    say(pause_until=0, by="کنسول")
    assert c.paused() == {"until": None, "by": "کنسول"} and not c.let_go()
    say(pause_until=time.time() + 60, requeue=True)
    assert c.paused()["until"] and c.let_go()
    say(pause_until=time.time() - 1, requeue=True)
    assert c.paused() is None and not c.let_go()
    say(pause_until=0, quit=True)
    assert c.should_quit()
    c.clear()
    assert not c.should_quit() and c.paused()
    (tmp_path / control.CONTROL).write_text("{not json", encoding="utf-8")
    c._read_at = 0.0
    assert c.paused() is None and not c.should_quit()


def test_a_paused_pc_keeps_the_work_waiting(connected):  # noqa: F811
    """مکث روی کنسولِ سیستمِ پردازش ⇐ کار با دلیلِ روشن منتظر می‌ماند و شکست نمی‌خورد."""
    w = pc()
    w.info = {"paused": {"until": None, "by": "x"}}
    w.save()
    with pytest.raises(ProviderError) as e:
        compute.run_task(job_ctx(), "text.chat", {"messages": []}, needs=["text:ollama"], vram_mb=0)
    assert queue.wait_code_of(e.value) == "worker_paused" and "مکث" in (e.value.fa or "")
    assert "worker_paused" in queue.WAIT_TEXT_FA and "worker_paused" in queue.WAIT_TEXT_EN
    assert not RemoteTask.objects.exists()


def test_a_full_card_is_not_a_busy_card_on_a_connected_site(connected, settings):  # noqa: F811
    """مدلِ متن که در حافظه مانده کارِ بعدی را منتظر نمی‌گذارد؛ در شبکهٔ خانگی با چند رایانه همان قاعدهٔ قبلی هست."""
    w = pc(("gpu", "comfy:flux_dev_fp8_t2i"))
    type(w).objects.filter(pk=w.pk).update(vram_total_mb=12288, vram_free_mb=3000)
    ask = {"needs": ["comfy:flux_dev_fp8_t2i"], "vram_mb": 11000}
    assert [c.busy for c in compute.candidates("comfy.graph", {}, **ask)] == [False]
    settings.REMOTE_GPU = False
    assert [c.busy for c in compute.candidates("comfy.graph", {}, local_ok=False, **ask)] == [True]


def test_more_important_work_goes_first(connected, monkeypatch):  # noqa: F811
    """آزمونِ پس‌زمینه زودتر منتظر بود، ولی کارِ کاربر جلو می‌افتد؛ هم‌ارزش‌ها به ترتیبِ آمدن."""
    w = pc()
    order, free = [], threading.Event()
    monkeypatch.setattr(compute, "worker_busy", lambda _w: not free.is_set())
    monkeypatch.setattr(compute, "record_speed", lambda *a, **k: None)
    monkeypatch.setattr(compute, "_note_device", lambda *a, **k: None)

    def remote(ctx, cand, *a, **k):
        """به‌جای رایانهٔ دیگر."""
        order.append(ctx.name)
        time.sleep(0.2)
        return compute.TaskResult([], {}, cand.name, 0.1)

    monkeypatch.setattr(compute, "_run_remote", remote)

    def go(name, priority):
        """یک کارِ منتظر."""
        ctx = SimpleNamespace(name=name, job=SimpleNamespace(pk=None, priority=priority), check=lambda: None, waiting=lambda r: None, progress=lambda *a: None)
        from django.db import connection

        try:
            compute.run_task(ctx, "text.chat", {}, needs=["text:ollama"], vram_mb=0)
        finally:
            connection.close()

    monkeypatch.setattr(compute, "_STREAK", {})
    ts = []
    for name, pr in (("selftest", -10), ("first", 0), ("second", 0), ("urgent", 5)):
        ts.append(threading.Thread(target=go, args=(name, pr)))
        ts[-1].start()
        time.sleep(0.15)
    time.sleep(1.2)
    free.set()
    [t.join(20) for t in ts]
    assert order == ["urgent", "first", "second", "selftest"]
    assert not compute._WAITING and w


def test_work_for_the_loaded_model_comes_together(connected, monkeypatch):  # noqa: F811
    """صدا و تصویرِ یک فیلم یکی‌درمیان نمی‌شوند: هر بار عوض شدنِ مدل یک تا دو دقیقه وقتِ کارت است. رشتهٔ درازِ یک مدل جلوی دیگری را هم تا ابد نمی‌گیرد."""
    monkeypatch.setattr(compute, "_STREAK", {})
    monkeypatch.setattr(compute, "_WAITING", {})
    now = time.time()
    compute._note_streak("pc", "tts", now - 30, 0)
    compute._WAITING.update({1: (0, frozenset({"pc"}), "comfy"), 2: (0, frozenset({"pc"}), "tts")})
    assert compute._someone_first(1, "pc") and not compute._someone_first(2, "pc")
    del compute._WAITING[2]
    assert compute._someone_first(1, "pc")                                             # the next line of the narration is about to come
    monkeypatch.setitem(compute._STREAK, "pc", ("tts", now - 30, now - 10, 0))
    assert not compute._someone_first(1, "pc")                                         # it did not come: the picture goes
    monkeypatch.setitem(compute._STREAK, "pc", ("tts", now - 2000, now, 0))
    compute._WAITING[2] = (0, frozenset({"pc"}), "tts")
    assert not compute._someone_first(1, "pc") and compute._someone_first(2, "pc")      # a long streak ends: the one that waited longest
    compute._WAITING[3] = (5, frozenset({"pc"}), "llm")
    assert not compute._someone_first(3, "pc") and compute._someone_first(1, "pc")      # what the user waits for never stands behind a streak


def test_our_own_voice_engine_is_not_another_program(monkeypatch):
    """موتورِ صدای خودمان «برنامهٔ دیگر» نیست، و وقتی همسایه جا بخواهد و ما بی‌کار باشیم بسته می‌شود."""
    from instai.gpu import arbiter
    from instai.providers.audio import services

    monkeypatch.setattr(services.MANAGER, "procs", {"moss": SimpleNamespace(poll=lambda: None)})
    monkeypatch.setattr("instai.core.hardware._get_json", lambda *a, **k: {})
    turn = SimpleNamespace(others_need_room=lambda: [])
    a = arbiter.GPUArbiter(turn=turn)
    monkeypatch.setattr(a, "probe", lambda: {"used_mb": 9400, "total_mb": 12288})
    assert services.our_vram_mb() == services.SERVICES["moss"]["vram_mb"] and a.foreign_load_mb() == 0
    stopped = []
    monkeypatch.setattr(services.MANAGER, "stop", lambda key: (stopped.append(key), services.MANAGER.procs.pop(key)))
    monkeypatch.setattr(services.MANAGER, "last_use", {"moss": time.time()})
    assert a.make_room() is False and not stopped
    turn.others_need_room = lambda: ["nm"]
    a._lock.acquire()
    assert a.make_room() is False and not stopped                                      # busy: nothing is taken away
    a._lock.release()
    assert a.make_room() is True and stopped == ["moss"]


def test_the_console_reads_persian():
    """متنِ پیشرفت به فارسیِ ساده می‌رسد؛ متنِ ناشناخته گم نمی‌شود."""
    assert control.text_fa("writing the text") == "در حالِ نوشتن"
    assert control.text_fa("ComfyUI 48s") == "در حالِ ساختن، 48 ثانیه"
    assert control.text_fa("take 2 heard 97%") == "گوش دادن به صدای ساخته‌شده؛ بارِ 2، 97 درصد درست"
    assert "NMarketing" in control.text_fa("GPU busy: NMarketing is using the card; ours is the next turn")
    assert "7.9 گیگ" in control.text_fa("GPU busy: another program uses 7.9 GB of VRAM")
    assert control.text_fa("something new") == "something new" and control.text_fa("") == ""


def test_one_agent_per_folder(tmp_path):
    """عاملِ دوم روی همان پوشه کاری برنمی‌دارد؛ با رفتنِ اولی راه باز می‌شود."""
    a, b = control.OnlyOne(tmp_path), control.OnlyOne(tmp_path)
    assert a.take() and not b.take()
    a._fh.close()
    assert b.take()
    b._fh.close()


def test_the_agent_closes_for_an_update_and_holds_on_pause(tmp_path, monkeypatch):
    """quit ⇐ بسته شدن با کدِ ۱۰ (START-WORKER.bat به‌روز می‌کند و دوباره روشنش می‌کند)؛ مکث ⇐ کاری خواسته نمی‌شود ولی سایت رایانه را می‌بیند."""
    from instai.remote import agent as agent_mod

    calls = []

    class Srv:
        """سایتِ ساختگی."""
        base = "https://site.test"

        def call(self, method, path, **kw):
            """هر درخواست ثبت می‌شود."""
            calls.append((path, kw.get("json_body") or {}))
            return SimpleNamespace(status_code=200, json=lambda: {"task": None}, text="")

    a = agent_mod.Agent(Srv(), tmp_path, "pc")
    (tmp_path / control.CONTROL).write_text(json.dumps({"pause_until": 0, "by": "کنسول"}), encoding="utf-8")
    t = threading.Thread(target=a.run_forever, daemon=True)
    t.start()
    end = time.time() + 25
    while time.time() < end and not any(p.endswith("/hello") for p, _ in calls):
        time.sleep(0.2)
    time.sleep(1.5)
    assert [b["info"]["paused"]["by"] for p, b in calls if p.endswith("/hello")][:1] == ["کنسول"]
    assert not any(p.endswith("/claim") for p, _ in calls)
    assert read(tmp_path)["state"] == "paused"
    (tmp_path / control.CONTROL).write_text(json.dumps({"quit": True}), encoding="utf-8")
    t.join(25)
    a.stop.set()
    assert not t.is_alive() and a.exit_code == agent_mod.EXIT_UPDATE and not (tmp_path / control.CONTROL).exists()


def test_start_worker_knows_the_exit_codes():
    """فایلِ شروع با کدهای خروجِ عامل هم‌حرف است: ۱۰ ⇐ به‌روزرسانی، ۱۱ ⇐ یکی روشن است."""
    from pathlib import Path

    bat = (Path(__file__).resolve().parent.parent / "START-WORKER.bat").read_bytes()
    text = bat.decode("ascii")
    assert b"\r\n" in bat and "if errorlevel 11 exit /b 0" in text and 'if errorlevel 10 set "INSTAI_NO_UPDATE=" & goto update' in text and "\n:update\r" in text
    assert "ping -n 11" in text                                    # a hidden window cannot use "timeout"


def test_the_model_of_our_last_picture_is_ours(monkeypatch):
    """ComfyUI ِ تازه مدلش را در عددِ torch نمی‌آورد: عکسِ دوم نباید منتظرِ مدلِ عکسِ اول بماند. مدل که بیرون رفت، حافظهٔ پر دوباره «برنامهٔ دیگر» است."""
    from instai.gpu.arbiter import GPUArbiter

    card = {"used_mb": 500, "total_mb": 12288}
    a = GPUArbiter(probe=lambda: dict(card), unloaders={"comfy": lambda: None, "llm": lambda: None}, poll=0.01, ours=lambda: 660)
    ctx = SimpleNamespace(job=SimpleNamespace(pk=1), waiting=lambda r: None, check=lambda: None, sleep=time.sleep, add_gpu_seconds=lambda *x: None)
    with a.hold(ctx, "comfy"):
        card["used_mb"] = 10437
    assert a.foreign_load_mb() == 0
    t0 = time.time()
    with a.hold(ctx, "comfy"):
        pass
    assert time.time() - t0 < 2
    a.unload_others("llm")
    assert a.foreign_load_mb() > 9000


def test_a_restarted_worker_gives_its_old_task_back_at_once(connected):  # noqa: F811
    """کارگر که از نو روشن شد کارِ نیمهٔ قبلی همان لحظه به صف برمی‌گردد؛ معرفیِ عادی کاری به کارِ جاری ندارد."""
    from datetime import timedelta

    from django.utils import timezone

    from instai.jobs import workers

    w = pc()
    t = RemoteTask.objects.create(kind="text.chat", status=RemoteTask.RUNNING, worker=w, target_worker=w, lease_expires=timezone.now() + timedelta(seconds=100))
    workers.hello(w, {"caps": ["text:ollama"]}, "127.0.0.1")
    assert workers.reap_expired() == 0
    workers.hello(w, {"caps": ["text:ollama"], "fresh": True}, "127.0.0.1")
    assert workers.reap_expired() == 1
    t.refresh_from_db()
    assert t.status == RemoteTask.FAILED and t.error_code == "worker_lost" and t.retryable
