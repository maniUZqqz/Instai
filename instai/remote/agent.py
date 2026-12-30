"""عاملِ کارگر (PC B) که `START-WORKER.bat` اجرا می‌کند: `python -m instai.remote.agent`. یک‌بار با آدرسِ رایانهٔ اصلی و کدِ یک‌بارمصرف جفت می‌شود، سپس در حلقه: توان‌های این رایانه را گزارش می‌دهد، کار برمی‌دارد، فایل‌های ورودی را می‌گیرد، روی GPUِ همین رایانه اجرا می‌کند و خروجی‌ها را برمی‌گرداند. سمتِ سرور: jobs/workers.py و worker_api.py.

InstAI worker agent (PC B). Started by START-WORKER.bat:  python -m instai.remote.agent

It pairs with the main PC once (address + one-time code), then loops: report what this PC can do, claim a task over HTTP, fetch the input
files, run it on THIS PC's GPU under THIS PC's own arbiter (one heavy task at a time), upload the output files, report the result.
It only ever talks to the main PC; the main PC never connects to it. Idea and protocol follow NMarketing's node agent
(Qasem processing-server/agent.py: token auth, pull jobs, progress/heartbeat, upload, finish), simplified. Console text is English/ASCII.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import logging
import os
import platform
import shutil
import socket
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import requests

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "instai.settings")
os.environ.setdefault("INSTAI_WORKER_MODE", "1")           # no database on this PC: settings come from .env only

from instai.remote import packing  # noqa: E402
from instai.remote.control import Control, OnlyOne  # noqa: E402 - standard library only
from instai.version import read_version  # noqa: E402

log = logging.getLogger("instai.agent")
VERSION = "1.0"
HELLO_EVERY = 20.0
#: کدِ خروج برای START-WORKER.bat: ۱۰ = به‌روز شو و دوباره روشنم کن، ۱۱ = یکی دیگر همین حالا روشن است
EXIT_UPDATE, EXIT_ALREADY = 10, 11


class AuthError(Exception):
    """بالا می‌رود وقتی توکنِ کارگر رد شد (باید دوباره جفت‌سازی شود)."""

    pass


class LogShipper(logging.Handler):
    """خط‌های لاگِ خودِ این رایانه (INFO به بالا، فقط لاگرهای InstAI) را نگه می‌دارد تا hello بعدی به رایانهٔ اصلی بفرستد.

    Keeps this PC's own log lines (INFO and above, InstAI loggers only) so the next hello can send them to the main PC, where the
    report page shows and searches them. A bounded buffer: a long outage cannot grow it."""

    def __init__(self) -> None:
        """یک لاگ‌هندلرِ INFO می‌سازد که خط‌های لاگِ برنامه را برای فرستادن به رایانهٔ اصلی نگه می‌دارد."""
        super().__init__(level=logging.INFO)
        self.lines: collections.deque = collections.deque(maxlen=200)

    def emit(self, record: logging.LogRecord) -> None:
        """خطِ لاگِ هر لاگرِ `instai*` را در صف می‌گذارد."""
        if not record.name.startswith("instai"):
            return
        try:
            self.lines.append({"at": record.created, "level": record.levelname.lower(), "message": record.getMessage()[:400]})
        except Exception:  # noqa: BLE001
            pass

    def take(self) -> list[dict]:
        """خط‌های جمع‌شده را برمی‌دارد (برای فرستادن)."""
        out = list(self.lines)
        self.lines.clear()
        return out

    def give_back(self, rows: list[dict]) -> None:
        """خط‌های نفرستاده را به ابتدای صف برمی‌گرداند."""
        self.lines.extendleft(reversed(rows))


class Server:
    """مشتریِ نازکِ HTTP برای `/api/worker/*`ِ رایانهٔ اصلی.

    Thin HTTP client for the main PC's /api/worker/* endpoints."""

    def __init__(self, base: str, token: str = ""):
        """آدرسِ رایانهٔ اصلی و توکن را نگه می‌دارد."""
        self.base = base.rstrip("/")
        self.token = token
        self.http = requests.Session()

    def _headers(self) -> dict:
        """هدرِ احرازِ هویت `Authorization: Worker <token>`."""
        return {"Authorization": f"Worker {self.token}"} if self.token else {}

    def call(self, method: str, path: str, *, json_body=None, data=None, headers=None, timeout=60, stream=False):
        """یک درخواستِ HTTP به رایانهٔ اصلی می‌زند؛ ۴۰۱ ⇐ AuthError."""
        try:
            r = self.http.request(method, self.base + path, json=json_body, data=data, headers={**self._headers(), **(headers or {})}, timeout=timeout,
                                  stream=stream)
        except requests.RequestException as e:
            raise ConnectionError(f"main PC unreachable ({type(e).__name__})") from e
        if r.status_code in (401, 403) and path != "/api/worker/pair" and "tasks/" not in path:
            raise AuthError(r.text[:200])
        return r

    def pair(self, code: str, name: str, info: dict) -> dict:
        """با کدِ جفت‌سازی و نامِ این رایانه جفت می‌شود؛ توکن را برمی‌گرداند."""
        r = self.call("POST", "/api/worker/pair", json_body={"code": code, "name": name, "info": info})
        if r.status_code != 200:
            try:
                msg = r.json()["error"]["message"]
            except Exception:  # noqa: BLE001
                msg = r.text[:200]
            raise RuntimeError(f"pairing failed: {msg}")
        return r.json()


