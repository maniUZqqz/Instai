"""مسیردهیِ کارهای GPU به یک دستگاه: همین رایانه یا رایانهٔ دومِ جفت‌شده. `run_task` نامزدها را (توان، VRAM، مشغول بودن، سرعتِ اندازه‌گیری‌شده) می‌سنجد و یکی را انتخاب می‌کند؛ `fan_out` چند کار را موازی روی چند دستگاه پخش می‌کند. هرگز مستقیم سراغ ComfyUI نروید: همیشه از اینجا.

Routing of GPU tasks to a device: this PC or a paired worker PC.

* Each PC has its OWN GPU arbiter (VRAM does not pool): at most one heavy task per GPU. This PC's arbiter is `gpu.arbiter.ARBITER`;
  a worker PC's agent runs its own.
* A task names the capabilities it needs (`comfy:<workflow>`, `voice:moss` ...) and the free VRAM it wants. Only devices that have the
  capabilities and the VRAM are candidates; an idle one wins, the faster one (measured average seconds per task kind) first, this PC
  first on a tie. If every candidate is busy the task waits ("waiting for a free GPU") - that is how two shots, two episodes or two
  different shot types run on both GPUs at once.
* A remote task is a `RemoteTask` row pinned to the chosen worker; the worker pulls it over HTTP, uploads its output files and finishes.
  If the worker fails or disappears, the task falls back to this PC (when this PC can do it).
"""
from __future__ import annotations

import itertools
import contextlib
import logging
import shutil
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from instai.core import lightmode, settings_store
from instai.jobs import queue
from instai.providers.base import ProviderError

from . import capabilities, executors
from .arbiter import ARBITER

log = logging.getLogger("instai.compute")
ONLINE_SECONDS = 45
LOCAL = "local"
CPU_ONLY = frozenset({"video.guard", "image.move", "image.action", "remotion.run"})
_CAP_CACHE: dict = {"at": 0.0, "value": None}
_RESERVED: dict[str, int] = {}          # device name -> tasks that were handed to it and have not finished (set atomically with the choice)
_RESERVE_LOCK = threading.Lock()
_WAITING: dict[int, tuple[int, frozenset, str | None]] = {}      # tasks that wait for a device: token -> (priority, the devices it could use, what it loads); tokens grow
_ARRIVALS = itertools.count()
#: چه مدلی الان در حافظهٔ هر کارت است: نامِ دستگاه -> (ساکن، شروعِ این رشته، پایانِ آخرین کار، اولویتِ آن). عوض کردنِ مدل یک تا دو دقیقه می‌برد؛ یک در میان شدنِ «یک عکس، یک جملهٔ گفتار»
#: وقتِ کارت را چند برابر می‌کرد، پس کارهای هم‌مدل پشتِ هم می‌آیند، ولی نه بیشتر از STREAK_MAX_S تا کارِ دیگر هم نوبت بگیرد.
_STREAK: dict[str, tuple[str, float, float, int]] = {}
STREAK_MAX_S = 900.0
STREAK_GRACE_S = 4.0            # the next line of the same job is asked for a moment after the last one ended


def tasks_root() -> Path:
    """پوشهٔ کارهای موقتِ GPU (`data/tasks`)."""
    p = Path(settings.DATA_DIR) / "tasks"
    p.mkdir(parents=True, exist_ok=True)
    return p


def task_dir(task_id: int) -> Path:
    """پوشهٔ یک کارِ راه‌دور (ورودی‌ها در in/ و خروجی‌ها در out/)."""
    return tasks_root() / str(task_id)


@dataclass
class Candidate:
    """یک دستگاهِ نامزد (نام، محلی بودن، مشغول بودن، حافظهٔ آزاد، سرعتِ تخمینی)."""

    name: str
    local: bool
    busy: bool
    free_mb: int
    total_mb: int
    speed: float | None = None          # average seconds of this kind of task on that PC (None = unknown)
    worker_id: int | None = None


@dataclass
class TaskResult:
    """نتیجهٔ یک کارِ GPU: فایل‌های خروجی، دیکشنریِ نتیجه، دستگاهِ اجراکننده و ثانیه."""

    files: list[Path]
    result: dict
    device: str
    seconds: float
    _dir: Path | None = None
    attempts: list[str] = field(default_factory=list)

    def file(self, name: str) -> Path | None:
        """فایلِ خروجی با نامِ داده‌شده یا None."""
        return next((f for f in self.files if f.name == name), None)

    def of_kind(self, *suffixes: str) -> list[Path]:
        """فایل‌های خروجی با یکی از پسوندهای داده‌شده."""
        return [f for f in self.files if f.suffix.lower() in suffixes]

    def cleanup(self) -> None:
        """پوشهٔ موقتِ نتیجه را پاک می‌کند."""
        if self._dir:
            shutil.rmtree(self._dir, ignore_errors=True)


