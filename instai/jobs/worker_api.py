"""API رایانهٔ دوم (PC B) زیرِ /api/worker/*: تنها بخشی از InstAI که از شبکهٔ محلی در دسترس است (دروازه: instai/lan.py). جفت‌سازی، معرفی (hello)، برداشتنِ کار (claim)، فایلِ ورودی/خروجی، پیشرفت و پایانِ کار. احراز هویت با توکنِ جفت‌سازی؛ منطقِ اصلی در `jobs/workers.py`.

The HTTP API a worker PC (PC B) uses: /api/worker/*  - the ONLY part of InstAI reachable from the LAN (see instai/lan.py).

Auth: `Authorization: Worker <token>` (token from pairing). Pairing itself is authenticated by the one-time code. Plain Django views
(not DRF) so uploads and downloads of large files stream instead of being loaded into memory.

  POST /api/worker/pair                       {code, name, info}                    -> {token, worker}
  POST /api/worker/hello                      {gpu, caps, models, info, measured}   -> {protocol, worker}
  POST /api/worker/claim                      {caps, free_mb, wait}                 -> {task | null}   (long poll, <= 20 s)
  GET  /api/worker/tasks/<id>/inputs/<name>   (Range: bytes=N-)                     -> file, or the rest of it (206)
  POST /api/worker/tasks/<id>/progress        {progress, text}                      -> {cancel}
  PUT  /api/worker/tasks/<id>/outputs/<name>  (raw body)                            -> {ok, size}
  PUT  .../outputs/<name>?offset=N&total=T    (one piece; X-Content-SHA256 of the whole file)  -> {ok, size, complete}; 409: ask again
  GET  /api/worker/tasks/<id>/outputs/<name>                                        -> {size, complete}: how much of it has arrived
  POST /api/worker/tasks/<id>/finish          {ok, error, retryable, result, seconds}
"""
from __future__ import annotations

import glob
import hashlib
import json
import re
import time
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, JsonResponse
from django.urls import path
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

import functools

from django.db import OperationalError

from instai.core import pieces
from instai.core.dbretry import call_with_retry, is_lock_error
from instai.gpu.compute import task_dir
from instai.remote import packing

from . import workers
from .models import RemoteTask, WorkerNode

MAX_UPLOAD = 4 * 1024 ** 3
#: بزرگ‌ترین تکه‌ای که در حافظه نگه داشته می‌شود (تکهٔ کارگر ۸ مگابایت است) / largest piece kept in memory
MAX_PIECE = 16 << 20


def lock_safe(view):
    """viewی که با وجودِ تلاش‌های دوباره «database is locked» می‌گیرد با ۵۰۳ و `Retry-After` جواب می‌دهد (نه ۵۰۰).

    A view that hits "database is locked" even after the retries answers 503 + Retry-After (not 500): the worker agent treats that as
    "try again", so a busy database never fails or loses a worker's task."""
    @functools.wraps(view)
    def wrapper(request, *args, **kwargs):
        """نمای پیچیده‌شده را با ۳ بار تلاش روی قفلِ SQLite اجرا می‌کند؛ اگر هنوز قفل بود ۵۰۳ + Retry-After می‌دهد."""
        try:
            return call_with_retry(view, request, *args, _tries=3, _what=view.__name__, **kwargs)
        except OperationalError as e:
            if not is_lock_error(e):
                raise
            resp = JsonResponse({"error": {"code": "busy", "message": "The main PC's database is busy; try again in a few seconds."}}, status=503)
            resp["Retry-After"] = "5"
            return resp
    return wrapper


def _client(request) -> str:
    """نشانیِ IPِ درخواست‌دهنده (برای محدودیتِ تلاش‌های ناموفقِ جفت‌سازی)؛ روی سرور پشتِ nginx است و نشانیِ واقعی در X-Real-IP می‌آید."""
    if getattr(settings, "LIGHT_MODE", False) and request.META.get("HTTP_X_REAL_IP"):
        return request.META["HTTP_X_REAL_IP"]
    return request.META.get("REMOTE_ADDR", "?")


def _json(request) -> dict:
    """بدنهٔ JSON را به دیکشنری می‌خواند؛ نامعتبر ⇐ {}."""
    try:
        d = json.loads(request.body.decode("utf-8") or "{}") if request.body else {}
    except (ValueError, UnicodeDecodeError):
        return {}
    return d if isinstance(d, dict) else {}


def _error(code: str, message: str, status: int):
    """پاسخِ خطای JSON با کد و پیام."""
    return JsonResponse({"error": {"code": code, "message": message}}, status=status)


