"""آنچه یک handler می‌بیند: `JobContext` با پیشرفت، لاگ، بازبینیِ لغو/مهلت، اجرای زیرفرایندِ قابل‌لغو و حسابِ ثانیه‌های GPU. هر handler فقط `ctx.progress(...)` و `ctx.check()` را صدا می‌زند و بقیه را کارگر انجام می‌دهد. استثناهای `JobCancelled`، `JobTimeout` و `JobDeferred` (کار را بی‌هزینه به صف برمی‌گرداند).

What a handler sees: progress, logs, cancellation/timeout checkpoints, cancellable subprocesses and GPU accounting."""
from __future__ import annotations

import subprocess
import threading
import time
from typing import Callable

from . import queue
from .models import Job

_LOCAL = threading.local()

# at most this much waiting (for a free GPU / a worker) is given back to one run of a job
MAX_WAIT_CREDIT = 7200


def current() -> "JobContext | None":
    """بافتِ کاری که این نخ اجرا می‌کند (بیرون از کار None).

    The context of the job this thread is running (None outside a job: tests, scripts, the settings test button).
    Providers use it to report what they are doing (tokens so far, sampler step, model and device) without every call site passing it along."""
    return getattr(_LOCAL, "ctx", None)


def set_current(ctx: "JobContext | None") -> None:
    """کارِ جاریِ این رشته را ثبت می‌کند تا کدهای ژرف‌تر (providers) بتوانند `report_live` را بدونِ پاس‌دادنِ ctx صدا بزنند."""
    _LOCAL.ctx = ctx


def report_live(**fields) -> None:
    """`ctx.live(...)`ِ کارِ در حال اجرا.

    ctx.live(...) of the running job; does nothing outside a job and never raises (reporting must not break the work)."""
    ctx = current()
    if ctx is not None:
        try:
            ctx.live(**fields)
        except Exception:  # noqa: BLE001
            pass


class JobCancelled(Exception):
    """بالا می‌رود وقتی مالک لغو را خواسته؛ کارگر کار را «لغو‌شده» ثبت می‌کند."""

    pass


class JobTimeout(Exception):
    """بالا می‌رود وقتی کار از مهلتِ خود (`timeout_sec`) گذشته است."""

    pass


class JobDeferred(Exception):
    """را یک handler (یا `JobContext.check` در پایانِ بازهٔ زمان‌بندی‌شده) بالا می‌برد تا بگوید کار باید دوباره در صف بنشیند و منتظر بماند.

    Raised by a handler (or `JobContext.check` at the end of a scheduled window) to say: this job cannot go on NOW but nothing is
    wrong - put it back in the queue. `run_after` is when to look again (None = soon, the queue's own pause); `count=False` marks a
    planned pause (the night window closed) rather than a broken thing. It never costs an attempt."""

    def __init__(self, reason: str, code: str = "scheduled", *, run_after=None, count: bool = True):
        """دلیل، کد، زمانِ بعدی و اینکه تلاش حساب شود یا نه را نگه می‌دارد."""
        super().__init__(reason)
        self.reason, self.code, self.run_after, self.count = reason, code, run_after, count