def local_caps(max_age: float = 15.0) -> dict:
    """توان‌های همین رایانه با کشِ ۱۵ ثانیه‌ای؛ خطا ⇐ توانِ خالی (تشخیص هرگز رندر را نمی‌شکند)."""
    if time.time() - _CAP_CACHE["at"] > max_age or _CAP_CACHE["value"] is None:
        try:
            _CAP_CACHE.update(at=time.time(), value=capabilities.local_capabilities())
        except Exception:  # noqa: BLE001 - detection must never break a render
            _CAP_CACHE.update(at=time.time(), value={"caps": [], "vram_total_mb": 0, "vram_free_mb": 0})
    return _CAP_CACHE["value"]


def _speed_key(kind: str, payload: dict) -> str:
    """کلیدِ ثبتِ سرعت: نامِ گردش‌کار یا موتور یا نوعِ کار."""
    return payload.get("workflow") or payload.get("engine") or kind


def local_speed(key: str) -> float | None:
    """میانگینِ ثانیهٔ اجرای این کلید روی همین رایانه (یا None)."""
    return ((settings_store.get_setting("device_speed.local") or {}).get(key) or {}).get("avg")


def record_speed(device: str, worker_id: int | None, key: str, seconds: float) -> None:
    """میانگینِ متحرکِ (آخرین ~۵ اجرا بیشترین وزن) مدتِ یک نوع کار روی یک دستگاه.

    Running average (last ~5 runs weigh most) of how long a kind of task takes on a device: the router's measured speed."""
    def upd(d: dict) -> dict:
        """میانگینِ متحرکِ ۵ تایی را با زمانِ تازه به‌روز می‌کند."""
        row = d.get(key) or {"avg": seconds, "n": 0}
        n = min(row["n"] + 1, 5)
        row = {"avg": round(row["avg"] + (seconds - row["avg"]) / n, 2), "n": n}
        return {**d, key: row}
    if device == LOCAL:
        settings_store.set_setting("device_speed.local", upd(settings_store.get_setting("device_speed.local") or {}))
    elif worker_id:
        from instai.jobs.models import WorkerNode

        w = WorkerNode.objects.filter(pk=worker_id).first()
        if w:
            m = dict(w.measured or {})
            m["avg"] = upd(m.get("avg") or {})
            WorkerNode.objects.filter(pk=w.pk).update(measured=m)


_DEVICE_LOCK = threading.Lock()


def _note_device(ctx, device: str, seconds: float) -> None:
    """روی کار ثبت می‌کند کدام رایانه چند ثانیه از کارِ GPUاش را انجام داد (عددهای هر رایانهٔ گزارش).

    Remember on the job which computer did how many seconds of its GPU work (the report's per-computer numbers). Never raises."""
    try:
        from instai.jobs.models import Job

        pk = ctx.job.pk
        with _DEVICE_LOCK:
            row = dict(Job.objects.filter(pk=pk).values_list("devices", flat=True).first() or {})
            row[device] = round(float(row.get(device, 0)) + max(0.0, seconds), 2)
            top = max(row, key=lambda k: row[k])
            Job.objects.filter(pk=pk).update(devices=row, node="" if top == LOCAL else top)
    except Exception:  # noqa: BLE001 - accounting must never break the work
        log.debug("could not note the device", exc_info=True)


def waiting_workers(needs: list[str], vram_mb: int) -> list:
    """رایانه‌های کارگرِ جفت‌شده و فعال که می‌توانند این کار را بکنند ولی الان خاموش‌اند (بر پایهٔ آنچه آخرین بار گزارش دادند).

    Paired, enabled worker PCs that could do this task but are offline right now (judged by what they reported the last time they were
    online), or that are on and lost the tool only a few minutes ago (`blinking`). The job waits for them instead of failing."""
    from instai.jobs.models import WorkerNode

    out = []
    for w in WorkerNode.objects.filter(enabled=True):
        gone = blinking(w)
        if not all(n in (w.capabilities or []) or n in gone for n in needs):
            continue
        if vram_mb and w.vram_total_mb and w.vram_total_mb < vram_mb:
            continue
        if any(n in gone for n in needs) or is_paused(w) or not is_online(w):
            out.append(w)
    return out


