"""منطقِ رایانه‌های کارگر (PC B): جفت‌سازی با کد، احرازِ توکن (هش)، برداشتنِ اتمیکِ کار با اجاره، پیشرفت، پایان و برگرداندنِ کارهای با اجارهٔ گذشته. فراخوان: `worker_api.py` و `api_workers.py`.

Worker PCs (PC B): pairing, token authentication, atomic task claim with a lease, progress, finish and lease reaping.

Pull model, like NMarketing's node agent (Qasem processing-server/agent.py): the worker asks A for work over HTTP; A never connects to
the worker. Tokens are random 32-byte values shown to the worker ONCE; only their SHA-256 is stored.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from datetime import timedelta

from django.db.models import F
from django.utils import timezone

from instai.remote import packing

from .models import PairingCode, RemoteTask, WorkerNode

PROTOCOL = 1
PAIRING_MINUTES = 15
#: کارگرِ بی‌خبر این‌قدر فرصت دارد برگردد. تا ۱۴۰۵/۱۰/۰۸ دو دقیقه بود و هر قطعیِ کوتاهِ اینترنت کارِ تمام‌شده را دور می‌ریخت و از نو می‌ساخت؛ حالا مثلِ NM ده دقیقه است.
#: کارگری که خاموش و روشن شود کارش را همان لحظه پس می‌دهد (`hello(fresh)`)، پس فقط قطعیِ خط این مهلت را مصرف می‌کند.
LEASE_SECONDS = 600
#: مهلتِ اضافه برای کاری که هیچ دستگاهِ دیگری نمی‌تواند بگیرد: برنامهٔ آن رایانه خودش می‌گوید نتیجهٔ آماده را چند ثانیه نگه می‌دارد (`patience`)، و سایت تا
#: پایانِ همان صبر منتظر می‌ماند. ۱۴۰۵/۱۰/۰۹: خط چهل دقیقه قطع بود و سه نتیجهٔ آماده دور ریخته و روی همان یک رایانه از نو ساخته شد.
#: the longest a task whose computer went silent is kept when no other device could take it over anyway
SOLE_WAIT_MAX = 3600
#: ابزاری که همین تازگی روی آن رایانه بود و حالا در گزارش نیست، این‌قدر «برمی‌گردد» حساب می‌شود (Ollama وسطِ بار کردنِ مدل یک
#: لحظه جواب نمی‌دهد؛ برنامه تازه روشن شده و هنوز همه را ندیده). ۱۴۰۵/۱۰/۰۹: یک استوری‌برد به‌خاطرِ همین یک لحظه برای همیشه رد شد.
FADES_SECONDS = 900
CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"        # no 0/O/1/I: easy to read aloud and type
MAX_FAILURES = 12                                          # failed pairing / token attempts per client per window
FAILURE_WINDOW = 300
_FAILURES: dict[str, list[float]] = {}


class PairingError(Exception):
    """خطای جفت‌سازی (کدِ اشتباه، منقضی یا استفاده‌شده) با یک `code`."""

    def __init__(self, message: str, code: str = "pairing_failed"):
        """پیام و کدِ خطا را نگه می‌دارد."""
        super().__init__(message)
        self.code = code


def hash_secret(value: str) -> str:
    """SHA-256 یک رمز/توکن (توکن‌ها هرگز خام ذخیره نمی‌شوند)."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalise_code(code: str) -> str:
    """کدِ جفت‌سازی را بزرگ‌حرف و فقط با حرف‌های مجازِ `CODE_ALPHABET` برمی‌گرداند."""
    return "".join(ch for ch in (code or "").upper() if ch in CODE_ALPHABET)


# ------------------------------------------------------------------ throttling of failed attempts

def too_many_failures(client: str) -> bool:
    """True اگر این نشانی در پنجرهٔ اخیر بیش از `MAX_FAILURES` جفت‌سازیِ ناموفق داشته است."""
    now = time.time()
    xs = [t for t in _FAILURES.get(client, []) if now - t < FAILURE_WINDOW]
    _FAILURES[client] = xs
    return len(xs) >= MAX_FAILURES


def note_failure(client: str) -> None:
    """یک تلاشِ ناموفقِ جفت‌سازی را برای نشانی ثبت می‌کند."""
    _FAILURES.setdefault(client, []).append(time.time())