def _auth(request):
    """`(کارگر، None)` یا `(None، پاسخِ خطا)`؛ احرازِ هویتِ کارگر.

    (worker, None) or (None, error response)."""
    client = _client(request)
    if workers.too_many_failures(client):
        return None, _error("too_many_attempts", "Too many failed attempts; wait a few minutes.", 429)
    header = request.headers.get("Authorization", "")
    w = workers.authenticate(header[7:].strip()) if header.startswith("Worker ") else None
    if w is None:
        workers.note_failure(client)
        return None, _error("unauthorized", "The worker token is missing, wrong, or this worker was disabled.", 401)
    return w, None


@csrf_exempt
def pair(request):
    """POST /api/worker/pair ⇐ جفت‌سازیِ رایانهٔ دوم با کدِ جفت‌سازی؛ توکن برمی‌گرداند. تلاشِ ناموفقِ زیاد ⇐ ۴۲۹."""
    if request.method != "POST":
        return _error("method_not_allowed", "POST only", 405)
    client = _client(request)
    if workers.too_many_failures(client):
        return _error("too_many_attempts", "Too many failed attempts; wait a few minutes.", 429)
    d = _json(request)
    try:
        w, token = workers.pair(str(d.get("code") or ""), str(d.get("name") or ""), d.get("info") if isinstance(d.get("info"), dict) else {}, client)
    except workers.PairingError as e:
        workers.note_failure(client)
        return _error(e.code, str(e), 403)
    return JsonResponse({"token": token, "worker": {"id": w.pk, "name": w.name}, "protocol": workers.PROTOCOL})


def _record(w: WorkerNode, data: dict) -> None:
    """حسابداریِ یک hello را گزارش می‌دهد (نشستِ روشن، نمونهٔ منابع، خط‌های لاگِ خودِ عامل).

    Report bookkeeping of a hello (online session, resource sample, the agent's own log lines). Never raises."""
    from instai.ops import report

    info = data.get("info") if isinstance(data.get("info"), dict) else {}
    stats = data.get("stats") if isinstance(data.get("stats"), dict) else None
    report.record_heartbeat(w.name, stats=stats, version=str(info.get("instai") or "")[:20],
                            info={k: str(info[k])[:80] for k in ("gpu_name", "host", "os", "agent") if info.get(k)})
    if isinstance(data.get("log"), list):
        report.store_agent_log(w.name, data["log"])


@csrf_exempt
@lock_safe
def hello(request):
    """POST /api/worker/hello ⇐ کارگر خودش را معرفی می‌کند (GPU، VRAM، توان‌ها، مدل‌ها، نسخه) و آخرین دیدارش ثبت می‌شود."""
    w, err = _auth(request)
    if err:
        return err
    data = _json(request)
    workers.hello(w, data, _client(request))
    workers.reap_expired()
    _record(w, data)
    return JsonResponse({"protocol": workers.PROTOCOL, "worker": {"id": w.pk, "name": w.name}, "time": time.time()})


@csrf_exempt
@lock_safe
def claim(request):
    """POST /api/worker/claim ⇐ کارگر یک کارِ مناسبِ GPU را به‌صورت اتمیک با اجاره برمی‌دارد؛ کاری نبود `{"task": null}`."""
    w, err = _auth(request)
    if err:
        return err
    d = _json(request)
    if d.get("caps") is not None or d.get("free_mb") is not None:
        WorkerNode.objects.filter(pk=w.pk).update(**({"vram_free_mb": int(d["free_mb"])} if d.get("free_mb") is not None else {}))
        if isinstance(d.get("caps"), list):
            caps = workers.clean_caps(d["caps"])
            if caps != (w.capabilities or []):
                WorkerNode.objects.filter(pk=w.pk).update(capabilities=caps, info={**(w.info or {}), "had": workers.just_had(w, caps)})
                if set(caps) - set(w.capabilities or []):          # ابزاری برگشت: کارهای منتظر همین حالا دوباره نگاه می‌کنند
                    from instai.jobs import queue

                    queue.wake_waiting()
        w.refresh_from_db()
    from instai.ops import report

    report.record_heartbeat(w.name)                           # this PC is alive (the session row is touched at most every 10 s)
    deadline = time.time() + max(0.0, min(20.0, float(d.get("wait") or 0)))
    while True:
        workers.reap_expired()
        t = workers.claim(w)
        if t is not None:
            return JsonResponse({"task": workers.task_payload(t)})
        WorkerNode.objects.filter(pk=w.pk).update(last_seen=timezone.now())
        if time.time() >= deadline:
            return JsonResponse({"task": None})
        time.sleep(0.5)