class AgentCtx:
    """برای داورِ GPU مثلِ JobContext دیده می‌شود (انتظار، بررسی، پیشرفت، ثانیه‌های GPU).

    Looks like a JobContext to the GPU arbiter (waiting / check / progress / gpu seconds)."""

    def __init__(self, agent: "Agent", task_id: int):
        """جانشینِ `JobContext` برای executorها روی کارگر (کار با شناسهٔ کارِ راه‌دور)."""
        self.agent, self.job = agent, SimpleNamespace(pk=task_id, priority=0)
        self.gpu_seconds, self.vram_peak_mb = 0.0, 0

    def waiting(self, reason: str) -> None:
        """دلیلِ انتظار را به‌عنوانِ متنِ پیشرفت می‌فرستد."""
        if reason:
            self.agent.set_progress(None, reason)

    def check(self) -> None:
        """اگر لغو رسیده باشد استثنای لغو می‌اندازد."""
        if self.agent.cancel_flag.is_set():
            from instai.gpu.executors import TaskCancelled

            raise TaskCancelled()

    def sleep(self, seconds: float) -> None:
        """می‌خوابد ولی هر نیم‌ثانیه `check` می‌کند."""
        end = time.time() + seconds
        while time.time() < end:
            time.sleep(0.5)
            self.check()

    def progress(self, fraction: float, text: str = "") -> None:
        """پیشرفت را در کارگر ثبت می‌کند (با ضربان به رایانهٔ اصلی می‌رود)."""
        self.agent.set_progress(fraction, text)

    def add_gpu_seconds(self, seconds: float, vram_peak_mb: int = 0) -> None:
        """ثانیه‌های GPU را جمع می‌کند."""
        self.gpu_seconds += seconds
        self.vram_peak_mb = max(self.vram_peak_mb, vram_peak_mb)


#: a result bigger than this is sent in the background, so the graphics card starts the next task at once
#: (وصل شدن و هر تکهٔ ارسال، جوابِ سرور پس از آخرین تکه) به ثانیه. مهلتِ نیم‌ساعته اینجا بود: وای‌فای پس از ارسال بی‌صدا قطع می‌شد و عامل با خطِ سالم هم منتظرِ
#: جوابی می‌ماند که گم شده بود (همتای NM `processing/outbox.send_timeout`، ۱۴۰۵/۱۰/۰۶). فایل تکه‌تکه می‌رود، پس خطِ کند ولی سالم قطع نمی‌شود.
#: (connect and each piece sent, the answer after the last piece): a half-hour wait kept the card idle whenever Wi-Fi dropped right after the body.
SEND_TIMEOUT = (30, 150)
SEND_LATER_MB = 4
#: خط که قطع شد، فایل و نتیجهٔ کار این‌قدر دوباره فرستاده می‌شود (ثانیه). به سایت هم گفته می‌شود (`hello`: `patience`) تا اگر دستگاهِ دیگری نیست همین‌قدر
#: منتظر بماند (`jobs/workers.extra_wait`)؛ سایتِ قدیمی یا کاری که به دیگری رسیده جوابِ «نه» می‌دهد و بعد از چهار بار رها می‌شود.
#: how long a finished file or answer is offered again while the line is down; the main PC is told, and waits as long when nobody else can do the task
PATIENCE = 2400
#: بزرگ‌ترین و کوچک‌ترین تکهٔ یک فایل در راهِ سایت (بایت): خطِ سالم فایلِ کوچک‌تر از CHUNK را یک‌جا می‌فرستد، خطِ ضعیف تکه‌تکه (``Pace``)
#: largest and smallest piece of a file on its way to the main PC
CHUNK, SMALLEST = 8 << 20, 64 << 10
#: how many finished tasks may be sending at the same time; with more, the line is the bottleneck and new work would only fill the disk
SEND_SLOTS = 2


