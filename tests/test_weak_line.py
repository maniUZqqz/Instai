"""خطِ ضعیف: فایلِ ورودی و خروجیِ کارگر تکه‌تکه می‌رود و از همان‌جا که قطع شد ادامه پیدا می‌کند (همتای NM ``processing/tests/test_outbox.py``).

A line that breaks every big request still delivers: real HTTP against the worker gate, only the breaks are staged."""
from __future__ import annotations

import hashlib
import os
import shutil
import time
from types import SimpleNamespace

import pytest
import requests

from instai.gpu.compute import task_dir
from instai.remote import agent
from tests.test_workers import lan, make_worker  # noqa: F401 - the fixture of the worker gate

pytestmark = pytest.mark.django_db(transaction=True)
NAME = "unit-worker-with-a-long-token"


class Weak(agent.Server):
    """مشتریِ واقعی روی خطی که هر درخواستِ بزرگ‌تر از `cap` را می‌بُرد و هر دانلود را بعد از `cut` بایت."""

    def __init__(self, base, token, cap, cut=0):
        """cap: بزرگ‌ترین بدنه‌ای که می‌رسد؛ cut: چند بایتِ هر دانلود می‌رسد (۰ = همه)."""
        super().__init__(base, token)
        self.cap, self.cut, self.sent, self.log = cap, cut, 0, []

    def call(self, method, path, *, data=None, **kw):
        """یک درخواست؛ بزرگ ⇒ قطعی."""
        body = data.read() if hasattr(data, "read") else data
        self.log.append((method, path.rsplit("/", 1)[-1], len(body or b"")))
        if body and len(body) > self.cap:
            raise ConnectionError("main PC unreachable (ConnectionError)")
        self.sent += len(body or b"")
        r = super().call(method, path, data=body, **kw)
        if self.cut and "/inputs/" in path and r.status_code in (200, 206):
            whole, cut = r.content, self.cut

            def few(_size):
                """چند بایت و بعد قطعی."""
                yield whole[:cut]
                if len(whole) > cut:
                    raise requests.exceptions.ChunkedEncodingError("broken")

            r.iter_content = few
        return r


@pytest.fixture
def job(lan, monkeypatch):  # noqa: F811
    """یک کارِ در حالِ اجرا که مالِ همین کارگر است. خروجی: (نشانی، توکن، کار)."""
    from instai.jobs.models import RemoteTask

    monkeypatch.setattr(agent, "time", SimpleNamespace(monotonic=time.monotonic, time=time.time, sleep=lambda s: None))
    t = RemoteTask.objects.create(kind="video.wan", status=RemoteTask.RUNNING, worker=make_worker(NAME), payload={})
    for name in ("in", "out"):
        (task_dir(t.pk) / name).mkdir(parents=True, exist_ok=True)
    yield f"http://127.0.0.1:{lan.port}", NAME, t
    shutil.rmtree(task_dir(t.pk), ignore_errors=True)


def test_a_big_file_arrives_over_a_line_that_breaks_big_requests(job, tmp_path):
    """کلیپِ سه مگابایتی روی خطی که بیشتر از ۱۰۰ کیلوبایت نمی‌بَرد: کامل می‌رسد و هیچ تکه‌ای دوباره نمی‌رود."""
    base, token, t = job
    clip = os.urandom(3 << 20)
    (tmp_path / "clip.mp4").write_bytes(clip)
    me = agent.Agent(Weak(base, token, 100 << 10), tmp_path / "data", "unit")
    assert me.upload_outputs(t.pk, tmp_path) == ["clip.mp4"]
    out = task_dir(t.pk) / "out"
    assert (out / "clip.mp4").read_bytes() == clip and [f.name for f in out.iterdir()] == ["clip.mp4"]
    assert me.server.sent == len(clip) and me.pace.weak and me.pace.size <= 128 << 10
    (tmp_path / "clip.mp4").unlink()
    (tmp_path / "small.json").write_bytes(b"{}")                       # the next file starts with the piece this line carries
    me.server.log.clear()
    assert me.upload_outputs(t.pk, tmp_path) == ["small.json"] and me.server.log[0][0] == "GET"


