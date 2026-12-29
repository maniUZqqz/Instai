"""کارگرِ صف: کارها را از صفِ دیتابیس برمی‌دارد و handlerشان را اجرا می‌کند. `execute` یک کار را با اجاره (lease)، ضربان، مهلت، لغو، تلاشِ دوباره و «انتظارِ بی‌هزینه» اجرا می‌کند؛ `WorkerRunner` چند خطِ cpu/net/gpu و «تیک»های نگهداریِ پس‌زمینه (گزارش، آزاد کردنِ VRAM، نمونه‌تصویر سبک‌ها، بررسیِ نسخه) را می‌گرداند. فراخوان: `manage.py run_worker` (START.bat).

The worker: claims jobs from the DB queue and runs their handlers.

Lanes: one GPU lane (GPU jobs are serialised; the arbiter does the unload/load switching) and N CPU/network lanes that run
ffmpeg, Piper, file work and API calls in parallel. Started by START.bat as `manage.py run_worker`.
"""
from __future__ import annotations

import logging
import os
import socket
import threading
import time
import traceback

from django.db import close_old_connections, connections
from django.utils import timezone

from instai.providers.base import ProviderError

from . import queue
from .context import JobCancelled, JobContext, JobDeferred, JobTimeout, set_current
from .models import Job, Worker
from instai.core import lightmode, memory

from .registry import HANDLERS, load_handlers

log = logging.getLogger("instai.worker")
LEASE_SEC = 90


def execute(job: Job, worker: str = "inline") -> str:
    """یک کارِ برداشته‌شده را تا وضعِ پایانی اجرا می‌کند.

    Run one claimed job to its end state. Returns the resulting status. Never raises."""
    load_handlers()
    ctx = JobContext(job, worker, LEASE_SEC)
    started_ts = time.time()
    fn = HANDLERS.get(job.kind)
    stop = threading.Event()

    def beat():  # keeps the lease alive during long, silent steps (an LLM call can take minutes)
        """رشتهٔ ضربان: تا پایانِ کار هر یک‌سومِ اجاره، اجارهٔ کار را تمدید می‌کند (چون یک گامِ ساکت مثل LLM دقیقه‌ها طول می‌کشد)."""
        while not stop.wait(LEASE_SEC / 3):
            try:
                queue.heartbeat(job, worker, LEASE_SEC)
            except Exception:  # noqa: BLE001
                pass
            finally:
                close_old_connections()

    t = threading.Thread(target=beat, daemon=True)
    t.start()
    set_current(ctx)          # providers report live progress (tokens, sampler step, model, device) through it
    try:
        if fn is None:
            return queue.fail(job, f"no handler for job kind {job.kind}", retryable=False, code="no_handler")
        queue.log_job(job, f"started (attempt {job.attempts}/{job.max_attempts}) by {worker}", dedupe=True, code="started",
                      params={"attempt": job.attempts, "max": job.max_attempts, "worker": worker})
        ctx.check()
        if lightmode.disk_is_low():
            return queue.defer(job, lightmode.DISK_FA, "disk_low", delay=300)
        result = fn(ctx) or {}
        queue.complete(job, result, ctx.gpu_seconds)
        if ctx.vram_peak_mb:
            Job.objects.filter(pk=job.pk).update(result={**result, "vram_peak_mb": ctx.vram_peak_mb})
        _after_success(job)
        return Job.SUCCEEDED
    except JobCancelled:
        queue.mark_cancelled(job)
        _on_cancel(job)
        return Job.CANCELLED
    except JobTimeout as e:
        return queue.fail(job, str(e), retryable=True, code="timeout")
    except JobDeferred as e:                # planned pause (the night window closed) or a wait the handler asked for
        return queue.defer(job, e.reason, e.code, run_after=e.run_after, count=e.count)
    except ProviderError as e:
        wcode = queue.wait_code_of(e)
        if wcode:                           # a computer / service is not there (yet): wait, do not fail (queue.py)
            since = None if time.time() - started_ts > 120 else job.waiting_since   # long real work before the wait: a new wait
            return queue.defer(job, queue.wait_reason_text(wcode, e.fa), wcode, since=since)
        return queue.fail(job, e.user_text(), retryable=e.retryable, code=e.code)
    except Exception as e:  # noqa: BLE001 - a handler bug must not kill the worker
        from instai.agents.runner import AgentError
        from instai.core.errors import DomainError

        if isinstance(e, AgentError):
            return queue.fail(job, f"{e} :: " + "; ".join(e.errors[:5]), retryable=True, code=e.code)
        if isinstance(e, DomainError):
            return queue.fail(job, str(e.detail), retryable=False, code=e.code)
        log.exception("job %s crashed", job.pk)
        return queue.fail(job, f"{type(e).__name__}: {e}\n{traceback.format_exc()[-1500:]}", retryable=True, code="crash")
    finally:
        stop.set()
        try:
            ctx.flush_live()
        except Exception:  # noqa: BLE001
            pass
        set_current(None)
        final = Job.objects.filter(pk=job.pk).values_list("status", flat=True).first()
        if final == Job.FAILED:
            _on_final_failure(job)