class Pace:
    """اندازهٔ تکه‌ای که همین خط از پسش برمی‌آید: هر قطعی یک‌چهارم، هر رسیدنِ کامل دو برابر (همتای NM ``processing/outbox.Pace``).

    ۱۴۰۵/۱۰/۰۹: خطی که ۴۰٪ بسته‌هایش گم می‌شد هیچ فایلِ یک‌جایی را نمی‌رساند، ولی تکهٔ ۶۴ کیلوبایتی از آن رد می‌شود و تکهٔ رسیده دوباره نمی‌رود.

    The piece size this line can carry: a quarter after every break, double after every full piece that arrived."""

    def __init__(self) -> None:
        """با تکهٔ بزرگ شروع می‌شود؛ خطِ سالم هیچ فرقی نمی‌بیند."""
        self.size, self.weak, self.rate = CHUNK, False, 0.0

    @property
    def slow(self) -> bool:
        """خط تنگ است (قطع می‌شود یا کمتر از ``packing.SLOW_RATE`` می‌برد)؟ آن‌وقت عکس کوچک‌شده می‌رود."""
        return self.weak or 0 < self.rate < packing.SLOW_RATE

    def good(self, sent: int, seconds: float = 0.0) -> None:
        """این تکه رسید. ورودی: چند بایت بود و چند ثانیه طول کشید."""
        if seconds > 0 and sent >= 32768:
            now = sent / seconds
            self.rate = now if not self.rate else 0.5 * self.rate + 0.5 * now
        if sent >= self.size:
            self.size = min(CHUNK, self.size * 2)
        if self.size >= CHUNK:
            self.weak = False

    def bad(self) -> None:
        """خط وسطِ ارسال قطع شد."""
        self.weak, self.size = True, max(SMALLEST, self.size // 4)

    @staticmethod
    def timeout(size: int) -> tuple[int, int]:
        """مهلتِ یک تکه (وصل شدن، جواب) به ثانیه: کوتاه برای تکهٔ کوچک تا قطعیِ بی‌صدا زود فهمیده شود."""
        return 30, min(SEND_TIMEOUT[1], 20 + int(size) // 3000)


class Agent:
    """عاملِ کارگر: معرفی، گرفتنِ کار، اجرا، فرستادنِ خروجی و پایان."""

    def __init__(self, server: Server, data_dir: Path, name: str):
        """سرور، پوشهٔ دادهٔ کارگر و نام را نگه می‌دارد و وضعیتِ اولیه را می‌سازد."""
        self.server, self.data_dir, self.name = server, data_dir, name
        self.cancel_flag = threading.Event()
        self.stop = threading.Event()
        self._progress = (0.0, "")
        self._task_id: int | None = None
        self.last_hello = 0.0
        self.done = 0
        self._sending = threading.Semaphore(SEND_SLOTS)      # finished tasks whose files are still on the way (see `_send_later`)
        self.pace = Pace()                                   # the piece size the line carries right now, learned from every file sent
        self.known = packing.Known(Path(data_dir) / "known")   # files this PC made or received: they are not sent to it again
        self.shipper = LogShipper()
        logging.getLogger().addHandler(self.shipper)
        self.control = Control(Path(data_dir), getattr(server, "base", ""), read_version())      # now.json / control.json: the console of this PC sees and holds the worker
        self.exit_code = 0
        self._let_go = False                                 # this task was dropped because the PC was paused: it goes back to the queue

    # ---- reporting
    def set_progress(self, fraction: float | None, text: str) -> None:
        """پیشرفتِ فعلی را (برای ضربان) ذخیره می‌کند."""
        f = self._progress[0] if fraction is None else fraction
        self._progress = (f, text)
        self.control.progress(f, text)

    def _heartbeat_loop(self, task_id: int) -> None:
        """تا پایانِ کار هر چند ثانیه پیشرفت را می‌فرستد و می‌پرسد لغو شده یا نه."""
        while self._task_id == task_id and not self.stop.is_set():
            self.control.write()
            if self.control.let_go() and not self._let_go:      # the owner wants the PC now: this task goes back to the queue
                self._let_go = True
                self.cancel_flag.set()
            try:
                r = self.server.call("POST", f"/api/worker/tasks/{task_id}/progress", json_body={"progress": self._progress[0], "text": self._progress[1]}, timeout=20)
                if r.status_code == 200 and r.json().get("cancel"):
                    self.cancel_flag.set()
                elif r.status_code in (403, 404):      # the task is not ours any more
                    self.cancel_flag.set()
            except (ConnectionError, ValueError, AuthError):
                pass
            self.stop.wait(8)

    def hello(self) -> None:
        """توان‌های این رایانه (GPU، VRAM، مدل‌ها، نسخه) را به رایانهٔ اصلی معرفی می‌کند."""
        from instai.gpu import capabilities

        from instai.core import hardware

        cap = capabilities.local_capabilities(refresh=True)
        gpu = {"name": cap["gpu_name"], "total_mb": cap["vram_total_mb"], "free_mb": cap["vram_free_mb"]}
        lines = self.shipper.take()
        body = {"fresh": not self.last_hello, "gpu": gpu, "caps": cap["caps"], "models": cap["models"], "stats": hardware.node_stats(), "log": lines,
                "info": {"agent": VERSION, "instai": read_version(), "os": platform.platform(), "python": platform.python_version(),
                         "host": socket.gethostname(), "gpu_name": cap["gpu_name"], "paused": self.control.paused(), "patience": PATIENCE}}
        try:
            r = self.server.call("POST", "/api/worker/hello", json_body=body, timeout=60)
        except ConnectionError:
            self.shipper.give_back(lines)         # not delivered: keep them for the next try
            raise
        if r.status_code != 200:
            self.shipper.give_back(lines)
            raise ConnectionError(f"hello answered HTTP {r.status_code}")
        self.last_hello = time.time()
        self.caps, self.free_mb = cap["caps"], cap["vram_free_mb"]

    # ---- one task
    def download_inputs(self, task: dict, in_dir: Path) -> None:
        """فایل‌های ورودیِ کار را از رایانهٔ اصلی می‌گیرد و در `in/` می‌گذارد. قطعیِ وسطِ راه از همان بایت ادامه پیدا می‌کند (`Range`)؛
        تا وقتی چیزی می‌رسد مهلت از نو شمرده می‌شود. / A broken download goes on from the byte it reached."""
        in_dir.mkdir(parents=True, exist_ok=True)
        known = getattr(self, "known", None)
        for f in task["inputs"]:
            if known and known.take(f.get("sha256"), in_dir / f["name"]):      # made here, or already sent for an earlier task
                continue
            tmp = in_dir / (f["name"] + ".part")
            tries, best = self._tries(f"could not download input {f['name']}"), 0
            while True:
                wait = next(tries)
                have = tmp.stat().st_size if tmp.exists() else 0
                try:
                    r = self.server.call("GET", f"/api/worker/tasks/{task['id']}/inputs/{f['name']}", headers={"Range": f"bytes={have}-", "X-Resume-Range": f"bytes={have}-"} if have else None,
                                         timeout=(30, 60), stream=True)
                    if r.status_code not in (200, 206):
                        if r.status_code == 416:                         # nothing comes after what we have: start over
                            tmp.unlink(missing_ok=True)
                        raise ConnectionError(f"HTTP {r.status_code}")
                    with open(tmp, "ab" if r.status_code == 206 else "wb") as fh:
                        for chunk in r.iter_content(1 << 16):
                            fh.write(chunk)
                    size = tmp.stat().st_size
                    if f.get("size") and size != f["size"]:
                        if size > f["size"]:
                            tmp.unlink()
                        raise ConnectionError("truncated download")
                    tmp.replace(in_dir / f["name"])
                    if known and f.get("sha256"):
                        known.keep(in_dir / f["name"])
                    break
                except (ConnectionError, requests.RequestException) as e:      # the second: the line broke while the body was read
                    now = tmp.stat().st_size if tmp.exists() else 0
                    if now > best:
                        tries, best = self._tries(f"could not download input {f['name']}"), now
                        wait = next(tries)
                    wait(str(e) if isinstance(e, ConnectionError) else type(e).__name__)

    @staticmethod
    def _tries(what: str):
        """تلاشِ دوباره: جوابِ «نه» از سرور چهار بار، خطِ قطع تا ``PATIENCE`` ثانیه. هر دور یک تابعِ `wait(دلیل)` می‌دهد که بعد از ناکامی صدا زده می‌شود؛ مهلت که تمام شد RuntimeError.

        Retry rounds: an answer that says no is asked four times, a line that is down until PATIENCE runs out."""
        start, said_no, rounds = time.monotonic(), 0, 0

        def wait(why: str) -> None:
            """صبر تا دورِ بعد، یا پایان."""
            nonlocal said_no, rounds
            said_no, rounds = said_no + why.startswith(("HTTP 4", "truncated")), rounds + 1      # 502 and 503: the site is restarting, not refusing
            if said_no >= 4 or time.monotonic() - start > PATIENCE:
                raise RuntimeError(f"{what}: {why}")
            time.sleep(min(20, 3 * rounds))

        while True:
            yield wait

    def upload_outputs(self, task_id: int, out_dir: Path) -> list[str]:
        """فایل‌های `out/` را (با checksum) به رایانهٔ اصلی می‌فرستد؛ نام‌ها."""
        names = []
        for f in sorted(out_dir.iterdir()):
            if not f.is_file():
                continue
            h = hashlib.sha256()
            with open(f, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            stored = Agent._send_file(self.server, f"/api/worker/tasks/{task_id}/outputs/{f.name}", f, h.hexdigest(), getattr(self, "pace", None) or Pace(),
                                      small=out_dir.parent / "packed" / (f.name + "." + packing.KIND))
            if getattr(self, "known", None):
                self.known.keep(f, stored)                        # the next task may need this very file
            names.append(f.name)
        return names

    @staticmethod
    def _send_file(server, path: str, f: Path, sha: str, pace: Pace, small: Path | None = None) -> str:
        """یک فایل را می‌رساند: روی خطِ سالم فایلِ کوچک یک‌جا می‌رود؛ فایلِ بزرگ یا خطِ ضعیف تکه‌تکه، و بعد از هر قطعی اول می‌پرسد چقدرش رسیده.

        ورودی: مشتریِ سرور، نشانیِ خروجی، فایل، چکیدهٔ کلِ فایل، گامِ خط و جای عکسِ کوچک‌شده. هر تکهٔ رسیده مهلت را از نو می‌شمارد؛ نرسید ⇒ RuntimeError.
        خروجی: چکیدهٔ فایلی که سایت نگه داشت. روی خطِ تنگ عکسِ PNG کوچک‌شده می‌رود و سایت دوباره PNG ذخیره‌اش می‌کند (``packing``).
        سایتِ قدیمی که «چقدر رسیده؟» را نمی‌شناسد (۴۰۵) مثلِ قبل فایل را یک‌جا می‌گیرد.

        Whole when the file is small and the line is healthy, otherwise in pieces that continue where the last one arrived."""
        total, head, what = f.stat().st_size, {"X-Content-SHA256": sha}, f"could not upload {f.name}"
        tries, old, have, pack = Agent._tries(what), False, None, ""
        wait = next(tries)
        while True:
            try:
                if old or (have is None and not pack and total <= pace.size and not pace.slow):
                    t0 = time.monotonic()
                    with open(f, "rb") as fh:
                        r = server.call("PUT", path, data=fh, headers=head, timeout=SEND_TIMEOUT)
                    if r.status_code == 200:
                        pace.good(total, time.monotonic() - t0)
                        return sha
                elif have is None:
                    r = server.call("GET", path, headers=head, timeout=30)
                    if r.status_code == 200:
                        got = r.json()
                        if got.get("complete"):                          # only the answer had been lost
                            return got.get("sha256") or sha
                        if not pack and small and pace.slow and packing.KIND in (got.get("packs") or []) and Agent._pack(f, small):
                            f, pack, total = small, packing.KIND, small.stat().st_size      # the small twin travels; ask how much of it has arrived
                            head = {"X-Content-SHA256": packing.digest(small)}
                            continue
                        have = int(got.get("size") or 0)
                        continue
                    if r.status_code == 405:
                        old = True
                        continue
                else:
                    with open(f, "rb") as fh:
                        fh.seek(have)
                        piece = fh.read(pace.size)
                    t0 = time.monotonic()
                    r = server.call("PUT", f"{path}?offset={have}&total={total}" + (f"&pack={pack}" if pack else ""), data=piece, headers=head, timeout=pace.timeout(len(piece)))
                    if r.status_code == 200:
                        pace.good(len(piece), time.monotonic() - t0)
                        have += len(piece)
                        if have >= total:
                            try:
                                return r.json().get("sha256") or sha
                            except ValueError:
                                return sha
                        tries = Agent._tries(what)
                        wait = next(tries)
                        continue
                    have = None                                          # it knows better what has arrived
                why = f"HTTP {r.status_code} {r.text[:80]}"
            except (ConnectionError, ValueError) as e:
                pace.bad()
                have, why = None, str(e)
            wait(why)
            wait = next(tries)

    @staticmethod
    def _pack(f: Path, small: Path) -> bool:
        """عکسِ کوچک‌شده را آماده می‌کند. خروجی: False اگر این فایل کوچک نمی‌شود."""
        small.parent.mkdir(parents=True, exist_ok=True)
        return small.is_file() or bool(packing.pack(f, small))

    def execute(self, task: dict) -> None:
        """یک کار را اجرا می‌کند (ورودی ⇐ executor ⇐ خروجی ⇐ گزارشِ پایان)؛ خطای «سرویس نیست» قابلِ تلاش گزارش می‌شود."""
        from instai.gpu import executors
        from instai.gpu.arbiter import ARBITER
        from instai.providers.base import ProviderError

        tid = task["id"]
        work = self.data_dir / "work" / str(tid)
        shutil.rmtree(work, ignore_errors=True)
        in_dir, out_dir = work / "in", work / "out"
        out_dir.mkdir(parents=True, exist_ok=True)
        self._task_id, self._progress = tid, (0.0, "starting")
        self.cancel_flag.clear()
        self._let_go = False
        self.control.began(task)
        threading.Thread(target=self._heartbeat_loop, args=(tid,), daemon=True).start()
        ctx = AgentCtx(self, tid)
        t0 = time.time()
        body: dict
        try:
            self.download_inputs(task, in_dir)
            io = executors.TaskIO(in_dir, out_dir, progress=lambda f, t="": self.set_progress(f, t), cancelled=self.cancel_flag.is_set)
            occupant = executors.OCCUPANT.get(task["kind"], "comfy")
            if occupant is None:                  # downloads need no GPU: they must not unload the models another task is using
                result = executors.run(task["kind"], task["payload"], io)
            else:
                with ARBITER.hold(ctx, occupant):
                    result = executors.run(task["kind"], task["payload"], io)
            self.set_progress(0.97, "uploading results")
            worked = round(time.time() - t0, 2)
            size_mb = sum(f.stat().st_size for f in out_dir.iterdir() if f.is_file()) / 1e6
            if (size_mb > SEND_LATER_MB or self.pace.slow) and self._sending.acquire(blocking=False):      # over a weak line even a small file may take minutes
                self.control.ended(True)
                threading.Thread(target=self._send_later, args=(task, work, result, worked, size_mb), daemon=True).start()
                return
            names = self.upload_outputs(tid, out_dir)
            body = {"ok": True, "result": result, "outputs": names, "seconds": worked}
        except executors.TaskCancelled:
            body = {"ok": False, "error": "cancelled", "retryable": False}
            if self._let_go:
                body = {"ok": False, "error": "this PC was paused by its owner", "retryable": True, "code": "worker_paused"}
        except ProviderError as e:
            body = {"ok": False, "error": str(e)[:1500], "retryable": e.retryable}
        except Exception as e:  # noqa: BLE001 - a task bug must not kill the agent
            log.exception("task %s crashed", tid)
            body = {"ok": False, "error": f"{type(e).__name__}: {e}"[:1500], "retryable": True}
        finally:
            self._task_id = None
        self.control.ended(body["ok"], body.get("error", ""), back=self._let_go)
        self.report_finish(tid, body)
        shutil.rmtree(work, ignore_errors=True)
        self.done += 1
        log.info("task %s (%s) %s in %.1fs", tid, task["kind"], "done" if body["ok"] else "failed: " + body.get("error", "")[:100], time.time() - t0)

    def _send_later(self, task: dict, work: Path, result, worked: float, size_mb: float) -> None:
        """فایل‌های یک کارِ تمام‌شده را در پس‌زمینه می‌فرستد؛ کارتِ گرافیک همان لحظه سراغِ کارِ بعدی می‌رود.

        Send the files of a finished task while the main loop already works on the next one: a 74 MB video on a slow Wi-Fi line kept the card
        idle for a quarter of an hour. Its own heartbeat keeps the lease; a cancelled or lost task stops nothing else."""
        tid, over = task["id"], threading.Event()

        def beat() -> None:
            """ضربانِ همین ارسال تا مهلتِ کار تمام نشود. / Keep this task's lease while its files travel."""
            while not over.wait(8):
                try:
                    self.server.call("POST", f"/api/worker/tasks/{tid}/progress", json_body={"progress": 0.97, "text": f"sending {size_mb:.0f} MB"}, timeout=20)
                except (ConnectionError, ValueError, AuthError):
                    pass

        threading.Thread(target=beat, daemon=True).start()
        try:
            try:
                body = {"ok": True, "result": result, "outputs": self.upload_outputs(tid, work / "out"), "seconds": worked}
            except Exception as e:  # noqa: BLE001 - the task is retried by the main PC
                log.warning("task %s: the files could not be sent: %s", tid, e)
                body = {"ok": False, "error": f"{type(e).__name__}: {e}"[:1500], "retryable": True}
        finally:
            over.set()
            self._sending.release()
        try:
            self.report_finish(tid, body)
        except AuthError as e:
            log.error("task %s: the main PC rejected this worker while the result was reported: %s", tid, str(e)[:100])
        shutil.rmtree(work, ignore_errors=True)
        self.done += 1
        log.info("task %s (%s) %s (%.0f MB sent in the background, %.1fs of work)", tid, task["kind"], "done" if body["ok"] else "failed", size_mb, worked)

    def report_finish(self, tid: int, body: dict) -> None:
        """نتیجه را به رایانهٔ اصلی می‌گوید.

        Tell the main PC the result. If it is restarting or busy (connection refused, 5xx) keep trying for PATIENCE seconds: the work
        was done and must not be lost because the answer arrived too early or the line was down."""
        start, pause = time.monotonic(), 2
        while True:
            try:
                r = self.server.call("POST", f"/api/worker/tasks/{tid}/finish", json_body=body, timeout=60)
                if r.status_code < 500:
                    return
                last = f"HTTP {r.status_code}"
            except ConnectionError as e:
                last = str(e)
            if time.monotonic() - start > PATIENCE:
                break
            time.sleep(pause)
            pause = min(30, pause * 2)
        log.warning("could not report task %s: %s", tid, last)

    def _room_loop(self) -> None:
        """هر دو ثانیه: اگر برنامهٔ همسایه نوبت دارد و جا می‌خواهد، مدلِ صدای بی‌کارِ ما بیرون می‌رود. / Give idle voice models back to the other program."""
        from instai.gpu.arbiter import ARBITER

        while not self.stop.wait(2.0):
            try:
                ARBITER.make_room()
            except Exception as e:  # noqa: BLE001 - housekeeping only
                log.debug("make room: %s", e)

    def _wait_for_sending(self, limit_s: float = 900) -> None:
        """پیش از بسته شدن منتظر می‌ماند فایل‌های در راه برسند. / Files still on their way arrive before the program closes."""
        end = time.time() + limit_s
        for _ in range(SEND_SLOTS):
            self._sending.acquire(timeout=max(0.1, end - time.time()))

    # ---- main loop
    def run_forever(self) -> None:
        """حلقهٔ اصلی: معرفی، برداشتنِ کار، اجرا؛ قطع شدن ⇐ صبرِ فزاینده و تلاشِ دوباره."""
        backoff = 3.0

        log.info("InstAI worker v%s (%s) ready; waiting for work from %s", read_version(), self.name, self.server.base)
        self.control.clear()
        threading.Thread(target=self._room_loop, daemon=True).start()
        while not self.stop.is_set():
            try:
                self.control.write()
                if self.control.should_quit():             # the neighbour program updates the code and starts the worker again
                    log.info("asked to close (an update is waiting)")
                    self.control.clear()
                    self._wait_for_sending()
                    self.exit_code = EXIT_UPDATE
                    return
                if time.time() - self.last_hello > HELLO_EVERY:
                    self.hello()
                    self.control.online, self.control.note = True, ""
                if self.control.paused():                  # held on the console of this PC: no new work, the site still sees the PC
                    self.stop.wait(3)
                    continue
                r = self.server.call("POST", "/api/worker/claim", json_body={"caps": getattr(self, "caps", None), "free_mb": getattr(self, "free_mb", None), "wait": 15},
                                     timeout=45)
                if r.status_code != 200:
                    raise ConnectionError(f"claim answered HTTP {r.status_code}" + (" (the main PC is busy; trying again)" if r.status_code == 503 else ""))
                task = r.json().get("task")
                backoff = 3.0
                if task:
                    self.execute(task)
            except AuthError as e:
                self.control.online, self.control.note = False, "the site no longer knows this PC; pair it again"
                log.error("the main PC rejected this worker (%s). It was removed or disabled; pair again (delete data/worker.json).", str(e)[:100])
                self.stop.wait(30)
            except ConnectionError as e:
                self.control.online, self.control.note = False, str(e)
                log.warning("%s; retrying in %.0fs", e, backoff)
                self.stop.wait(backoff)
                backoff = min(60.0, backoff * 1.6)
            except Exception:  # noqa: BLE001
                log.exception("agent loop error")
                self.stop.wait(5)


# ------------------------------------------------------------------ start-up

def config_path() -> Path:
    """مسیرِ فایلِ تنظیمِ کارگر (`<DATA_DIR>/worker.json`؛ روی رایانهٔ دوم DATA_DIR همان `data-worker` است)."""
    from django.conf import settings

    return Path(settings.DATA_DIR) / "worker.json"


def load_config() -> dict:
    """تنظیم را می‌خواند ({} اگر نیست)."""
    try:
        return json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict) -> None:
    """تنظیم را می‌نویسد."""
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg, indent=1), encoding="utf-8")