def _task(request, pk: int):
    """کارِ راه‌دورِ داده‌شده را در صورتی که به همین کارگر سپرده شده برمی‌گرداند؛ وگرنه پاسخ خطا."""
    w, err = _auth(request)
    if err:
        return None, None, err
    t = RemoteTask.objects.filter(pk=pk, worker=w).first()
    if t is None:
        return None, None, _error("not_your_task", "This task is not assigned to this worker.", 403)
    return w, t, None


@csrf_exempt
def task_input(request, pk: int, name: str):
    """GET /api/worker/tasks/<id>/inputs/<name> ⇐ فایلِ ورودیِ کار را برای کارگر می‌فرستد؛ با `Range: bytes=N-` فقط ادامهٔ آن را (۲۰۶)."""
    w, t, err = _task(request, pk)
    if err:
        return err
    f = task_dir(t.pk) / "in" / Path(name).name
    if not f.is_file():
        raise Http404()
    size, asked = f.stat().st_size, re.fullmatch(r"bytes=(\d+)-", request.headers.get("Range") or "")
    start = int(asked[1]) if asked else 0
    if asked and start >= size:
        resp = _error("bad_range", "nothing after that byte", 416)
        resp["Content-Range"] = f"bytes */{size}"
        return resp
    fh = open(f, "rb")
    fh.seek(start)
    resp = FileResponse(fh, content_type="application/octet-stream", status=206 if asked else 200)
    resp["Content-Length"] = str(size - start)
    if asked:
        resp["Content-Range"] = f"bytes {start}-{size - 1}/{size}"
    return resp


@csrf_exempt
@lock_safe
def task_progress(request, pk: int):
    """POST /api/worker/tasks/<id>/progress ⇐ پیشرفت و متن را ثبت می‌کند و می‌گوید لغو خواسته شده یا نه."""
    w, t, err = _task(request, pk)
    if err:
        return err
    d = _json(request)
    cancel = workers.progress(t, w, float(d.get("progress") or 0), str(d.get("text") or ""))
    return JsonResponse({"cancel": bool(cancel)})


@csrf_exempt
def task_output(request, pk: int, name: str):
    """PUT /api/worker/tasks/<id>/outputs/<name> ⇐ فایلِ خروجی را از کارگر می‌گیرد (حداکثر `MAX_UPLOAD`، با کنترلِ checksum)، یک‌جا یا تکه‌تکه
    (`?offset=N&total=T`). GET ⇐ می‌گوید چقدرش رسیده، تا کارگر بعد از قطعیِ خط از همان‌جا ادامه دهد."""
    w, t, err = _task(request, pk)
    if err:
        return err
    if request.method not in ("PUT", "POST", "GET"):
        return _error("method_not_allowed", "PUT or GET only", 405)
    name = Path(name).name
    if not name or name.startswith("."):
        return _error("bad_name", "bad file name", 400)
    out = task_dir(t.pk) / "out"
    out.mkdir(parents=True, exist_ok=True)
    if request.method == "GET" or "offset" in request.GET:
        return _output_piece(request, out, name)
    part = out / (name + ".part")
    size, h = 0, hashlib.sha256()
    with open(part, "wb") as fh:
        while True:
            chunk = request.read(1 << 20)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_UPLOAD:
                fh.close()
                part.unlink(missing_ok=True)
                return _error("too_large", "file too large", 413)
            h.update(chunk)
            fh.write(chunk)
    want = request.headers.get("X-Content-SHA256")
    if want and want.lower() != h.hexdigest():
        part.unlink(missing_ok=True)
        return _error("checksum_mismatch", "the upload was corrupted; send it again", 422)
    part.replace(out / name)
    return JsonResponse({"ok": True, "size": size, "sha256": h.hexdigest()})