def _after_success(job: Job) -> None:
    """یک گامِ تولیدِ تمام‌شده به خطِ لوله می‌گوید بعد چه بشود؛ بعد از موفق‌شدنِ کار انجام می‌شود.

    A finished production step lets the pipeline decide what comes next. Done AFTER the job is marked succeeded, so two
    steps finishing at the same moment cannot both see the other as 'still running' (which would stall the episode)."""
    if (job.kind in ("prod.keyframes", "prod.tts", "prod.clips") or (job.kind == "remotion.render" and (job.payload or {}).get("shot_id")) or _planned_sound(job)) and job.episode_id:
        _advance(job)


def _planned_sound(job: Job) -> bool:
    """آیا این کار، ساختِ صداهای طراحی‌شده در دلِ تولیدِ قسمت است؟ (کارِ دستیِ «ساختِ صدا» در پیلودش `mode` ندارد و خطِ تولید را جلو نمی‌برد.)"""
    return job.kind == "audio.generate" and bool((job.payload or {}).get("mode"))


def _advance(job: Job) -> None:
    """از خطِ تولید می‌خواهد گامِ بعدیِ قسمتِ این کار را در صف بگذارد."""
    from instai.production import pipeline
    from instai.story.models import Episode

    ep = Episode.objects.filter(pk=job.episode_id).first()
    if ep:
        try:
            pipeline.advance(ep, (job.payload or {}).get("mode", "final"))
        except Exception:  # noqa: BLE001
            log.exception("advance after job %s failed", job.pk)


def _on_cancel(job: Job) -> None:
    """یک کارِ تولیدِ لغوشده قسمت را همان‌جا که بود می‌گذارد (چیزی دور ریخته نمی‌شود).

    A cancelled production job leaves the episode where it was (nothing is thrown away)."""


def _on_final_failure(job: Job) -> None:
    """کارهای تولیدی که برای همیشه شکست می‌خورند قسمتشان را به `failed` می‌برند (تلاشِ دوباره از همان‌جا ادامه می‌دهد).

    Production jobs that fail for good move their episode to `failed` (retry resumes there); story jobs just report.
    The designed sounds are an extra: their failure lets the episode go on without them."""
    if _planned_sound(job) and job.episode_id:
        from instai.production.models import MixTrack

        MixTrack.objects.filter(pk__in=(job.payload or {}).get("track_ids") or [], status__in=("planned", "generating")).update(status="failed", error="the sound job failed")
        _advance(job)
        return
    if (job.kind.startswith("prod.") or (job.kind == "remotion.render" and (job.payload or {}).get("shot_id"))) and job.episode_id:
        from instai.story import services
        from instai.story.models import Episode

        ep = Episode.objects.filter(pk=job.episode_id).first()
        if ep:
            err = Job.objects.filter(pk=job.pk).values_list("error", flat=True).first() or "job failed"
            try:
                services.fail_episode(ep, err[:300])
            except Exception:  # noqa: BLE001
                pass