def test_a_healthy_line_sends_a_small_file_whole(job, tmp_path):
    """خطِ سالم: یک درخواست، مثلِ همیشه."""
    base, token, t = job
    (tmp_path / "a.wav").write_bytes(b"RIFF" * 1000)
    me = agent.Agent(Weak(base, token, 1 << 30), tmp_path / "data", "unit")
    me.upload_outputs(t.pk, tmp_path)
    assert me.server.log == [("PUT", "a.wav", 4000)] and (task_dir(t.pk) / "out" / "a.wav").stat().st_size == 4000


def test_a_lost_answer_is_not_sent_again(job, tmp_path, monkeypatch):
    """فایل کامل رسیده و فقط جواب گم شده: کارگر می‌پرسد و دوباره نمی‌فرستد."""
    base, token, t = job
    (tmp_path / "a.wav").write_bytes(b"RIFF" * 1000)
    me = agent.Agent(Weak(base, token, 1 << 30), tmp_path / "data", "unit")
    real, lost = me.server.call, []

    def call(method, path, **kw):
        """بارِ اول جواب نمی‌رسد."""
        r = real(method, path, **kw)
        if not lost:
            lost.append(1)
            raise ConnectionError("read timed out")
        return r

    monkeypatch.setattr(me.server, "call", call)
    me.upload_outputs(t.pk, tmp_path)
    assert [m for m, _, _ in me.server.log] == ["PUT", "GET"]


def test_a_broken_piece_and_a_wrong_place_are_refused(job):
    """تکهٔ جای نادرست ۴۰۹ می‌گیرد، چکیدهٔ نادرست ۴۲۲ و از اول؛ کارِ کسِ دیگر ۴۰۳."""
    base, token, t = job
    url, sha = f"{base}/api/worker/tasks/{t.pk}/outputs/a.bin", hashlib.sha256(b"abcdef").hexdigest()
    head = {"Authorization": f"Worker {token}", "X-Content-SHA256": sha}
    put = lambda where, body, h=head: requests.put(f"{url}?offset={where}&total=6", data=body, headers=h, timeout=10)      # noqa: E731
    assert put(3, b"def").status_code == 409 and put(0, b"abc").json() == {"ok": True, "size": 3, "complete": False}
    assert put(0, b"abc").status_code == 409 and requests.get(url, headers=head, timeout=10).json() == {"size": 3, "complete": False}
    assert put(3, b"xyz").status_code == 422 and requests.get(url, headers=head, timeout=10).json()["size"] == 0
    assert put(0, b"abc").status_code == 200 and put(3, b"def").json()["complete"] and requests.get(url, headers=head, timeout=10).json()["complete"]
    assert put(0, b"abcdefgh").status_code == 400 and requests.get(url, headers={"Authorization": f"Worker {token}"}, timeout=10).status_code == 400
    assert requests.get(url.replace(f"/{t.pk}/", "/99999/"), headers=head, timeout=10).status_code == 403


def test_a_broken_download_goes_on(job, tmp_path):
    """عکسِ ورودی که هر بار بعد از ۲۰۰ کیلوبایت قطع می‌شود، با ادامه دادن کامل می‌رسد."""
    base, token, t = job
    photo = os.urandom(1_900_000)
    (task_dir(t.pk) / "in" / "photo.png").write_bytes(photo)
    me = agent.Agent(Weak(base, token, 1 << 30, cut=200_000), tmp_path / "data", "unit")
    me.download_inputs({"id": t.pk, "inputs": [{"name": "photo.png", "size": len(photo)}]}, tmp_path / "in")
    assert (tmp_path / "in" / "photo.png").read_bytes() == photo and len(me.server.log) == 10