# ------------------------------------------------------------------ pairing

def new_pairing_code() -> tuple[str, PairingCode]:
    """یک کدِ یک‌بارمصرفِ تازه مثلِ «K7QX-93MF».

    A fresh one-time code like 'K7QX-93MF'. Older unused codes stop working."""
    PairingCode.objects.filter(used_at__isnull=True).update(used_at=timezone.now())
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    row = PairingCode.objects.create(code_hash=hash_secret(raw), expires_at=timezone.now() + timedelta(minutes=PAIRING_MINUTES))
    return f"{raw[:4]}-{raw[4:]}", row


def pair(code: str, name: str, info: dict, address: str) -> tuple[WorkerNode, str]:
    """کدِ جفت‌سازی را اعتبارسنجی و مصرف می‌کند، `WorkerNode` می‌سازد و توکنِ خام را (فقط همین یک بار) برمی‌گرداند."""
    norm = normalise_code(code)
    row = PairingCode.objects.filter(code_hash=hash_secret(norm), used_at__isnull=True, expires_at__gt=timezone.now()).first() if len(norm) == 8 else None
    if row is None:
        raise PairingError("The pairing code is wrong or expired. Show a new code on the main PC and try again.", "bad_code")
    claimed = PairingCode.objects.filter(pk=row.pk, used_at__isnull=True).update(used_at=timezone.now())
    if claimed != 1:
        raise PairingError("This pairing code was just used.", "bad_code")
    name = "".join(ch for ch in (name or "worker").strip() if ch.isalnum() or ch in "-_ .")[:60] or "worker"
    base, n = name, 2
    while WorkerNode.objects.filter(name=name).exists():
        name, n = f"{base}-{n}", n + 1
    token = secrets.token_urlsafe(32)
    w = WorkerNode.objects.create(name=name, token_hash=hash_secret(token), address=address[:80], info=info or {}, last_seen=timezone.now())
    return w, token


def authenticate(token: str) -> WorkerNode | None:
    """توکنِ کارگر را با مقایسهٔ هشِ زمان‌ثابت می‌سنجد؛ کارگرِ فعال یا None."""
    if not token or len(token) < 20:
        return None
    h = hash_secret(token)
    for w in WorkerNode.objects.filter(token_hash=h):
        if hmac.compare_digest(w.token_hash, h):
            return w if w.enabled else None
    return None


def just_had(w: WorkerNode, caps: list[str]) -> dict[str, float]:
    """توان‌هایی که این رایانه تا همین چند دقیقه پیش داشت و در گزارشِ تازه (`caps`) نیستند: `{توان: وقتِ رفتن}`.

    Abilities this PC had a few minutes ago and does not report now; a job that needs one waits instead of failing for good."""
    now, now_has = time.time(), set(caps)
    had = {c: t for c, t in ((w.info or {}).get("had") or {}).items() if c not in now_has and now - float(t) < FADES_SECONDS}
    had.update({c: now for c in (w.capabilities or []) if c not in now_has and c not in had})
    return had


def clean_caps(caps) -> list[str]:
    """فهرستِ توان‌های گزارش‌شده، کوتاه و متنی."""
    return [str(c)[:60] for c in (caps or [])][:80]


def hello(w: WorkerNode, data: dict, address: str) -> None:
    """اطلاعاتِ معرفی‌شدهٔ کارگر (GPU، VRAM، توان‌ها، مدل‌ها، آخرین دیدار) را روی ردیفش می‌نویسد."""
    if data.get("fresh"):
        # برنامهٔ کارگر تازه روشن شده: کاری که پیش از خاموشی دستش بود دیگر جایی اجرا نمی‌شود؛ مهلتش همین حالا تمام می‌شود تا کسی تا آخرِ مهلت بی‌دلیل منتظر نماند
        # a worker that has just started has no task in hand: what it was doing before is given back now, not after the lease
        RemoteTask.objects.filter(worker=w, status=RemoteTask.RUNNING).update(lease_expires=timezone.now() - timedelta(seconds=SOLE_WAIT_MAX + 1))
    gpu, caps = data.get("gpu") or {}, clean_caps(data.get("caps"))
    WorkerNode.objects.filter(pk=w.pk).update(
        last_seen=timezone.now(), address=address[:80], gpu_name=str(gpu.get("name") or data.get("gpu_name") or "")[:120],
        vram_total_mb=int(gpu.get("total_mb") or data.get("vram_total_mb") or 0), vram_free_mb=int(gpu.get("free_mb") or data.get("vram_free_mb") or 0),
        capabilities=caps, models_info=data.get("models") or {},
        info={**(w.info or {}), **(data.get("info") or {}), **({"stats": data["stats"]} if isinstance(data.get("stats"), dict) else {}),
              "had": just_had(w, caps)},
        measured={**(w.measured or {}), **{k: v for k, v in (data.get("measured") or {}).items() if k != "avg"}})