def is_online(w) -> bool:
    """آیا این کارگر همین تازگی پیام داده است؟"""
    return bool(w.last_seen) and (timezone.now() - w.last_seen).total_seconds() < ONLINE_SECONDS


def blinking(w) -> set[str]:
    """توان‌هایی که تا چند دقیقه پیش روی این رایانه بود و حالا گزارش نمی‌شود (jobs/workers.just_had)؛ مثلاً مدلِ متن وسطِ بار شدن."""
    from instai.jobs.workers import FADES_SECONDS

    now = time.time()
    return {c for c, t in ((w.info or {}).get("had") or {}).items() if now - float(t) < FADES_SECONDS and c not in (w.capabilities or [])}


def is_paused(w) -> bool:
    """آیا صاحبِ آن رایانه عامل را روی کنسولِ خودش مکث کرده است؟ عامل در معرفی‌اش می‌گوید (`info.paused`، remote/control.py)؛ خاموش که شد دیگر معتبر نیست."""
    return bool((w.info or {}).get("paused")) and bool(w.last_seen) and (timezone.now() - w.last_seen).total_seconds() < ONLINE_SECONDS


def online_workers():
    """کارگرهای فعال که اخیراً دیده شده‌اند."""
    from instai.jobs.models import WorkerNode

    return WorkerNode.objects.filter(enabled=True, last_seen__gte=timezone.now() - timedelta(seconds=ONLINE_SECONDS))


def worker_busy(w) -> bool:
    """True اگر برای این کارگر کارِ راه‌دورِ در صف یا در حال اجرا هست."""
    from instai.jobs.models import RemoteTask

    return RemoteTask.objects.filter(target_worker=w, status__in=(RemoteTask.QUEUED, RemoteTask.RUNNING)).exists()


def candidates(kind: str, payload: dict, *, needs: list[str], vram_mb: int, local_ok: bool = True, remote_ok: bool = True,
               exclude: tuple[str, ...] = ()) -> list[Candidate]:
    """فهرستِ دستگاه‌هایی (این رایانه و کارگرها) که توان و VRAM لازم را دارند."""
    key = _speed_key(kind, payload)
    out: list[Candidate] = []
    if local_ok and LOCAL not in exclude and not lightmode.is_connected():      # سایت خودش کارت ندارد و پردازنده‌اش هم برای این کارها نیست
        lc = local_caps()
        if all(n in lc["caps"] for n in needs) and (not vram_mb or not lc["vram_total_mb"] or lc["vram_total_mb"] >= vram_mb):
            out.append(Candidate(LOCAL, True, ARBITER.busy or _RESERVED.get(LOCAL, 0) > 0, lc["vram_free_mb"], lc["vram_total_mb"], local_speed(key)))
    if remote_ok:
        for w in online_workers():
            if w.name in exclude or is_paused(w) or not all(n in (w.capabilities or []) for n in needs):
                continue
            if vram_mb and w.vram_total_mb and w.vram_total_mb < vram_mb:
                continue
            free = w.vram_free_mb or w.vram_total_mb
            # کارتِ پر یعنی «مشغول» فقط وقتی رایانهٔ دیگری هم برای انتخاب هست. سایتِ وصل‌شده انتخابِ دیگری ندارد: همان رایانه پیش از کار مدلِ مانده در حافظه را
            # بیرون می‌کند و نوبتِ برنامهٔ همسایه را هم خودش نگه می‌دارد (arbiter و gpu_turn). پیش از این، هر عکس پس از یک متن ۵ دقیقه بی‌دلیل منتظرِ خالی شدنِ مدلِ متن می‌ماند.
            # A full card means "busy" only while there is another PC to choose; a connected site lets the PC itself make room and take its turn.
            full = bool(vram_mb) and bool(w.vram_total_mb) and free < vram_mb * 0.9 and not w.current_task and not lightmode.is_connected()
            busy = worker_busy(w) or _RESERVED.get(w.name, 0) > 0 or full
            out.append(Candidate(w.name, False, busy, free, w.vram_total_mb, ((w.measured or {}).get("avg") or {}).get(key, {}).get("avg"), w.pk))
    return out


