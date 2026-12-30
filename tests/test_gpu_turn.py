"""نوبتِ کارت بینِ NM و InstAI (`instai/gpu/gpu_turn.py`): یکی در هر لحظه، یکی‌درمیان، و هیچ‌وقت گیر نمی‌کند."""
from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from instai.gpu import gpu_turn
from instai.gpu.arbiter import GPUArbiter

ENGINE = Path(gpu_turn.__file__)


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    """پوشهٔ نوبتِ جدا برای هر آزمون."""
    monkeypatch.setenv("NM_GPU_TURN_DIR", str(tmp_path))
    return tmp_path


def test_one_at_a_time_and_the_wait_says_who():
    """دومی صبر می‌کند، می‌گوید دستِ کیست، و بعد از پس دادن می‌گیرد."""
    a, b, heard = gpu_turn.Turn("nm"), gpu_turn.Turn("instai"), []
    assert a.take() and a.take() and a.holder() == "nm"
    assert not b.take(heard.append, limit_s=0.6) and heard == ["nm"]
    a.give()
    a.give()
    assert b.take(limit_s=0.6) and b.holder() == "instai"
    b.give()
    assert b.holder() == ""


def test_a_long_queue_does_not_starve_the_other():
    """برنامه‌ای که پشتِ هم کار دارد بعد از هر کار جا می‌دهد."""
    order, a, b = [], gpu_turn.Turn("nm"), gpu_turn.Turn("instai")
    a.take()

    def other():
        """برنامهٔ دیگر، وسطِ صفِ بلندِ اولی."""
        b.take()
        order.append("instai")
        b.give()

    t = threading.Thread(target=other)
    t.start()
    time.sleep(0.8)
    for _ in range(2):
        a.give()
        a.take()
        order.append("nm")
    a.give()
    t.join(20)
    assert order == ["instai", "nm", "nm"]


def test_a_program_that_dies_does_not_keep_the_card(folder):
    """قفل مالِ سیستم‌عامل است: مرگِ برنامه آزادش می‌کند."""
    code = f"import sys,time; sys.path.insert(0,{str(ENGINE.parent)!r}); import gpu_turn; t=gpu_turn.Turn('nm'); print(t.take(),flush=True); time.sleep(60)"
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, cwd=str(folder))
    try:
        assert p.stdout.readline().strip() == "True"
        assert not gpu_turn.Turn("instai").take(limit_s=0.6)
    finally:
        p.kill()
        p.wait(10)
    t = gpu_turn.Turn("instai")
    assert t.take(limit_s=5)
    t.give()


def test_cancelling_ends_the_wait_and_leaves_nothing_behind(folder):
    """لغو وسطِ انتظار ⇐ همان خطا بالا می‌رود و فایلِ «منتظرم» پاک می‌شود."""
    a = gpu_turn.Turn("nm")
    a.take()

    def stop(_who):
        """جای لغوِ کاربر."""
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        gpu_turn.Turn("instai").take(stop)
    assert not (folder / "want-instai").exists()
    a.give()


def test_the_arbiter_takes_and_gives_the_turn(monkeypatch):
    """داورِ InstAI پیش از کار نوبت می‌گیرد و با خطای کار هم پس می‌دهد."""
    from tests.test_jobs import FakeCtx

    arb = GPUArbiter(probe=lambda: None, unloaders={}, turn=gpu_turn.Turn("instai"))
    with pytest.raises(ValueError):
        with arb.hold(FakeCtx(1), "comfy"):
            assert arb.turn.holder() == "instai"
            raise ValueError
    assert arb.turn.holder() == ""


def test_two_installs_of_one_app_are_two_programs(folder):
    """نسخهٔ آزمایشی و اصلی هم‌نام‌اند؛ درخواستِ جای یکی به دیگری می‌رسد، ولی درخواستِ خودش به خودش نه."""
    t = gpu_turn.Turn("instai")
    t.need_room()
    assert t.others_need_room() == []
    (folder / "room-instai").write_text("999999")
    assert t.others_need_room() == ["instai"]
    (folder / "room-instai").write_text("")                     # half-written: nobody
    assert t.others_need_room() == []


def test_waiting_for_a_turn_gives_the_idle_voice_model_back(monkeypatch):
    """صاحبِ نوبت حافظه می‌خواهد و کارِ بعدیِ ما هم منتظرِ نوبت است ⇐ مدلِ صدای بی‌کارِ ما همان وسطِ انتظار بیرون می‌رود (وگرنه هر دو گیر می‌کنند)."""
    from instai.providers.audio import services
    from tests.test_jobs import FakeCtx

    left, nm = [8300], gpu_turn.Turn("nm")
    monkeypatch.setattr(services, "our_vram_mb", lambda: left[0])
    monkeypatch.setattr(services, "unload_voice", lambda: left.__setitem__(0, 0))
    arb = GPUArbiter(probe=lambda: None, unloaders={}, turn=gpu_turn.Turn("instai"))
    assert nm.take()

    def neighbour():
        """صاحبِ نوبت: تا مدلِ ما بیرون نرود کارش تمام نمی‌شود."""
        t0 = time.time()
        while left[0] and time.time() - t0 < 15:
            nm.need_room()
            time.sleep(0.2)
        nm.give()

    t = threading.Thread(target=neighbour)
    t.start()
    t0 = time.time()
    with arb.hold(FakeCtx(1), "voice"):
        assert left == [0] and time.time() - t0 < 10
    t.join(20)


def test_the_new_holder_asks_for_room(tmp_path):
    """نوبت که دست‌به‌دست شد، دیگری می‌فهمد باید مدلِ بی‌کارش را بیرون ببرد؛ با پس دادنِ نوبت درخواست هم تمام می‌شود."""
    nm, ia = gpu_turn.Turn("nm", str(tmp_path)), gpu_turn.Turn("instai", str(tmp_path))
    assert ia.take() and nm.others_need_room() == ["instai"] and ia.others_need_room() == []
    ia.give()
    assert nm.others_need_room() == []
    assert ia.take() and nm.others_need_room() == []            # the same program again: its models are already there
    ia.need_room()
    assert nm.others_need_room() == ["instai"]
    ia.give()