# ------------------------------------------------------------------ tasks

def pending_for(w: WorkerNode):
    """کارهای راه‌دورِ در صف که این کارگر می‌تواند بردارد (بدونِ مقصد یا مقصد = خودش)."""
    return RemoteTask.objects.filter(status=RemoteTask.QUEUED, cancel_requested=False).filter(target_worker__isnull=True) | \
        RemoteTask.objects.filter(status=RemoteTask.QUEUED, cancel_requested=False, target_worker=w)


def claim(w: WorkerNode, caps: list[str] | None = None, free_mb: int | None = None) -> RemoteTask | None:
    """بهترین کارِ صفی را که این کارگر می‌تواند انجام دهد به‌صورتِ اتمی (compare-and-set مثلِ صفِ محلی) برمی‌دارد.

    Atomically take the best queued task this worker can do (compare-and-set, like the local job queue)."""
    have = set(caps if caps is not None else (w.capabilities or []))
    now = timezone.now()
    for t in pending_for(w).order_by("-priority", "id")[:10]:
        if not set(t.needs or []) <= have:
            continue
        if t.vram_mb and w.vram_total_mb and w.vram_total_mb < t.vram_mb:
            continue
        n = RemoteTask.objects.filter(pk=t.pk, status=RemoteTask.QUEUED, cancel_requested=False).update(
            status=RemoteTask.RUNNING, worker=w, lease_expires=now + timedelta(seconds=LEASE_SECONDS), attempts=F("attempts") + 1, started_at=now,
            progress=0.0, progress_text="")
        if n == 1:
            WorkerNode.objects.filter(pk=w.pk).update(current_task=t.pk, last_seen=now)
            return RemoteTask.objects.get(pk=t.pk)
    return None


def progress(t: RemoteTask, w: WorkerNode, fraction: float, text: str) -> bool:
    """ضربان: اجاره را تمدید و پیشرفت را ذخیره می‌کند.

    Heartbeat: extend the lease and store progress. Returns True when the main PC wants the task cancelled."""
    now = timezone.now()
    n = RemoteTask.objects.filter(pk=t.pk, status=RemoteTask.RUNNING, worker=w).update(
        lease_expires=now + timedelta(seconds=LEASE_SECONDS), progress=max(0.0, min(1.0, fraction)), progress_text=str(text)[:300])
    WorkerNode.objects.filter(pk=w.pk).update(last_seen=now)
    if n == 0:
        return True                          # no longer ours (cancelled or re-queued): tell the worker to stop
    return RemoteTask.objects.filter(pk=t.pk, cancel_requested=True).exists()


def finish(t: RemoteTask, w: WorkerNode, ok: bool, error: str, retryable: bool, result: dict, seconds: float | None, code: str = "") -> bool:
    """پایانِ یک کارِ راه‌دور را ثبت می‌کند (موفق، لغو یا ناموفق)؛ True اگر ردیف به‌روز شد. code="worker_paused": صاحبِ آن رایانه مکث زد و کار پس داده شد."""
    now = timezone.now()
    cancelled = RemoteTask.objects.filter(pk=t.pk, cancel_requested=True).exists()
    status = RemoteTask.SUCCEEDED if ok else (RemoteTask.CANCELLED if cancelled else RemoteTask.FAILED)
    n = RemoteTask.objects.filter(pk=t.pk, status=RemoteTask.RUNNING, worker=w).update(
        status=status, error=str(error)[:2000], retryable=bool(retryable), error_code=code if code == "worker_paused" else "", result=result or {}, finished_at=now, lease_expires=None, progress=1.0 if ok else F("progress"),
        seconds=seconds if seconds is not None else (now - t.started_at).total_seconds() if t.started_at else None)
    # a worker may already be on its next task while the files of this one were still arriving: clear the mark only when it is about this task
    WorkerNode.objects.filter(pk=w.pk, current_task=t.pk).update(current_task=None)
    WorkerNode.objects.filter(pk=w.pk).update(last_seen=now)
    if n == 1 and ok and t.kind == "bench.node":
        store_benchmark(w, result or {})
    return n == 1