def choose(cands: list[Candidate]) -> Candidate | None:
    """از بینِ نامزدهای بی‌کار یکی را انتخاب می‌کند: سریع‌ترِ شناخته‌شده؛ وگرنه محلی را ترجیح می‌دهد."""
    idle = [c for c in cands if not c.busy]
    if not idle:
        return None
    known = [c for c in idle if c.speed is not None]
    if len(known) == len(idle) and len(idle) > 1:
        return sorted(idle, key=lambda c: (c.speed, not c.local))[0]
    return sorted(idle, key=lambda c: (not c.local,))[0]          # unknown speeds: this PC first, the other PC takes the next task


def _someone_first(token: int, device: str) -> bool:
    """آیا این کار باید برای همین دستگاه صبر کند؟ ترتیب: مهم‌تر، بعد هم‌مدل با آنچه در کارت است، بعد زودتر آمده. هر رشته خودش هر ثانیه نگاه می‌کند، پس بی این سنجش هر که زودتر
    بیدار می‌شد نوبت را می‌برد: آزمونِ خودکارِ پس‌زمینه جلوی فیلمِ صاحبِ سایت می‌افتاد. زیرِ `_RESERVE_LOCK` صدا زده می‌شود.

    More important work first, then work for the model that is already loaded, then the order of arrival."""
    mine = _WAITING.get(token)
    if mine is None:
        return False
    now, last = time.time(), _STREAK.get(device)
    in_streak = last is not None and now - last[1] < STREAK_MAX_S

    def swaps(occupant: str | None) -> bool:
        """آیا این کار مدلِ کارت را وسطِ یک رشته عوض می‌کند؟"""
        return in_streak and occupant is not None and occupant != last[0]

    def rank(t: int, row: tuple) -> tuple:
        """جای یک کار در صف."""
        return (-row[0], swaps(row[2]), t)

    if swaps(mine[2]) and now - last[2] < STREAK_GRACE_S and mine[0] <= last[3]:
        return True                                       # the job that loaded this model is about to ask for its next piece
    return any(rank(t, row) < rank(token, mine) for t, row in _WAITING.items() if t != token and device in row[1])


def _note_streak(device: str, occupant: str | None, began: float, priority: int) -> None:
    """پس از هر کار: چه مدلی در کارت ماند و از کِی."""
    if occupant is None:
        return
    with _RESERVE_LOCK:
        last = _STREAK.get(device)
        _STREAK[device] = (occupant, last[1] if last and last[0] == occupant else began, time.time(), priority)


def paired_can(capability: str) -> bool:
    """آیا رایانهٔ جفت‌شده‌ای (روشن یا خاموش) این توان را دارد؟ خاموش هم حساب است: کار منتظرش می‌ماند. فقط برای «سایتِ وصل‌شده»."""
    from instai.jobs.models import WorkerNode

    return any(capability in (w.capabilities or []) for w in WorkerNode.objects.filter(enabled=True))


def overview() -> list[dict]:
    """دستگاه‌ها برای رابط: این رایانه و هر کارگرِ جفت‌شده با آنچه الان می‌توانند.

    Devices for the UI: this PC and every paired worker, with what they can do right now."""
    lc = local_caps()
    rows = [{"name": LOCAL, "local": True, "online": True, "enabled": True, "busy": ARBITER.busy, "caps": lc["caps"], "vram_total_mb": lc["vram_total_mb"],
             "vram_free_mb": lc["vram_free_mb"], "speed": (settings_store.get_setting("device_speed.local") or {})}]
    from instai.jobs.models import WorkerNode

    now = timezone.now()
    for w in WorkerNode.objects.all():
        rows.append({"name": w.name, "id": w.pk, "local": False, "enabled": w.enabled, "online": bool(w.last_seen and (now - w.last_seen).total_seconds() < ONLINE_SECONDS),
                     "busy": worker_busy(w), "caps": w.capabilities, "vram_total_mb": w.vram_total_mb, "vram_free_mb": w.vram_free_mb,
                     "speed": (w.measured or {}).get("avg") or {}})
    return rows


# ------------------------------------------------------------------ running a task

def _prepare_dirs(inputs: dict[str, Path] | None) -> tuple[Path, Path, Path]:
    """پوشهٔ موقتِ کار (in/ و out/) را می‌سازد و فایل‌های ورودی را در in/ کپی می‌کند."""
    root = Path(tempfile.mkdtemp(prefix="task-", dir=tasks_root()))
    (root / "in").mkdir()
    (root / "out").mkdir()
    for name, src in (inputs or {}).items():
        shutil.copyfile(src, root / "in" / Path(name).name)
    return root, root / "in", root / "out"