class JobContext:
    """ابزارِ دستِ handler: پیشرفت، لاگ، لغو، «در انتظار»، وضعیتِ زنده، زیرفرایند و ثانیه‌های GPU."""

    def __init__(self, job: Job, worker: str = "inline", lease_sec: int = 90):
        """کار، نامِ کارگر، مدتِ اجاره (lease) و مهلتِ کل را آماده می‌کند."""
        self.job = job
        self.worker = worker
        self.lease_sec = lease_sec
        self.payload = job.payload or {}
        self.deadline = time.time() + job.timeout_sec
        self._wait_since: float | None = None      # waiting("reason") pauses the job's clock
        self._wait_credit = 0.0
        self.gpu_seconds = 0.0
        self.vram_peak_mb = 0
        self._last_progress = 0.0
        self._live: dict = {}
        self._live_at = 0.0
        self._live_dirty = False
        self._live_lock = threading.Lock()

    # ---- checkpoints
    def check(self) -> None:
        """نقطهٔ بازبینی: اگر لغو خواسته شده `JobCancelled`، اگر مهلت گذشته `JobTimeout` و اگر کار بازهٔ زمانی دارد و بسته شده `JobDeferred`
        می‌اندازد. در حلقه‌های طولانی مرتب صدا بزنید.
        """
        if queue.is_cancel_requested(self.job.pk):
            raise JobCancelled()
        self._pause_clock()
        if time.time() > self.deadline:
            raise JobTimeout(f"job exceeded its timeout of {self.job.timeout_sec}s")
        if self.job.window:
            self._check_window()

    def _check_window(self) -> None:
        """کاری که فقط در یک بازه (دانلودِ زمان‌بندی‌شده) اجازهٔ اجرا دارد وقتی بازه بسته شد تمیز می‌ایستد.

        A job that may only run inside a window (a scheduled download) stops cleanly when the window closes; it resumes at the next opening."""
        from . import schedule

        if not schedule.in_window(self.job.window):
            raise JobDeferred("بازهٔ شبانه تمام شد؛ ادامه از بازهٔ بعدی (از همان‌جا که مانده بود).", "window",
                              run_after=schedule.next_window_start(self.job.window), count=False)

    def sleep(self, seconds: float) -> None:
        """به‌اندازهٔ ثانیه‌ها می‌خوابد ولی هر نیم‌ثانیه `check()` می‌کند تا لغو دیر نشود."""
        end = time.time() + seconds
        while time.time() < end:
            time.sleep(min(0.5, max(0.0, end - time.time())))
            self.check()

    # ---- reporting
    def progress(self, fraction: float, text: str = "") -> None:
        """پیشرفت (۰ تا ۱) و متنِ کوتاه را ثبت می‌کند (حداکثر هر ۰٫۳ ثانیه روی دیتابیس) و اجارهٔ کار را تمدید می‌کند."""
        self._pause_clock(waiting=False)       # progress means the work runs again (a worker took the task)
        now = time.time()
        if now - self._last_progress > 0.3 or fraction >= 1.0:
            self._last_progress = now
            queue.set_progress(self.job, fraction, text)
        queue.heartbeat(self.job, self.worker, self.lease_sec)

    def log(self, message: str, level: str = "info") -> None:
        """یک خطِ لاگ برای کار می‌نویسد."""
        queue.log_job(self.job, message, level)

    def log_t(self, code: str, level: str = "info", **params) -> None:
        """یک خط با «کد» و پارامتر (jobs/logtext.py) تا رابط آن را به زبانِ خودش بسازد.

        A line with a CODE and parameters (jobs/logtext.py): the report shows it in the interface language; the stored text is English."""
        from . import logtext

        queue.log_job(self.job, logtext.render(code, params, "en") or code, level, code=code, params=params)

    def log_bi(self, fa: str, en: str, level: str = "info") -> None:
        """خطی که از قبل به هر دو زبان هست.

        A line that exists in both languages already (e.g. a fallback warning)."""
        queue.log_job(self.job, en, level, code="bilingual", params={"fa": fa, "en": en})

    def log_note(self, note: str, level: str = "info") -> None:
        """یادداشتِ فنیِ انگلیسیِ خطِ تولید.

        A technical English pipeline note: shown in Persian when `logtext.NOTE_RULES` knows it, as it is otherwise."""
        from . import logtext

        fa = logtext.note_fa(note)
        if fa:
            self.log_bi(fa, note, level)
        else:
            self.log(note, level)

    def _pause_clock(self, waiting: bool | None = None) -> None:
        """زمانی را که کار منتظر بوده به مهلتش برمی‌گرداند (در کل حداکثر `MAX_WAIT_CREDIT`). `waiting`: True = انتظار آغاز/ادامه، False = پایان،
        None = همان حالتِ قبل.

        Move the deadline forward by the time spent waiting (bounded per run)."""
        now = time.time()
        since = self._wait_since
        if since is not None:
            credit = max(0.0, min(now - since, MAX_WAIT_CREDIT - self._wait_credit))
            self._wait_credit += credit
            self.deadline += credit
        if waiting is None:
            waiting = since is not None
        self._wait_since = now if waiting else None

    def waiting(self, reason: str) -> None:
        """دلیلِ «منتظرم» را ثبت می‌کند (مثلاً منتظر آزاد شدنِ GPU) و اجاره را تمدید می‌کند. تا دلیل خالی نشده ساعتِ مهلتِ کار می‌ایستد:
        منتظرِ کارتِ گرافیک بودن «کار کردن» نیست (نمونهٔ صدا بی آنکه اجرا شود با مهلتِ ۹۰۰ ثانیه می‌شکست)."""
        self._pause_clock(waiting=bool(reason))
        queue.set_waiting(self.job, reason)
        queue.heartbeat(self.job, self.worker, self.lease_sec)

    def live(self, force: bool = False, **fields) -> None:
        """به صفحهٔ صف می‌گوید همین حالا چه می‌گذرد (فاز، مدل، دستگاه، توکن، گام ...).

        Tell the queue screen what is happening right now: phase, model, device, gpu_pct, tokens, tps, step, steps, shot, shots ...
        A value of None removes a key. The database is written at most about once a second (a token stream calls this many times a
        second), except when the phase changes or `force` is set; `flush_live()` writes whatever is pending."""
        with self._live_lock:
            changed_phase = "phase" in fields and fields["phase"] != self._live.get("phase")
            for k, v in fields.items():
                if v is None:
                    self._live.pop(k, None)
                else:
                    self._live[k] = v
            now = time.time()
            if force or changed_phase or now - self._live_at >= 0.9:
                self._live_at, self._live_dirty = now, False
                snapshot = dict(self._live)
            else:
                self._live_dirty = True
                return
        queue.set_live(self.job, snapshot)

    def flush_live(self) -> None:
        """وضعیتِ زندهٔ جمع‌شده را (اگر تغییر کرده) روی کار می‌نویسد."""
        with self._live_lock:
            if not self._live_dirty:
                return
            self._live_at, self._live_dirty = time.time(), False
            snapshot = dict(self._live)
        queue.set_live(self.job, snapshot)

    def live_value(self, key: str, default=None):
        """یک مقدار از وضعیتِ زندهٔ جاری."""
        return self._live.get(key, default)

    def add_gpu_seconds(self, seconds: float, vram_peak_mb: int = 0) -> None:
        """ثانیه‌های استفادهٔ GPU و اوجِ VRAM را به حسابِ کار اضافه می‌کند."""
        self.gpu_seconds += seconds
        self.vram_peak_mb = max(self.vram_peak_mb, vram_peak_mb)

    # ---- helpers
    def run_cmd(self, cmd: list[str], *, cwd: str | None = None, on_line: Callable[[str], None] | None = None,
                timeout: float | None = None, env: dict | None = None) -> tuple[int, str]:
        """یک زیرپردازه را طوری اجرا می‌کند که قابلِ لغو بماند.

        Run a subprocess that stays cancellable: killed on cancel/timeout. Returns (returncode, combined output tail)."""
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                             creationflags=flags, env=env)
        tail: list[str] = []

        def reader():
            """خروجیِ زیرفرایند را خط‌به‌خط می‌خواند، ۶۰ خطِ آخر را نگه می‌دارد و به `on_line` می‌دهد."""
            for line in p.stdout:  # type: ignore[union-attr]
                tail.append(line.rstrip())
                del tail[:-60]
                if on_line:
                    try:
                        on_line(line.rstrip())
                    except Exception:  # noqa: BLE001
                        pass

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        end = time.time() + (timeout or 10 ** 9)
        try:
            while p.poll() is None:
                time.sleep(0.25)
                self.check()
                if time.time() > end:
                    raise JobTimeout("command timed out")
        except BaseException:
            p.kill()
            raise
        finally:
            t.join(timeout=2)
        return p.returncode, "\n".join(tail)
