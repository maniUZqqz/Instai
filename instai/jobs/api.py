"""API کارها و پایشِ صف: فهرست/جزئیات/لاگِ کارها، لغو و تلاشِ دوباره و صفحهٔ پایش. فراخوان: `instai/api.py`.

Jobs and queue monitor."""
from __future__ import annotations

from datetime import timedelta

from django.shortcuts import get_object_or_404
from django.urls import path
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from instai.core.error_text import friendly

from . import queue
from .models import Job, JobLog, Worker
from .progress_text import persian


class JobSerializer(serializers.ModelSerializer):
    """کارِ صف را به JSON تبدیل می‌کند، همراه فیلدِ `activity` (چه می‌شود، برای چه، روی کدام دستگاه)."""

    activity = serializers.SerializerMethodField()   # what is happening, for what, on which model/device (jobs/describe.py)

    class Meta:
        """مدل `Job` و فهرستِ فیلدهای نمایش‌داده‌شده."""

        model = Job
        fields = ["id", "kind", "resource", "title", "status", "payload", "result", "progress", "progress_text", "priority", "attempts",
                  "max_attempts", "run_after", "timeout_sec", "cancel_requested", "error", "error_code", "waiting_reason", "created_at",
                  "started_at", "finished_at", "duration_sec", "gpu_seconds", "estimated_sec", "page", "episode", "parent", "idempotency_key",
                  "live", "activity", "window", "ready_at", "first_started_at", "waiting_since", "wait_code", "deferrals", "node"]

    def to_representation(self, job: Job) -> dict:
        """خطای کار با سطرِ اولِ فارسی بیرون می‌رود (`core/error_text.py`)."""
        data = super().to_representation(job)
        data["error"] = friendly(data.get("error") or "", job.error_code)
        data["waiting_reason"] = persian(data.get("waiting_reason") or "")
        return data

    def get_activity(self, job: Job) -> dict:
        """توضیحِ فارسی/انگلیسیِ کار را از `describe.activity` می‌گیرد (با کشِ یک درخواست)."""
        from .describe import activity

        cache = self.context.setdefault("_activity_cache", {}) if isinstance(self.context, dict) else {}
        return activity(job, cache)


def job_response(job: Job, status: int = 202) -> Response:
    """پاسخِ `{"job": ...}` با کدِ HTTP داده‌شده (پیش‌فرض ۲۰۲ = پذیرفته شد، در صف است) برای هر API که کار می‌سازد."""
    return Response({"job": JobSerializer(job).data}, status=status)


@api_view(["GET"])
def jobs(request):
    """GET /api/jobs ⇐ فهرستِ کارها با فیلترِ `status`، `episode`، ... و `limit`."""
    qs = Job.objects.select_related("page", "episode__series__page")
    q = request.query_params
    if q.get("status"):
        qs = qs.filter(status__in=q["status"].split(","))
    if q.get("episode"):
        qs = qs.filter(episode_id=q["episode"])
    if q.get("page"):
        qs = qs.filter(page_id=q["page"])
    if q.get("kind"):
        qs = qs.filter(kind__startswith=q["kind"])
    return Response(JobSerializer(qs[: int(q.get("limit", 100))], many=True).data)


@api_view(["GET"])
def job_detail(request, pk):
    """GET /api/jobs/<id> ⇐ یک کار."""
    job = get_object_or_404(Job.objects.select_related("page", "episode__series__page"), pk=pk)
    return Response(JobSerializer(job).data)


@api_view(["GET"])
def job_logs(request, pk):
    """GET /api/jobs/<id>/logs?after=<id> ⇐ لاگ‌های کار (تا ۵۰۰ تا) با متنِ فارسی و انگلیسی."""
    after = int(request.query_params.get("after", 0))
    logs = JobLog.objects.filter(job_id=pk, id__gt=after).order_by("id")[:500]
    from . import logtext

    return Response([{"id": l.id, "at": l.at, "level": l.level, "message": l.message, "code": l.code, "text_fa": logtext.texts(l.code, l.params)[0],
                      "text_en": logtext.texts(l.code, l.params)[1]} for l in logs])