def _run_local(ctx, kind: str, payload: dict, inputs: dict[str, Path] | None) -> TaskResult:
    """کار را روی همین رایانه زیرِ قفلِ GPU اجرا می‌کند و `TaskResult` می‌دهد."""
    root, in_dir, out_dir = _prepare_dirs(inputs)
    t0 = time.time()
    try:
        io = executors.TaskIO(in_dir, out_dir, progress=lambda f, t="": ctx.progress(f, t), cancelled=lambda: queue.is_cancel_requested(ctx.job.pk))
        # the video guard and the depth camera run on the CPU: they take no card, unloads nothing and costs no GPU seconds
        with contextlib.nullcontext() if kind in CPU_ONLY else ARBITER.hold(ctx, executors.OCCUPANT.get(kind, "comfy")):
            res = executors.run(kind, payload, io)
    except executors.TaskCancelled:
        shutil.rmtree(root, ignore_errors=True)
        from instai.jobs.context import JobCancelled

        raise JobCancelled() from None
    except BaseException:
        shutil.rmtree(root, ignore_errors=True)
        raise
    return TaskResult(sorted(p for p in out_dir.iterdir() if p.is_file()), res, LOCAL, time.time() - t0, _dir=root)


def _send(ctx, cand: Candidate, kind: str, payload: dict, inputs: dict[str, Path] | None, needs: list[str], vram_mb: int):
    """ردیفِ کار را همراهِ فایل‌های ورودی‌اش می‌سازد؛ خروجی: `(ردیف، پوشهٔ کار)`.

    اول فایل‌ها کپی می‌شوند و بعد ردیف دیده می‌شود. پیش از این برعکس بود: کارگری که درست در همان چند هزارمِ ثانیه سر می‌زد، کار را بی‌عکس برمی‌داشت و
    با «input file image0.bin is not in the task package» ردش می‌کرد. اگر کپی نشد، نه ردیفی می‌ماند و نه پوشه‌ای.
    """
    from instai.jobs.models import RemoteTask

    staged = tasks_root() / f"send-{uuid.uuid4().hex}"
    try:
        (staged / "in").mkdir(parents=True)
        (staged / "out").mkdir()
        for name, src in (inputs or {}).items():
            shutil.copyfile(src, staged / "in" / Path(name).name)
        with transaction.atomic():              # no worker sees the row before its folder has the final name
            t = RemoteTask.objects.create(kind=kind, payload=payload, needs=needs, vram_mb=vram_mb, target_worker_id=cand.worker_id,
                                          job=ctx.job if ctx.job.pk else None, priority=ctx.job.priority)
            d = task_dir(t.pk)
            shutil.rmtree(d, ignore_errors=True)            # a leftover of an older database with the same number
            try:
                staged.rename(d)
            except PermissionError:                         # Windows: a virus scanner may still hold a fresh file
                shutil.copytree(staged, d, dirs_exist_ok=True)
    finally:
        shutil.rmtree(staged, ignore_errors=True)
    return t, d


def wait_for_absent(needs: list[str], vram_mb: int = 0) -> None:
    """اگر رایانه‌ای که این کار را بلد است فقط الان نیست (خاموش، بی‌ارتباط، مکث، یا ابزارش یک لحظه بی‌جواب)، کار به صفِ انتظار برمی‌گردد؛ وگرنه هیچ.

    Send the job back to wait when a paired PC that can do this is only away for now; returns when there is no such PC at all."""
    gone = waiting_workers(needs, vram_mb)
    held = [w for w in gone if is_paused(w)]
    if held:                                  # صاحبِ آن رایانه «مکث» زده: کار می‌ماند تا «ادامه» بزند / held on its own console
        raise ProviderError(f"worker PC {', '.join(w.name for w in held)} is paused", retryable=True, code="worker_paused",
                            fa=f"رایانهٔ «{'، '.join(w.name for w in held)}» را صاحبش موقتاً نگه داشته است (مکث)؛ کار می‌ماند و با «ادامه» خودش انجام می‌شود.")
    blink = [w for w in gone if is_online(w)]
    if blink:                                 # روشن است ولی همان ابزار یک لحظه جواب نمی‌دهد: چند دقیقه صبر، نه ردِ همیشگی
        raise ProviderError(f"waiting for a tool on worker PC {', '.join(w.name for w in blink)}", retryable=True, code="worker_offline",
                            fa=f"ابزارِ این کار روی رایانهٔ «{'، '.join(w.name for w in blink)}» همین الان جواب نمی‌دهد؛ کار می‌ماند و همین که جواب داد خودش انجام می‌شود.")
    if gone:                                  # a paired PC that can do it is off: wait for it, never fail because of that
        names = "، ".join(w.name for w in gone)
        raise ProviderError(f"waiting for worker PC {', '.join(w.name for w in gone)} (offline)", retryable=True, code="worker_offline",
                            fa=f"رایانهٔ «{names}» خاموش یا بدون ارتباط است؛ کار می‌ماند و همین که روشن شد خودش انجام می‌شود.")


