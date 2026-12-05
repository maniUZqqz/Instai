"""مدل‌های دیتابیسِ صفِ کار: `Job` (کارِ صف)، `JobLog` (لاگِ هر کار)، `Worker` (فرایندِ کارگرِ همین رایانه)، `WorkerNode` و `PairingCode` (رایانهٔ
دوم)، `RemoteTask` (کارِ GPU که به رایانهٔ دوم سپرده شده).
"""
from __future__ import annotations

from django.db import models


class Job(models.Model):
    """یک مدخلِ صفِ ماندگار روی دیتابیس.

    Durable DB-backed queue entry. Claimed atomically, leased with heartbeat, retried with backoff, cancellable."""

    QUEUED, RUNNING, SUCCEEDED, FAILED, CANCELLED = "queued", "running", "succeeded", "failed", "cancelled"
    STATUS = [(s, s) for s in (QUEUED, RUNNING, SUCCEEDED, FAILED, CANCELLED)]
    RESOURCES = [("cpu", "cpu"), ("gpu", "gpu"), ("net", "net")]

    kind = models.CharField(max_length=60)               # e.g. story.script, prod.keyframes, prod.assemble, bench.run
    resource = models.CharField(max_length=4, choices=RESOURCES, default="cpu")
    title = models.CharField(max_length=200, blank=True, default="")
    status = models.CharField(max_length=10, choices=STATUS, default=QUEUED, db_index=True)
    payload = models.JSONField(default=dict, blank=True)
    result = models.JSONField(default=dict, blank=True)
    progress = models.FloatField(default=0.0)
    progress_text = models.CharField(max_length=300, blank=True, default="")
    priority = models.IntegerField(default=0)            # higher first
    idempotency_key = models.CharField(max_length=160, null=True, blank=True, unique=True)
    attempts = models.IntegerField(default=0)
    max_attempts = models.IntegerField(default=3)
    run_after = models.DateTimeField(auto_now_add=True, db_index=True)
    timeout_sec = models.IntegerField(default=3600)
    lease_owner = models.CharField(max_length=80, blank=True, default="")
    lease_expires = models.DateTimeField(null=True, blank=True)
    heartbeat_at = models.DateTimeField(null=True, blank=True)
    cancel_requested = models.BooleanField(default=False)
    error = models.TextField(blank=True, default="")
    error_code = models.CharField(max_length=40, blank=True, default="")
    waiting_reason = models.CharField(max_length=200, blank=True, default="")  # e.g. "GPU busy: another program uses 8.1 GB"
    live = models.JSONField(default=dict, blank=True)    # what the job is doing right now: phase, model, device, tokens, step (see jobs/describe.py)
    # platform queue (0.6.0): waiting is not failing
    window = models.CharField(max_length=11, blank=True, default="")   # "02:00-07:00": claimed only inside this local-time window (scheduled downloads)
    ready_at = models.DateTimeField(null=True, blank=True)             # the first moment the job was allowed to start (queue wait = first_started_at - ready_at)
    first_started_at = models.DateTimeField(null=True, blank=True)
    waiting_since = models.DateTimeField(null=True, blank=True)        # since when the job waits for a computer / service (see wait_code)
    wait_code = models.CharField(max_length=40, blank=True, default="")   # worker_offline | worker_lost | ollama_down | comfy_down | gpu_busy | window | scheduled
    deferrals = models.IntegerField(default=0)                         # how many times it went back to the queue to wait (never counts as an attempt)
    lost_count = models.IntegerField(default=0)                        # how many times the worker process died while it ran (also not an attempt, up to a limit)
    node = models.CharField(max_length=80, blank=True, default="")     # the computer that did the GPU work ("" = this PC, or no GPU work)
    devices = models.JSONField(default=dict, blank=True)               # {computer name: GPU seconds} (this PC is "local")
    # accounting
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    duration_sec = models.FloatField(null=True, blank=True)
    gpu_seconds = models.FloatField(default=0.0)
    estimated_sec = models.FloatField(null=True, blank=True)
    # links
    page = models.ForeignKey("pages.ContentPage", null=True, blank=True, on_delete=models.SET_NULL, related_name="jobs")
    episode = models.ForeignKey("story.Episode", null=True, blank=True, on_delete=models.SET_NULL, related_name="jobs")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children")

    class Meta:
        """تازه‌ترین اول؛ شاخص روی (وضعیت، منبع، اولویت، زمان) برای برداشتنِ سریعِ کارِ بعدی."""

        ordering = ["-id"]
        indexes = [models.Index(fields=["status", "resource", "priority", "run_after"])]

    @property
    def active(self) -> bool:
        """True اگر کار در صف یا در حال اجراست."""
        return self.status in (self.QUEUED, self.RUNNING)


