"""آزمونِ پس دادنِ حافظه (core/memory.py، همان فایلِ NMarketing) و وصل بودنش به خطِ کارگر."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from instai.core import memory
from instai.jobs import worker as worker_mod


def test_other_systems_are_left_alone(monkeypatch):
    """آزمون: روی ویندوز و مک کاری نمی‌کند و خطا هم نمی‌دهد."""
    monkeypatch.setattr(memory.sys, "platform", "win32")
    assert memory.trim(force=True) is False and memory.limit_arenas() is False


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="glibc")
def test_not_more_than_once_a_minute(monkeypatch):
    """آزمون: بارِ اول انجام می‌شود و بلافاصله بعدش نه؛ با force همیشه."""
    monkeypatch.setattr(memory, "_last", 0.0)
    assert memory.trim(force=True) and not memory.trim() and memory.trim(force=True)


def test_the_website_gives_memory_back_after_a_page(monkeypatch):
    """آزمون: پروسهٔ سایت بعد از پاسخ‌ها، چند دقیقه یک بار، حافظه را پس می‌دهد؛ خودِ wsgi روشنش می‌کند."""
    from django.core.signals import request_finished

    said = []
    monkeypatch.setattr(memory, "limit_arenas", lambda: said.append("few"))
    monkeypatch.setattr(memory, "trim", lambda **kw: said.append(kw))
    memory.web()
    try:
        memory._after_request(signal=None)
    finally:
        request_finished.disconnect(dispatch_uid="memory.web")
    assert said == ["few", {"every": memory.WEB_EVERY}]
    assert "memory.web()" in (Path(__file__).resolve().parents[1] / "instai" / "wsgi.py").read_text(encoding="utf-8")


def test_a_lane_gives_memory_back_after_a_job(monkeypatch):
    """آزمون: خطِ کارگر بعد از هر کار حافظه را پس می‌دهد و وقتی کاری نبود فقط صبر می‌کند."""
    runner, said = worker_mod.WorkerRunner("t"), []
    todo = [True, False]
    monkeypatch.setattr(worker_mod.queue, "reap_expired", lambda: 0)
    monkeypatch.setattr(worker_mod, "close_old_connections", lambda: None)
    monkeypatch.setattr(worker_mod.connections, "close_all", lambda: None)
    monkeypatch.setattr(worker_mod.memory, "trim", lambda: said.append("trim"))
    monkeypatch.setattr(runner, "run_once", lambda _r: todo.pop(0))
    monkeypatch.setattr(runner.stop_event, "wait", lambda _s: runner.stop_event.set())
    runner._lane(("cpu",), "cpu0")
    assert said == ["trim"] and todo == []