def normalise_server(s: str) -> str:
    """آدرسِ رایانهٔ اصلی را به شکلِ `http://host:port` تمیز می‌کند."""
    s = s.strip().rstrip("/")
    if not s.startswith("http"):
        s = "http://" + s
    if s.startswith("http://") and s.count(":") == 1:             # http://192.168.1.5 -> default worker port; https:// = یک سایت، درگاهِ خودش
        s += ":8766"
    return s


def pair_interactively(args) -> dict:
    """بارِ اول آدرس و کدِ جفت‌سازی را از کاربر می‌پرسد و جفت می‌شود."""
    print("\n  This PC is not paired with the main InstAI PC yet.")
    print("  On the main PC open InstAI > Workers > 'Show pairing code'. It shows an address and a code.\n")
    server = normalise_server(args.server or input("  Address of the main PC (for example 192.168.1.20:8766): "))
    code = args.code or input("  Pairing code (for example K7QX-93MF): ")
    name = args.name or input(f"  A name for this PC [{socket.gethostname()}]: ").strip() or socket.gethostname()
    info = {"agent": VERSION, "os": platform.platform(), "host": socket.gethostname()}
    res = Server(server).pair(code, name, info)
    cfg = {"server": server, "token": res["token"], "name": res["worker"]["name"]}
    save_config(cfg)
    print(f"\n  Paired as '{cfg['name']}'. The token is stored in {config_path()} (keep it private).\n")
    return cfg