@api_view(["POST"])
def job_cancel(request, pk):
    """POST /api/jobs/<id>/cancel ⇐ درخواستِ لغو (اگر در حال اجراست در نخستین نقطهٔ بازبینی می‌ایستد)."""
    job = get_object_or_404(Job, pk=pk)
    return Response(JobSerializer(queue.request_cancel(job)).data)


@api_view(["POST"])
def job_retry(request, pk):
    """POST /api/jobs/<id>/retry ⇐ کارِ تمام‌شده/ناموفق را از نو در صف می‌گذارد؛ کارِ در صف/در حال اجرا بدون تغییر برمی‌گردد."""
    job = get_object_or_404(Job, pk=pk)
    if job.status in (Job.QUEUED, Job.RUNNING):
        return Response(JobSerializer(job).data)
    if job.episode_id and (job.kind.startswith("prod.") or job.kind == "remotion.render"):
        from instai.story import services

        services.resume_failed(job.episode)      # قسمت هم از «ناموفق» بیرون می‌آید، وگرنه فیلم ساخته می‌شود و قسمت ناموفق می‌ماند
    return Response(JobSerializer(queue.requeue(job, reset_attempts=True)).data)


def tick_errors_of(w: Worker) -> list[dict]:
    """گام‌های خودکارسازیِ تیکِ ۳۰ثانیه‌ای این کارگر که بارِ قبل شکست خوردند (`worker.run_tick_steps`) با نام.

    The automation steps of this worker's 30-second tick that failed last time (see worker.run_tick_steps), named in both languages."""
    from .worker import TICK_LABELS

    out = []
    for key, e in ((w.info or {}).get("tick_errors") or {}).items():
        fa, en = TICK_LABELS.get(key, (key, key))
        out.append({"step": key, "label_fa": fa, "label_en": en, "since": e.get("at"), "error": e.get("error", "")})
    return out


@api_view(["GET"])
def monitor(request):
    """صف + کارگرها + GPU در یک فراخوانی برای مانیتورِ تولید.

    Queue + workers + GPU in one call for the production monitor."""
    from instai.core import hardware
    now = timezone.now()
    rel = ("page", "episode__series__page")
    active = Job.objects.filter(status__in=[Job.QUEUED, Job.RUNNING]).select_related(*rel).order_by("status", "-priority", "id")[:100]
    recent = Job.objects.filter(status__in=[Job.SUCCEEDED, Job.FAILED, Job.CANCELLED]).select_related(*rel).order_by("-finished_at", "-id")[:30]
    workers = [{"name": w.name, "pid": w.pid, "alive": bool(w.last_seen and now - w.last_seen < timedelta(seconds=30)), "last_seen": w.last_seen,
                "current_jobs": w.current_jobs, "info": w.info, "tick_errors": tick_errors_of(w)} for w in Worker.objects.all()]
    gpu = hardware.shown_gpu()
    holder = Job.objects.filter(status=Job.RUNNING, resource="gpu").first()
    return Response({"active": JobSerializer(active, many=True).data, "recent": JobSerializer(recent, many=True).data, "workers": workers,
                     "gpu": gpu, "gpu_note": "" if gpu else hardware.gpu_note(), "gpu_holder": holder.pk if holder else None,
                     "gpu_busy_reason": persian(holder.waiting_reason) if holder else "",
                     "worker_alive": any(w["alive"] for w in workers)})


from . import api_workers, worker_api  # noqa: E402  (worker PCs: pairing, tasks, devices)

urlpatterns = [
    *api_workers.urlpatterns,
    *worker_api.urlpatterns,
    path("jobs", jobs),
    path("jobs/<int:pk>", job_detail),
    path("jobs/<int:pk>/logs", job_logs),
    path("jobs/<int:pk>/cancel", job_cancel),
    path("jobs/<int:pk>/retry", job_retry),
    path("monitor", monitor),
]