def _output_piece(request, out: Path, name: str):
    """یک تکهٔ فایلِ خروجی، یا (GET) این‌که چقدرش رسیده. تکه اول کامل خوانده می‌شود و بعد نوشته، پس تکهٔ نیمه‌کارهٔ خطِ قطع‌شده فایل را خراب نمی‌کند.

    نامِ فایلِ نیمه چکیدهٔ کلِ فایل را دارد، تا تکه‌های دو بارِ جداگانهٔ همان کار با هم قاطی نشوند. جایِ نادرست ⇒ ۴۰۹؛ چکیدهٔ نادرست در پایان ⇒ ۴۲۲ و از اول."""
    sha = (request.headers.get("X-Content-SHA256") or "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        return _error("checksum_missing", "X-Content-SHA256 of the whole file is needed", 400)
    part = out / f"{name}.{sha[:16]}.part"
    have = part.stat().st_size if part.exists() else 0
    if request.method == "GET":
        now = _sha_of(out / name) if not have and (out / name).is_file() else ""
        done = bool(now) and (now == sha or _packed_mark(out, name, sha).is_file())
        return JsonResponse({"size": (out / name).stat().st_size if done else have, "complete": done, "packs": [packing.KIND], **({"sha256": now} if done else {})})
    pack = request.GET.get("pack") or ""
    if pack and pack != packing.KIND:
        return _error("bad_pack", "unknown packing", 400)
    try:
        offset, total = int(request.GET["offset"]), int(request.GET.get("total") or 0)
    except ValueError:
        return _error("bad_offset", "offset and total are numbers", 400)
    if total <= 0 or total > MAX_UPLOAD:
        return _error("too_large", "bad total size", 413)
    piece = request.read(MAX_PIECE + 1)
    if (not piece and offset != total) or len(piece) > MAX_PIECE or offset + len(piece) > total or len(piece) != int(request.headers.get("Content-Length") or 0):
        return _error("bad_piece", "the piece is broken; send it again", 400)
    if not offset and not part.exists() and (out / name).is_file() and _sha_of(out / name) == sha:
        return JsonResponse({"ok": True, "size": total, "complete": True, "sha256": sha})      # it had arrived; only the site's answer was lost
    put, have = pieces.add(part, offset, piece)                # measured and written under one lock: a piece that was sent twice is written once
    if not put:
        return _error("wrong_offset", f"{have} bytes have arrived", 409)
    if have < total:
        return JsonResponse({"ok": True, "size": have, "complete": False})
    if _sha_of(part) != sha:
        part.unlink(missing_ok=True)
        return _error("checksum_mismatch", "the upload was corrupted; send it again", 422)
    if pack:                                                   # a picture made small for a slow line: it becomes a PNG again here
        try:
            packing.unpack(part, out / name)
        except ValueError as e:
            part.unlink(missing_ok=True)
            return _error("checksum_mismatch", str(e), 422)
        part.unlink(missing_ok=True)
        mark = _packed_mark(out, name, sha)
        mark.parent.mkdir(exist_ok=True)
        mark.touch()
        sha = _sha_of(out / name)
    else:
        part.replace(out / name)
    for left in out.glob(f"{glob.escape(name)}.*.part"):       # an earlier attempt of the same task
        left.unlink(missing_ok=True)
    return JsonResponse({"ok": True, "size": have, "complete": True, "sha256": sha})


def _packed_mark(out: Path, name: str, sha: str) -> Path:
    """نشانهٔ «این عکس کوچک‌شده رسید و باز شد»، بیرون از پوشهٔ خروجی؛ تا اگر فقط جوابِ سایت گم شد دوباره فرستاده نشود."""
    return out.parent / "unpacked" / f"{name}.{sha[:16]}"


def _sha_of(path: Path) -> str:
    """چکیدهٔ sha256 ِ یک فایل (تکه‌تکه خوانده می‌شود)."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@csrf_exempt
@lock_safe
def task_finish(request, pk: int):
    """POST /api/worker/tasks/<id>/finish ⇐ پایانِ کار (موفق/ناموفق، قابلِ تلاش یا نه، نتیجه، ثانیه‌ها) را ثبت می‌کند."""
    w, t, err = _task(request, pk)
    if err:
        return err
    d = _json(request)
    ok = bool(d.get("ok"))
    if ok:   # a "successful" task whose promised files did not arrive is a failure, never silently half done
        got = {f.name for f in (task_dir(t.pk) / "out").glob("*") if f.is_file() and not f.name.endswith(".part")}
        missing = [n for n in (d.get("outputs") or []) if Path(n).name not in got]
        if missing:
            ok, d["error"], d["retryable"] = False, "outputs missing on the main PC: " + ", ".join(missing[:3]), True
    done = workers.finish(t, w, ok, str(d.get("error") or ""), bool(d.get("retryable", True)), d.get("result") if isinstance(d.get("result"), dict) else {},
                          float(d["seconds"]) if d.get("seconds") is not None else None, code=str(d.get("code") or ""))
    return JsonResponse({"ok": done})


urlpatterns = [
    path("worker/pair", pair),
    path("worker/hello", hello),
    path("worker/claim", claim),
    path("worker/tasks/<int:pk>/inputs/<str:name>", task_input),
    path("worker/tasks/<int:pk>/progress", task_progress),
    path("worker/tasks/<int:pk>/outputs/<str:name>", task_output),
    path("worker/tasks/<int:pk>/finish", task_finish),
]
