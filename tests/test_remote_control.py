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