def _run_remote(ctx, cand: Candidate, kind: str, payload: dict, inputs: dict[str, Path] | None, needs: list[str], vram_mb: int,
                timeout: float) -> TaskResult:
    """کار را به‌صورت `RemoteTask` برای کارگر می‌گذارد، ورودی‌ها را آماده می‌کند، پیشرفتش را دنبال می‌کند و خروجی‌ها را می‌گیرد؛ قطعِ ضربانِ کارگر ⇐
    worker_lost (قابلِ‌تلاش).
    """
    from instai.jobs.models import RemoteTask, WorkerNode

    t, d = _send(ctx, cand, kind, payload, inputs, needs, vram_mb)
    t0 = time.time()
    queued_since = time.time()
    cancel_sent = False
    try:
        # inside the try: a failed log line must not leave a row "queued" for a worker to run
        ctx.log_t("task_sent", task=t.pk, kind=kind, worker=cand.name)
        while True:
            t.refresh_from_db()
            if t.status == RemoteTask.SUCCEEDED:
                break
            if t.status in (RemoteTask.FAILED, RemoteTask.CANCELLED):
                if queue.is_cancel_requested(ctx.job.pk):
                    from instai.jobs.context import JobCancelled

                    raise JobCancelled()
                if t.error_code == "worker_lost":      # the worker vanished mid-task (not the task's fault): the job waits, no attempt is used
                    raise ProviderError(f"worker {cand.name} stopped sending heartbeats", retryable=True, code="worker_lost")
                if t.error_code == "worker_paused":    # its owner pressed pause: the task came back, no attempt is used
                    raise ProviderError(f"worker {cand.name} was paused by its owner", retryable=True, code="worker_paused")
                raise ProviderError(t.error or f"worker {cand.name} could not do the task", retryable=t.retryable, code="worker_failed")
            if t.status == RemoteTask.QUEUED and queue.is_cancel_requested(ctx.job.pk):
                # nobody has taken it (the worker PC is off or busy): cancelling needs no answer from that PC
                if RemoteTask.objects.filter(pk=t.pk, status=RemoteTask.QUEUED).update(status=RemoteTask.CANCELLED, cancel_requested=True, finished_at=timezone.now()):
                    from instai.jobs.context import JobCancelled

                    raise JobCancelled()
            if t.status == RemoteTask.RUNNING:
                seen = WorkerNode.objects.filter(pk=cand.worker_id).values_list("last_seen", flat=True).first()
                quiet = seen is not None and (timezone.now() - seen).total_seconds() > ONLINE_SECONDS      # the line is down, the work goes on there
                ctx.progress(t.progress, f"no connection to {cand.name}, waiting for it" if quiet else f"{cand.name}: {t.progress_text}"[:120])
            else:
                ctx.waiting(f"waiting for worker {cand.name} to pick the task up")
                w = WorkerNode.objects.filter(pk=cand.worker_id).first()
                offline = not (w and w.enabled and w.last_seen and (timezone.now() - w.last_seen).total_seconds() < ONLINE_SECONDS)
                if offline or time.time() - queued_since > 90:
                    RemoteTask.objects.filter(pk=t.pk, status=RemoteTask.QUEUED).update(status=RemoteTask.CANCELLED, error="worker did not pick the task up",
                                                                                         finished_at=timezone.now())
                    raise ProviderError(f"worker {cand.name} did not pick the task up", retryable=True, code="worker_offline")
            if queue.is_cancel_requested(ctx.job.pk) and not cancel_sent:
                RemoteTask.objects.filter(pk=t.pk).update(cancel_requested=True)
                cancel_sent = True
            if time.time() - t0 > timeout:
                RemoteTask.objects.filter(pk=t.pk).update(cancel_requested=True)
                raise ProviderError(f"worker {cand.name} took longer than {int(timeout)} s", retryable=True, code="worker_timeout")
            time.sleep(0.5)
            if not cancel_sent:
                ctx.check()
    except BaseException:
        # a task nobody took is simply closed (a pinned, unclaimed row would stay "queued" for ever); one a worker runs is asked to stop
        RemoteTask.objects.filter(pk=t.pk, status=RemoteTask.QUEUED).update(status=RemoteTask.CANCELLED, cancel_requested=True, finished_at=timezone.now())
        RemoteTask.objects.filter(pk=t.pk, status=RemoteTask.RUNNING).update(cancel_requested=True)
        raise
    secs = t.seconds or (time.time() - t0)
    if kind not in CPU_ONLY:
        ctx.add_gpu_seconds(secs)                                    # GPU time of a worker counts against the job (and the weekly budget)
    keep = Path(tempfile.mkdtemp(prefix="task-", dir=tasks_root()))
    for f in (d / "out").iterdir():
        if not f.name.endswith(".part"):                             # half a file an earlier attempt could not finish sending
            shutil.move(str(f), keep / f.name)
    shutil.rmtree(d, ignore_errors=True)
    return TaskResult(sorted(p for p in keep.iterdir() if p.is_file()), t.result or {}, cand.name, secs, _dir=keep)