# ------------------------------------------------------------------ the 30-second automation tick
# Every step runs on its own: one that raises must not skip the ones after it (it used to: one shared try/except meant a broken
# `automation.tick()` stopped the GPU-memory release and the style samples every 30 s, with nothing in the UI). The last error of each
# step is kept on the worker's row and the Monitor page names the step (`TICK_LABELS`, fa + en).
TICK_LABELS = {
    "reap": ("آزاد کردن کارهای رهاشده", "Releasing abandoned tasks"),
    "automation": ("خودکارسازی صفحه‌ها", "Page automation"),
    "health": ("سنجش رایانه‌های کارگر", "Worker PC check"),
    "report": ("گزارش و پاک‌سازی سابقه", "Report housekeeping"),
    "vram": ("آزاد کردن حافظهٔ کارت گرافیک", "Releasing GPU memory"),
    "styles": ("نمونه‌تصویر سبک‌ها", "Style sample pictures"),
    "scripting": ("بازگرداندن فیلم‌نامه‌های گیرکرده", "Recovering stuck scripts"),
    "update": ("بررسی نسخهٔ تازه", "Checking for a new version"),
}


def tick_steps() -> list[tuple[str, object]]:
    """`(کلید، تابع)` به ترتیب؛ گام‌های خودکارسازیِ تیکِ کارگر.

    (key, callable) in order. Imports happen inside each callable so a broken module only fails its own step."""
    def reap():
        """کارهای کارگرانِ مرده را به صف برمی‌گرداند (`workers.reap_expired`)."""
        from instai.jobs import workers

        workers.reap_expired()

    def automation_tick():
        """یک «تیک» ِ خودکارسازیِ تولید (`production/automation.tick`)."""
        from instai.production import automation

        automation.tick()

    def health():
        """سلامتِ کارگرها را می‌سنجد (`automation.check_worker_health`)."""
        from instai.production import automation

        automation.check_worker_health()

    def report_maintain():
        """گزارشِ کارکرد را نگهداری می‌کند: نشست‌های ساکت را می‌بندد و ردیف‌های قدیمی را می‌تراشد (`ops/report.maintain`)."""
        from instai.ops import report

        report.maintain()                                       # close silent sessions, thin and delete old report rows (at most every 10 minutes)

    def vram():
        """وقتی مدتی کارِ GPU نیست حافظهٔ ComfyUI را برای برنامه‌های دیگر آزاد می‌کند (`gpu/coexist.release_idle`)."""
        from instai.gpu import coexist

        coexist.release_idle()                                  # no GPU work for a while: give ComfyUI's VRAM back to the other programs on this PC

    def styles():
        """نمونه‌تصویرهای واقعیِ سبک‌ها را خودکار در شبِ بی‌کاری در صف می‌گذارد (`styles/previews.auto_queue`)."""
        if lightmode.is_connected():                            # سیستمِ پردازش مالِ کارِ مشتری است (و با برنامهٔ دیگر مشترک)، نه نمونه‌های خودکار
            return
        from instai.styles import previews

        previews.auto_queue()                                   # real sample pictures of the styles, by themselves, in the night window, once ComfyUI is ready

    def scripting():
        """قسمتی را که «در حال نوشتنِ فیلم‌نامه» است ولی کاری ندارد ترمیم می‌کند (`story/services.heal_stuck_scripting`)."""
        from instai.story import services

        services.heal_stuck_scripting()                         # an episode that says "writing the script" with no script job left

    def update_check():
        """در بازهٔ بی‌کاریِ شب بررسی می‌کند نسخهٔ تازهٔ InstAI هست یا نه (`ops/update.night_check`)."""
        from instai.ops import update

        update.night_check()                                    # in the idle night window: is there a newer InstAI? (the badge in the top bar)

    return [("reap", reap), ("automation", automation_tick), ("health", health), ("report", report_maintain), ("vram", vram),
            ("styles", styles), ("scripting", scripting), ("update", update_check)]