def main(argv=None) -> int:
    """ورودیِ خط فرمان: تنظیم را می‌خواند (یا جفت می‌شود) و `Agent.run_forever` را اجرا می‌کند."""
    ap = argparse.ArgumentParser(description="InstAI worker agent")
    ap.add_argument("--server", default="")
    ap.add_argument("--code", default="")
    ap.add_argument("--name", default="")
    ap.add_argument("--reset", action="store_true", help="forget the pairing and pair again")
    args = ap.parse_args(argv)
    import django

    django.setup()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
    if args.reset:
        config_path().unlink(missing_ok=True)
    cfg = load_config()
    if not cfg.get("token"):
        try:
            cfg = pair_interactively(args)
        except (RuntimeError, ConnectionError, EOFError, KeyboardInterrupt) as e:
            print(f"\n  [!!] {e}")
            return 2
    from django.conf import settings

    only = OnlyOne(Path(settings.DATA_DIR))
    if not only.take():
        print("\n  [OK] The InstAI worker is already running on this PC.")
        return EXIT_ALREADY
    agent = Agent(Server(cfg["server"], cfg["token"]), Path(settings.DATA_DIR), cfg.get("name", socket.gethostname()))
    try:
        agent.run_forever()
    except KeyboardInterrupt:
        agent.stop.set()
    return agent.exit_code


if __name__ == "__main__":
    sys.exit(main())