def run_task(ctx, kind: str, payload: dict, inputs: dict[str, Path] | None = None, *, needs: list[str] | None = None, vram_mb: int | None = None,
             local_ok: bool = True, remote_ok: bool = True, timeout: float = 3600, wait_timeout: float = 7200) -> TaskResult:
    """یک کارِ GPU را روی بهترین دستگاهِ آزاد اجرا می‌کند.

    Run a GPU task on the best free device. Raises ProviderError when no device can ever do it."""
    needs = capabilities.needs_for(kind, payload) if needs is None else needs
    vram = capabilities.vram_for(kind, payload) if vram_mb is None else vram_mb
    token = next(_ARRIVALS)
    try:
        return _run_task(ctx, token, kind, payload, inputs, needs, vram, local_ok, remote_ok, timeout, wait_timeout)
    finally:
        with _RESERVE_LOCK:
            _WAITING.pop(token, None)


def _run_task(ctx, token: int, kind: str, payload: dict, inputs, needs: list[str], vram: int, local_ok: bool, remote_ok: bool, timeout: float,
              wait_timeout: float) -> TaskResult:
    """بدنهٔ `run_task`: انتخابِ دستگاه، انتظارِ نوبت، اجرا و دستگاهِ جانشین. `token` جای این کار در صفِ انتظار است."""
    from instai.gpu import executors

    tried: list[str] = []
    last_wait_code = ""
    t_wait = time.time()
    priority, occupant = int(getattr(ctx.job, "priority", 0) or 0), executors.OCCUPANT.get(kind, "comfy")
    while True:
        ctx.check()
        with _RESERVE_LOCK:               # choose AND reserve in one step: two threads can never both take the same idle GPU
            cands = candidates(kind, payload, needs=needs, vram_mb=vram, local_ok=local_ok, remote_ok=remote_ok, exclude=tuple(tried))
            _WAITING[token] = (priority, frozenset(c.name for c in cands), occupant)
            pick = choose(cands) if cands else None
            if pick is not None and _someone_first(token, pick.name):
                pick = None
            if pick is not None:
                _RESERVED[pick.name] = _RESERVED.get(pick.name, 0) + 1
                _WAITING.pop(token, None)
        if not cands:
            if remote_ok:
                wait_for_absent(needs, vram)
            if not tried:
                raise ProviderError("No PC can run this task (missing: " + ", ".join(needs or [kind]) + "). Check ComfyUI / the voice models on this PC or the worker.",
                                    retryable=False, code="not_ready")
            if last_wait_code:                        # the worker did not answer (not a real task error) and nothing else can do it: wait
                raise ProviderError("The worker did not answer and this PC cannot do the task itself.", retryable=True, code=last_wait_code)
            raise ProviderError("The worker failed and this PC cannot do the task itself.", retryable=True, code="worker_failed")
        if pick is None:
            ctx.waiting("waiting for a free GPU (" + ", ".join(c.name for c in cands) + " busy)")
            if time.time() - t_wait > wait_timeout:
                raise ProviderError("No GPU became free in time", retryable=True, code="gpu_busy")
            time.sleep(1.0)
            continue
        began = time.time()
        try:
            try:
                # everything after the reservation is inside: an error here (database locked, job cancelled) used to leave the GPU "busy" for ever
                ctx.waiting("")
                key = _speed_key(kind, payload)
                if pick.local:
                    res = _run_local(ctx, kind, payload, inputs)
                else:
                    res = _run_remote(ctx, pick, kind, payload, inputs, needs, vram, timeout)
            finally:
                _note_streak(pick.name, occupant, began, priority)
                with _RESERVE_LOCK:
                    _RESERVED[pick.name] = max(0, _RESERVED.get(pick.name, 1) - 1)
        except ProviderError as e:
            if pick.local or not e.retryable:
                raise
            log.warning("worker %s failed (%s); trying another device", pick.name, e)
            ctx.log_t("worker_failed", "warning", worker=pick.name, detail=str(e)[:160])
            tried.append(pick.name)
            last_wait_code = e.code if e.code in ("worker_offline", "worker_lost", "worker_paused") else ""
            continue
        record_speed(res.device, pick.worker_id, key, res.seconds)
        _note_device(ctx, res.device, res.seconds)
        res.attempts = tried
        return res