def run_tick_steps(steps) -> dict[str, str]:
    """هر گام را اجرا می‌کند، هرچه بقیه بکنند.

    Run every step, whatever the others do. Returns {key: error text} for the ones that raised (empty = all fine)."""
    errors: dict[str, str] = {}
    for key, fn in steps:
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - automation must never take the worker down, nor skip the next step
            log.warning("automation step %s failed: %s", key, e, exc_info=True)
            errors[key] = f"{type(e).__name__}: {e}"
    return errors


class WorkerRunner:
    """اجراکنندهٔ کارگر: چند «خط» (رشته) برای کارهای cpu/net و یک خط برای gpu که کار برمی‌دارند، اجرا می‌کنند و ضربان و «تیک»های نگهداری را می‌زنند."""

    def __init__(self, name: str | None = None, cpu_lanes: int = 2, gpu_lanes: int = 1, poll: float = 1.0):
        """نامِ کارگر (hostname-pid)، تعدادِ خط‌ها و فاصلهٔ سرکشی را نگه می‌دارد."""
        self.name = name or f"{socket.gethostname()}-{os.getpid()}"
        self.cpu_lanes, self.gpu_lanes, self.poll = cpu_lanes, gpu_lanes, poll
        self.stop_event = threading.Event()
        self.threads: list[threading.Thread] = []

    def run_once(self, resources=("cpu", "net", "gpu")) -> bool:
        """حداکثر یک کار را برمی‌دارد و اجرا می‌کند (آزمون‌ها و `manage.py run_worker --once`).

        Claim and run at most one job (tests and `manage.py run_worker --once`)."""
        job = queue.claim(self.name, tuple(resources), LEASE_SEC)
        if not job:
            return False
        execute(job, self.name)
        return True

    def drain(self, max_jobs: int = 200, resources=("cpu", "net", "gpu")) -> int:
        """کارهای آمادهٔ صف را (تا `max_jobs`) پشتِ هم اجرا می‌کند و تعدادشان را برمی‌گرداند (برای `--once` و آزمون)."""
        n = 0
        while n < max_jobs and self.run_once(resources):
            n += 1
        return n

    def _lane(self, resources: tuple[str, ...], label: str) -> None:
        """حلقهٔ یک خط: مرتب اتصال‌های قدیمی را می‌بندد، تیکِ ضربان/نگهداری می‌زند و کارِ بعدی را برمی‌دارد و اجرا می‌کند."""
        tick = 0
        while not self.stop_event.is_set():
            try:
                close_old_connections()
                if tick % 10 == 0:
                    queue.reap_expired()
                tick += 1
                if self.run_once(resources):
                    memory.trim()                         # حافظهٔ آزادشدهٔ کارِ بزرگ به سیستم برمی‌گردد (سرورِ کم‌حافظه)
                else:
                    self.stop_event.wait(self.poll)
            except Exception:  # noqa: BLE001
                log.exception("lane %s error", label)
                self.stop_event.wait(3)
        connections.close_all()

    def _heartbeat_row(self) -> None:
        """ردیفِ `Worker` را (pid، آخرین دیدار، کارهای جاری) به‌روز می‌کند."""
        row, _ = Worker.objects.get_or_create(name=self.name)
        info = {**(row.info or {}), "cpu_lanes": self.cpu_lanes, "gpu_lanes": self.gpu_lanes}          # keeps `tick_errors` (see _record_tick_errors)
        Worker.objects.filter(pk=row.pk).update(pid=os.getpid(), last_seen=timezone.now(), info=info)
        running = list(Job.objects.filter(lease_owner=self.name, status=Job.RUNNING).values_list("pk", flat=True))
        Worker.objects.filter(pk=row.pk).update(current_jobs=running)
        try:                  # the report: this PC is online (session), resource sample about once a minute
            from instai.ops import report
            from instai.version import read_version

            report.record_heartbeat(report.LOCAL, stats_fn=report.local_stats, version=read_version(), info={"host": socket.gethostname()})
        except Exception:  # noqa: BLE001
            log.debug("report heartbeat failed", exc_info=True)

    def _automation_tick(self) -> None:
        """گام‌های نگهداری را اجرا و خطاهایشان را ثبت می‌کند؛ یک گامِ خراب بقیه را متوقف نمی‌کند."""
        errors = run_tick_steps(tick_steps())
        self._record_tick_errors(errors)

    def _record_tick_errors(self, errors: dict[str, str]) -> None:
        """آخرین خطای هر گامِ خودکارسازی را روی ردیفِ این کارگر (`info.tick_errors`) نگه می‌دارد تا صفحهٔ «مانیتور» نشانش دهد.

        Keep the last error of each automation step on this worker's row (`info.tick_errors`) so the Monitor page can say which one is broken."""
        try:
            row = Worker.objects.filter(name=self.name).first()
            if not row:
                return
            info = dict(row.info or {})
            old = info.get("tick_errors") or {}
            now = timezone.now().isoformat()
            new = {k: {"at": (old.get(k) or {}).get("at") or now, "error": v[:400]} for k, v in errors.items()}
            if new != old:
                info["tick_errors"] = new
                Worker.objects.filter(pk=row.pk).update(info=info)
        except Exception:  # noqa: BLE001 - reporting a problem must not become one
            log.debug("could not record the tick errors", exc_info=True)

    def _ensure_gpu_lanes(self) -> None:
        """برای هر دستگاهِ قابل‌استفاده یک خطِ GPU می‌سازد.

        One GPU lane per usable device: this PC plus every enabled paired worker (up to 2 extra). A lane only waits for a free device."""
        try:
            from instai.jobs.models import WorkerNode

            want = self.gpu_lanes + min(2, WorkerNode.objects.filter(enabled=True).count())
        except Exception:  # noqa: BLE001
            return
        have = sum(1 for t in self.threads if t.name.startswith("gpu-lane"))
        for i in range(have, want):
            t = threading.Thread(target=self._lane, args=(("gpu",), f"gpu{i}"), daemon=True, name=f"gpu-lane-{i}")
            self.threads.append(t)
            t.start()

    def run_forever(self) -> None:
        """handlerها را بار می‌کند، کارهای رهاشده را به صف برمی‌گرداند، خط‌ها را به‌صورت رشته راه می‌اندازد و تا توقف (Ctrl+C یا STOP.bat) می‌ماند."""
        memory.limit_arenas()                 # پیش از ساختنِ نخ‌ها
        load_handlers()
        from instai.version import read_version

        log.info("InstAI worker v%s %s starting: %d cpu lanes, %d gpu lane(s)", read_version(), self.name, self.cpu_lanes, self.gpu_lanes)
        reaped = queue.reap_expired()
        if reaped:
            log.info("re-queued %d job(s) left by a previous worker", reaped)
        for i in range(self.gpu_lanes):
            self.threads.append(threading.Thread(target=self._lane, args=(("gpu",), f"gpu{i}"), daemon=True, name=f"gpu-lane-{i}"))
        for i in range(self.cpu_lanes):
            self.threads.append(threading.Thread(target=self._lane, args=(("cpu", "net"), f"cpu{i}"), daemon=True))
        for t in self.threads:
            t.start()
        try:
            last_tick = 0.0
            while not self.stop_event.is_set():
                close_old_connections()
                self._heartbeat_row()
                self._ensure_gpu_lanes()
                if time.time() - last_tick >= 30:               # automation levels, budgets, render windows, publication schedule, worker health
                    last_tick = time.time()
                    self._automation_tick()
                self.stop_event.wait(5)
        except KeyboardInterrupt:
            log.info("stopping ...")
        finally:
            self.stop_event.set()
            for t in self.threads:
                t.join(timeout=5)
            Worker.objects.filter(name=self.name).update(last_seen=None)