def store_benchmark(w: WorkerNode, result: dict) -> None:
    """بنچمارکِ هر کارگر را ذخیره می‌کند.

    The per-worker benchmark: keep the report and turn the timings into the router's per-kind averages."""
    w.refresh_from_db()
    m = dict(w.measured or {})
    avg = dict(m.get("avg") or {})
    img = result.get("image") or {}
    if img.get("warm"):
        avg[img.get("workflow") or "flux_dev_fp8_t2i"] = {"avg": img["warm"], "n": 1}
    for eng, row in (result.get("tts") or {}).items():
        avg[eng] = {"avg": row["seconds"], "n": 1}
    m["avg"] = avg
    m["bench"] = {"at": timezone.now().isoformat(), **{k: v for k, v in result.items() if k in ("image", "tts", "skipped", "gpu")}}
    WorkerNode.objects.filter(pk=w.pk).update(measured=m)


def extra_wait(t: RemoteTask) -> float:
    """بعد از پایانِ مهلت، چند ثانیهٔ دیگر برای برگشتنِ همان رایانه صبر می‌ارزد؟ صفر یعنی همین حالا پس گرفته شود (دستگاهِ دیگری هست، یا برنامهٔ آن رایانه
    قدیمی است و نتیجه را نگه نمی‌دارد).

    Extra seconds a silent computer gets: only when nothing else could do the task and that computer keeps the finished result for us."""
    from instai.gpu import compute

    keeps = (t.worker.info or {}).get("patience") if t.worker_id else None
    if not isinstance(keeps, (int, float)) or keeps <= LEASE_SECONDS:
        return 0.0
    if compute.candidates(t.kind, t.payload or {}, needs=list(t.needs or []), vram_mb=int(t.vram_mb or 0), exclude=(t.worker.name,)):
        return 0.0
    return min(float(SOLE_WAIT_MAX), keeps + 300 - LEASE_SECONDS)


def reap_expired() -> int:
    """کارگری که ضربان نمی‌فرستد کارش را از دست می‌دهد؛ اگر کسِ دیگری نیست که کار را بگیرد، دیرتر (`extra_wait`).

    A worker that stopped sending heartbeats loses its task: it fails (retryable) so the waiting job can use another device."""
    now = timezone.now()
    n = 0
    for t in RemoteTask.objects.filter(status=RemoteTask.RUNNING, lease_expires__lt=now).select_related("worker"):
        late = (now - t.lease_expires).total_seconds()
        if late <= SOLE_WAIT_MAX and late < extra_wait(t):
            continue
        RemoteTask.objects.filter(pk=t.pk, status=RemoteTask.RUNNING).update(status=RemoteTask.FAILED, error="worker stopped sending heartbeats", retryable=True,
                                                                         error_code="worker_lost", finished_at=now, lease_expires=None)
        WorkerNode.objects.filter(pk=t.worker_id, current_task=t.pk).update(current_task=None)
        n += 1
    return n


def task_payload(t: RemoteTask) -> dict:
    """ورودیِ کار را برای کارگر می‌سازد: نوع، payload، فهرستِ فایل‌های ورودی (نام، اندازه، هش) و مهلت."""
    from instai.gpu.compute import task_dir

    d = task_dir(t.pk) / "in"
    files = []
    if d.is_dir():
        for f in sorted(d.iterdir()):
            if f.is_file():
                files.append({"name": f.name, "size": f.stat().st_size, "sha256": packing.digest(f)})      # the worker may already have it
    return {"id": t.pk, "kind": t.kind, "payload": t.payload, "inputs": files, "timeout": int((t.payload or {}).get("timeout") or 3600),
            "lease_seconds": LEASE_SECONDS}