def fan_out(ctx, items: list, fn, *, kind: str, payload: dict | None = None, needs: list[str] | None = None, vram_mb: int | None = None) -> list:
    """`fn(item)` را برای هر مورد روی به‌اندازهٔ دستگاه‌هایی که می‌توانند این نوع کار را بگیرند نخ اجرا می‌کند (این رایانه و کارگرها).

    Run fn(item) for every item on as many threads as there are devices that can take this kind of task (this PC + workers), keeping the
    order of `items` in the result. The first error stops the rest. Each call of fn runs its own `run_task`, so a busy GPU just waits."""
    from concurrent.futures import ThreadPoolExecutor

    from django.db import close_old_connections

    n = min(len(items), parallel_devices(kind, payload or {}, needs, vram_mb)) if items else 1
    if n <= 1:
        return [fn(it) for it in items]

    from instai.jobs.context import set_current

    def call(it):
        """یک عنصر را در رشتهٔ کمکی اجرا می‌کند (گزارشِ زنده به همان کار می‌رود)."""
        set_current(ctx)                 # the helper thread reports live progress to the same job
        try:
            return fn(it)
        finally:
            set_current(None)
            close_old_connections()
    with ThreadPoolExecutor(max_workers=n, thread_name_prefix="fanout") as pool:
        futures = [pool.submit(call, it) for it in items]
        try:
            return [f.result() for f in futures]
        except BaseException:
            for f in futures:
                f.cancel()
            raise


def parallel_devices(kind: str, payload: dict, needs: list[str] | None = None, vram_mb: int | None = None) -> int:
    """چند دستگاه می‌توانند این نوع کار را هم‌زمان اجرا کنند (۱ = فقط این رایانه).

    How many devices could run this kind of task at once (1 = only this PC)."""
    needs = capabilities.needs_for(kind, payload) if needs is None else needs
    vram = capabilities.vram_for(kind, payload) if vram_mb is None else vram_mb
    return max(1, len(candidates(kind, payload, needs=needs, vram_mb=vram)))


def workflow_available(workflow_id: str) -> bool:
    """آیا هیچ دستگاهی (این رایانه یا کارگرِ روشن) همین حالا می‌تواند این workflowِ ComfyUI را اجرا کند (گره‌ها و فایل‌های مدل هست).

    Can ANY device (this PC or an online worker) run this ComfyUI workflow right now (nodes + model files present)?"""
    return bool(candidates("comfy.graph", {"workflow": workflow_id}, needs=[f"comfy:{workflow_id}"], vram_mb=0))


def require_workflow(workflow_id: str) -> None:
    """تا وقتی هیچ رایانه‌ای این workflow را نمی‌تواند اجرا کند کار «منتظر» می‌ماند (هرگز شکست نمی‌خورد).

    Make a job WAIT (never fail) while no PC can run this ComfyUI workflow: the GPU PC is off, ComfyUI is not up yet or the model files are still being fetched.

    The job goes back to the queue with a Persian reason (jobs/queue.py WAIT_CODES, code `comfy_down`), keeps its place, gives the attempt back and resumes by itself
    when a PC can run the workflow. Use this instead of raising a non-retryable `not_ready` for "the service is not there yet"."""
    if not workflow_available(workflow_id):
        raise ProviderError(f"ComfyUI is not available (or the workflow {workflow_id} is not ready on any PC)", retryable=True, code="comfy_down", wait="comfy_down",
                            fa="ComfyUI در دسترس نیست (یا گردش‌کار تصویر روی هیچ‌یک از رایانه‌ها آماده نیست)؛ کار منتظر می‌ماند و با آماده شدنش خودکار ادامه می‌یابد.")