class JobLog(models.Model):
    """یک خطِ لاگِ کار (زمان، سطح، متنِ فنی، کدِ ترجمه‌پذیر و پارامترها)."""

    job = models.ForeignKey(Job, related_name="logs", on_delete=models.CASCADE)
    at = models.DateTimeField(auto_now_add=True)
    level = models.CharField(max_length=8, default="info")
    message = models.TextField()                                   # the technical / English text (search, old rows, anything without a code)
    code = models.CharField(max_length=40, blank=True, default="")  # a line with a code is shown in the interface language (jobs/logtext.py)
    params = models.JSONField(default=dict, blank=True)

    class Meta:
        """به ترتیبِ ثبت."""

        ordering = ["id"]


class Worker(models.Model):
    """یک ردیفِ ضربان برای هر پردازهٔ کارگر (رابط نشان می‌دهد کارگر زنده است یا نه).

    Heartbeat row per worker process (the UI shows whether a worker is alive)."""

    name = models.CharField(max_length=80, unique=True)
    pid = models.IntegerField(default=0)
    started_at = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(null=True, blank=True)
    current_jobs = models.JSONField(default=list, blank=True)
    info = models.JSONField(default=dict, blank=True)


class WorkerNode(models.Model):
    """رایانهٔ دوم (PC B) که از راهِ LAN جفت شده است.

    A second computer (PC B) paired over the LAN. It pulls RemoteTasks over HTTP with a token (never the other way round).
    Only the SHA-256 of the token is stored."""

    name = models.CharField(max_length=80, unique=True)
    token_hash = models.CharField(max_length=64, db_index=True)
    enabled = models.BooleanField(default=True)
    address = models.CharField(max_length=80, blank=True, default="")      # last seen client address
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(null=True, blank=True)
    gpu_name = models.CharField(max_length=120, blank=True, default="")
    vram_total_mb = models.IntegerField(default=0)
    vram_free_mb = models.IntegerField(default=0)
    capabilities = models.JSONField(default=list, blank=True)             # ["comfy:wan22_i2v_a14b_fp8", "voice:moss", ...]
    models_info = models.JSONField(default=dict, blank=True)              # what the worker reported it has
    measured = models.JSONField(default=dict, blank=True)                 # measured speeds from the per-worker benchmark
    info = models.JSONField(default=dict, blank=True)                     # agent version, os, python
    current_task = models.IntegerField(null=True, blank=True)

    class Meta:
        """به ترتیبِ نام."""

        ordering = ["name"]


class PairingCode(models.Model):
    """کدِ کوتاه‌عمرِ یک‌بارمصرف که روی PC A نشان داده و یک بار روی PC B تایپ می‌شود.

    A short-lived one-time code shown on PC A and typed once on PC B. Only a hash is stored."""

    code_hash = models.CharField(max_length=64, db_index=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class RemoteTask(models.Model):
    """کارِ محاسباتیِ خالص (گرافِ ComfyUI، فراخوانیِ صدا، بنچمارک) با فایل‌های ورودی و خروجیِ صریح که یک کارگر آن را برمی‌دارد.

    Pure compute work (a ComfyUI graph, a voice call, a benchmark) with explicit input and output FILES, claimed atomically by a
    worker with a lease and a heartbeat. The user-facing unit stays the local Job; its handler waits for the task."""

    QUEUED, RUNNING, SUCCEEDED, FAILED, CANCELLED = "queued", "running", "succeeded", "failed", "cancelled"
    STATUS = [(s, s) for s in (QUEUED, RUNNING, SUCCEEDED, FAILED, CANCELLED)]
    kind = models.CharField(max_length=40)                                 # comfy.graph | voice.tts | voice.sfx | voice.music | bench.node
    status = models.CharField(max_length=10, choices=STATUS, default=QUEUED, db_index=True)
    payload = models.JSONField(default=dict, blank=True)
    needs = models.JSONField(default=list, blank=True)                     # capabilities the worker must have
    vram_mb = models.IntegerField(default=0)                               # free VRAM the task needs on that PC
    priority = models.IntegerField(default=0)
    target_worker = models.ForeignKey(WorkerNode, null=True, blank=True, on_delete=models.SET_NULL, related_name="pinned_tasks")
    job = models.ForeignKey(Job, null=True, blank=True, on_delete=models.SET_NULL, related_name="remote_tasks")
    worker = models.ForeignKey(WorkerNode, null=True, blank=True, on_delete=models.SET_NULL, related_name="tasks")
    lease_expires = models.DateTimeField(null=True, blank=True)
    attempts = models.IntegerField(default=0)
    max_attempts = models.IntegerField(default=2)
    cancel_requested = models.BooleanField(default=False)
    progress = models.FloatField(default=0.0)
    progress_text = models.CharField(max_length=300, blank=True, default="")
    result = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True, default="")
    error_code = models.CharField(max_length=40, blank=True, default="")   # "worker_lost": the worker vanished (not the task's fault)
    retryable = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    seconds = models.FloatField(null=True, blank=True)

    class Meta:
        """بر پایهٔ اولویت (بیشتر اول) و شناسه؛ شاخصِ برداشتن."""

        ordering = ["-priority", "id"]
        indexes = [models.Index(fields=["status", "priority", "id"])]
