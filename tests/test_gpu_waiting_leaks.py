"""دو ایرادِ دیده‌شده روی رایانهٔ پردازش: رزروِ کارتِ گرافیک که آزاد نمی‌شد، و مهلتی که وقتِ «منتظرم» را هم می‌شمرد.

A GPU reservation that leaked on an error, and a job clock that also counted the time spent waiting for the card."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from instai.gpu import arbiter, compute
from instai.jobs import context as jobctx
from instai.jobs.models import RemoteTask

pytestmark = pytest.mark.django_db(transaction=True)


class _Broken:
    """بافتی که نخستین نوشتنِ «منتظرم» در آن خطا می‌دهد (دیتابیسِ قفل)."""

    job = SimpleNamespace(pk=1, priority=0)

    def check(self):
        """هیچ."""

    def waiting(self, reason):
        """خطای ساختگیِ دیتابیس."""
        raise RuntimeError("database is locked")


def test_a_failed_hand_over_does_not_leave_the_gpu_reserved(monkeypatch):
    """پس از خطا رزرو صفر است."""
    monkeypatch.setattr(compute, "candidates", lambda *a, **k: [compute.Candidate(compute.LOCAL, True, False, 0, 0, None)])
    compute._RESERVED.clear()
    with pytest.raises(RuntimeError):
        compute.run_task(_Broken(), "voice.tts", {}, needs=[], vram_mb=0)
    assert compute._RESERVED.get(compute.LOCAL, 0) == 0


def test_a_failed_first_write_does_not_keep_the_gpu_lock():
    """قفلِ کارت پس داده می‌شود."""
    gpu = arbiter.GPUArbiter()
    with pytest.raises(RuntimeError):
        with gpu.hold(_Broken(), "comfy"):
            pass
    assert gpu._lock.acquire(blocking=False)


def test_a_failed_send_leaves_no_task_for_the_worker(tmp_path, monkeypatch):
    """ورودیِ نبوده ⇐ ردیفِ «در صف» نمی‌ماند."""
    from instai.jobs.models import Job

    job = Job.objects.create(kind="voice.preview", resource="gpu")
    ctx = SimpleNamespace(job=job, log_t=lambda *a, **k: None)
    with pytest.raises(FileNotFoundError):
        compute._run_remote(ctx, compute.Candidate("pc2", False, False, 0, 0, None, None), "voice.tts", {}, {"ref.wav": tmp_path / "none.wav"}, [], 0, 5)
    assert not RemoteTask.objects.filter(status=RemoteTask.QUEUED).exists()


def test_the_files_are_there_before_a_worker_can_see_the_task(tmp_path, monkeypatch):
    """همان لحظه‌ای که ردیف ساخته می‌شود هنوز هیچ کارگری نمی‌بیندش؛ وقتی دیده شد عکسش هم سرِ جایش است (خطای «image0.bin is not in the task package»)."""
    from instai.jobs.models import Job

    pic = tmp_path / "a.bin"
    pic.write_bytes(b"picture")
    ctx = SimpleNamespace(job=Job.objects.create(kind="voice.preview", resource="gpu"))
    order = []
    copy, create = compute.shutil.copyfile, RemoteTask.objects.create
    monkeypatch.setattr(compute.shutil, "copyfile", lambda *a: (order.append("file"), copy(*a))[1])
    monkeypatch.setattr(RemoteTask.objects, "create", lambda **k: (order.append("row"), create(**k))[1])
    t, d = compute._send(ctx, compute.Candidate("pc2", False, False, 0, 0, None, None), "text.chat", {}, {"image0.bin": pic}, [], 0)
    assert order == ["file", "row"]
    assert d == compute.task_dir(t.pk) and (d / "in" / "image0.bin").read_bytes() == b"picture" and (d / "out").is_dir()
    assert not list(compute.tasks_root().glob("send-*"))


def test_waiting_for_the_gpu_does_not_use_up_the_time_limit(monkeypatch):
    """انتظار مهلت را جلو می‌برد (تا سقف)، کار کردن نه؛ لغو هنگامِ انتظار هم کار می‌کند."""
    now = [1000.0]
    cancelled = [False]
    monkeypatch.setattr(jobctx.time, "time", lambda: now[0])
    monkeypatch.setattr(jobctx.queue, "set_waiting", lambda *a: None)
    monkeypatch.setattr(jobctx.queue, "heartbeat", lambda *a: True)
    monkeypatch.setattr(jobctx.queue, "set_progress", lambda *a: None)
    monkeypatch.setattr(jobctx.queue, "is_cancel_requested", lambda pk: cancelled[0])
    ctx = jobctx.JobContext(SimpleNamespace(pk=1, payload={}, timeout_sec=900, window=""), "w")
    ctx.waiting("waiting for a free GPU")
    for _ in range(4):
        now[0] += 600
        ctx.check()
    cancelled[0] = True
    with pytest.raises(jobctx.JobCancelled):
        ctx.check()
    cancelled[0] = False
    ctx.waiting("")
    now[0] += 899
    ctx.check()                          # 2400 s of waiting did not count
    now[0] += 2
    with pytest.raises(jobctx.JobTimeout):
        ctx.check()                      # working time still does
    ctx = jobctx.JobContext(SimpleNamespace(pk=1, payload={}, timeout_sec=900, window=""), "w")
    ctx.waiting("busy")
    now[0] += jobctx.MAX_WAIT_CREDIT + 901
    with pytest.raises(jobctx.JobTimeout):
        ctx.check()                      # the credit is bounded
