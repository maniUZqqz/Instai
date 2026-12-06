"""API نردبان: صفحهٔ بازبینیِ یک سریال (مرحله‌های توسعه) و یک قسمت (همهٔ مرحله‌ها): نسخه‌ها، ذخیره، تولید، تأیید، پس‌گرفتن، بازگردانی و مقایسه. برای هر عمل یک جفت نما هست: `series_*` و `episode_*` که به یک تابعِ مشترکِ زیرخط‌دار می‌رسند. فراخوان: `instai/api.py`.

Studio ladder API: the review screen of a series (development stages) and of an episode (all stages): versions, edit, generate, approve, restore, compare."""
from __future__ import annotations

from django.shortcuts import get_object_or_404
from django.urls import path
from rest_framework.decorators import api_view
from rest_framework.response import Response

from instai.core.errors import DomainError
from instai.jobs import queue
from instai.jobs.api import job_response
from instai.story.models import Episode, Series

from . import ladder, selftest
from .ladder_stages import public as catalogue


def _series(pk) -> Series:
    """سریال را با صفحه می‌گیرد (۴۰۴ اگر نبود)."""
    return get_object_or_404(Series.objects.select_related("page"), pk=pk)


def _ep(pk) -> Episode:
    """قسمت را با سریال و صفحه می‌گیرد."""
    return get_object_or_404(Episode.objects.select_related("series__page"), pk=pk)


def _target(request, series_pk=None, ep_pk=None):
    """`(سریال، قسمت یا None)` از نشانی؛ یک مرحله باید به محدودهٔ درست تعلق داشته باشد.

    (series, episode or None) of the URL; a stage must belong to the right scope."""
    if ep_pk is not None:
        e = _ep(ep_pk)
        return e.series, e
    return _series(series_pk), None


def _stage_check(key: str, ep) -> dict:
    """مرحله را می‌گیرد و اگر متعلق به قسمت است و قسمت داده نشده خطای اعتبارسنجی می‌دهد."""
    st = ladder.stage(key)
    if st["scope"] == "episode" and ep is None:
        raise DomainError("validation_error", "این مرحله به قسمت تعلق دارد.", http_status=400, message_en="This stage belongs to an episode.")
    return st


@api_view(["GET"])
def series_ladder(request, pk):
    """GET /api/series/<pk>/ladder ⇐ جدولِ مرحله‌های توسعهٔ سریال (پیش از آن عبورِ خودکار)."""
    s = _series(pk)
    ladder.auto_pass(s, None)
    return Response(ladder.payload(s, None))


@api_view(["GET"])
def episode_ladder(request, pk):
    """GET /api/episodes/<pk>/ladder ⇐ جدولِ همهٔ مرحله‌های قسمت."""
    e = _ep(pk)
    ladder.auto_pass(e.series, e)
    return Response(ladder.payload(e.series, e))


@api_view(["GET"])
def ladder_catalogue(request):
    """GET /api/ladder/catalogue ⇐ فهرستِ مرحله‌ها و فازها (برچسب‌های فارسی/انگلیسی، ستون‌ها/فیلدها)."""
    return Response(catalogue())


def _save(request, s, e, key):
    """دادهٔ یک مرحله را به‌عنوانِ نسخهٔ تازه ذخیره می‌کند (دادهٔ خالی ⇐ خطا)."""
    st = _stage_check(key, e)
    d = request.data if isinstance(request.data, dict) else {}
    if not isinstance(d.get("data"), dict):
        raise DomainError("validation_error", "داده لازم است.", http_status=400, message_en="Data is required.", details={"data": ["required"]})
    ladder.save_version(s, e, st["key"], d["data"], author="human", note=str(d.get("note") or "edited")[:300])
    return Response(ladder.payload(s, e))


@api_view(["PUT"])
def series_stage_save(request, pk, key):
    """PUT /api/series/<pk>/ladder/<key> ⇐ ذخیرهٔ مرحلهٔ سریال به‌صورت نسخهٔ تازه."""
    s, e = _target(request, series_pk=pk)
    return _save(request, s, e, key)


@api_view(["PUT"])
def episode_stage_save(request, pk, key):
    """PUT /api/episodes/<pk>/ladder/<key> ⇐ ذخیرهٔ مرحلهٔ قسمت به‌صورت نسخهٔ تازه."""
    s, e = _target(request, ep_pk=pk)
    return _save(request, s, e, key)


def _generate(request, s, e, key):
    """تولیدِ مرحله با مدل را در صف می‌گذارد (مرحله‌ای که تولیدِ خودکار ندارد ⇐ conflict)."""
    st = _stage_check(key, e)
    if st["gen"] is None:
        raise DomainError("conflict", "این مرحله با هوش مصنوعی ساخته نمی‌شود.", http_status=409, message_en="This stage is not written by a model.")
    lang = str(request.data.get("language") or request.headers.get("X-Lang") or "")[:2]
    payload = {"series_id": s.pk, "episode_id": e.pk if e else None, "stage": key, "instruction": str(request.data.get("instruction") or "")[:1000], "language": lang}
    return job_response(queue.enqueue("studio.ladder", payload, page=s.page_id, episode=e, title=f"{st['fa']}"))


@api_view(["POST"])
def series_stage_generate(request, pk, key):
    """POST /api/series/<pk>/ladder/<key>/generate ⇐ تولیدِ مرحلهٔ سریال با مدل."""
    s, e = _target(request, series_pk=pk)
    return _generate(request, s, e, key)


@api_view(["POST"])
def episode_stage_generate(request, pk, key):
    """POST /api/episodes/<pk>/ladder/<key>/generate ⇐ تولیدِ مرحلهٔ قسمت با مدل."""
    s, e = _target(request, ep_pk=pk)
    return _generate(request, s, e, key)


def _approve(request, s, e, key, what):
    """تأیید یا پس‌گرفتنِ مرحله (`what`) و برگرداندنِ جدولِ تازه."""
    _stage_check(key, e)
    if what == "approve":
        num = request.data.get("version") if isinstance(request.data, dict) else None
        ladder.approve(s, e, key, int(num) if num else None)
        ladder.auto_pass(s, e)
    else:
        ladder.revoke(s, e, key)
    return Response(ladder.payload(s, e))


@api_view(["POST"])
def series_stage_approve(request, pk, key):
    """POST /api/series/<pk>/ladder/<key>/approve ⇐ تأییدِ مرحلهٔ سریال."""
    s, e = _target(request, series_pk=pk)
    return _approve(request, s, e, key, "approve")


@api_view(["POST"])
def series_stage_revoke(request, pk, key):
    """POST /api/series/<pk>/ladder/<key>/revoke ⇐ پس‌گرفتنِ تأییدِ مرحلهٔ سریال."""
    s, e = _target(request, series_pk=pk)
    return _approve(request, s, e, key, "revoke")


@api_view(["POST"])
def episode_stage_approve(request, pk, key):
    """POST /api/episodes/<pk>/ladder/<key>/approve ⇐ تأییدِ مرحلهٔ قسمت."""
    s, e = _target(request, ep_pk=pk)
    return _approve(request, s, e, key, "approve")


@api_view(["POST"])
def episode_stage_revoke(request, pk, key):
    """POST /api/episodes/<pk>/ladder/<key>/revoke ⇐ پس‌گرفتنِ تأییدِ مرحلهٔ قسمت."""
    s, e = _target(request, ep_pk=pk)
    return _approve(request, s, e, key, "revoke")


def _version(s, e, key, number):
    """نسخهٔ شمارهٔ داده‌شده را می‌گیرد (۴۰۴ اگر نبود)."""
    _stage_check(key, e)
    d = ladder.doc(s, e, key)
    v = ladder.version(d, int(number)) if d else None
    if v is None:
        raise DomainError("not_found", http_status=404)
    return v


@api_view(["GET"])
def series_stage_version(request, pk, key, number):
    """GET /api/series/<pk>/ladder/<key>/versions/<n> ⇐ یک نسخهٔ مرحلهٔ سریال با محتوا."""
    s, e = _target(request, series_pk=pk)
    return Response(ladder.version_dict(_version(s, e, key, number), data=True))


@api_view(["GET"])
def episode_stage_version(request, pk, key, number):
    """GET /api/episodes/<pk>/ladder/<key>/versions/<n> ⇐ یک نسخهٔ مرحلهٔ قسمت با محتوا."""
    s, e = _target(request, ep_pk=pk)
    return Response(ladder.version_dict(_version(s, e, key, number), data=True))


def _diff(request, s, e, key):
    """تفاوتِ دو نسخه (`a` و `b` در query) را برمی‌گرداند."""
    a, b = int(request.query_params.get("a") or 0), int(request.query_params.get("b") or 0)
    va, vb = _version(s, e, key, a), _version(s, e, key, b)
    return Response({"a": a, "b": b, "changes": ladder.diff(va.data, vb.data)})


@api_view(["GET"])
def series_stage_diff(request, pk, key):
    """GET /api/series/<pk>/ladder/<key>/diff?a=&b= ⇐ مقایسهٔ دو نسخهٔ مرحلهٔ سریال."""
    s, e = _target(request, series_pk=pk)
    return _diff(request, s, e, key)


@api_view(["GET"])
def episode_stage_diff(request, pk, key):
    """GET /api/episodes/<pk>/ladder/<key>/diff?a=&b= ⇐ مقایسهٔ دو نسخهٔ مرحلهٔ قسمت."""
    s, e = _target(request, ep_pk=pk)
    return _diff(request, s, e, key)


def _restore(request, s, e, key):
    """نسخهٔ قدیمی را برمی‌گرداند و جدولِ تازه را می‌دهد."""
    _stage_check(key, e)
    ladder.restore(s, e, key, int(request.data.get("version") or 0))
    return Response(ladder.payload(s, e))


@api_view(["POST"])
def series_stage_restore(request, pk, key):
    """POST /api/series/<pk>/ladder/<key>/restore ⇐ بازگردانیِ نسخه در مرحلهٔ سریال."""
    s, e = _target(request, series_pk=pk)
    return _restore(request, s, e, key)


@api_view(["POST"])
def episode_stage_restore(request, pk, key):
    """POST /api/episodes/<pk>/ladder/<key>/restore ⇐ بازگردانیِ نسخه در مرحلهٔ قسمت."""
    s, e = _target(request, ep_pk=pk)
    return _restore(request, s, e, key)


@api_view(["GET", "POST"])
def studio_selftest(request):
    """GET: آخرین گزارشِ خودآزمونِ خودکار (چه گذشت، چه رد شد و چرا، کی).

    GET: the latest automatic self-test report (what passed, what was skipped and why, when). POST {gpu, only}: run it now."""
    if request.method == "POST":
        d = request.data if isinstance(request.data, dict) else {}
        gpu = bool(d.get("gpu"))
        return job_response(queue.enqueue("studio.selftest", {"gpu": gpu, "only": [str(k) for k in (d.get("only") or [])][:12]}, title="آزمون خودکار استودیو" + (" (با GPU)" if gpu else "")))
    from instai.jobs.models import Job

    rep = selftest.load_report()
    busy = Job.objects.filter(kind="studio.selftest", status__in=[Job.QUEUED, Job.RUNNING]).exists()
    return Response({"report": rep, "running": busy, "current_stamp": selftest.stamp(), "stale": bool(rep and rep.get("stamp") != selftest.stamp()),
                     "checks": [{"key": c["key"], "group": c["group"], "fa": c["fa"], "en": c["en"]} for c in selftest.CHECKS]})


urlpatterns = [
    path("studio/selftest", studio_selftest),
    path("ladder/catalogue", ladder_catalogue),
    path("series/<int:pk>/ladder", series_ladder),
    path("series/<int:pk>/ladder/<str:key>", series_stage_save),
    path("series/<int:pk>/ladder/<str:key>/generate", series_stage_generate),
    path("series/<int:pk>/ladder/<str:key>/approve", series_stage_approve),
    path("series/<int:pk>/ladder/<str:key>/revoke", series_stage_revoke),
    path("series/<int:pk>/ladder/<str:key>/restore", series_stage_restore),
    path("series/<int:pk>/ladder/<str:key>/diff", series_stage_diff),
    path("series/<int:pk>/ladder/<str:key>/versions/<int:number>", series_stage_version),
    path("episodes/<int:pk>/ladder", episode_ladder),
    path("episodes/<int:pk>/ladder/<str:key>", episode_stage_save),
    path("episodes/<int:pk>/ladder/<str:key>/generate", episode_stage_generate),
    path("episodes/<int:pk>/ladder/<str:key>/approve", episode_stage_approve),
    path("episodes/<int:pk>/ladder/<str:key>/revoke", episode_stage_revoke),
    path("episodes/<int:pk>/ladder/<str:key>/restore", episode_stage_restore),
    path("episodes/<int:pk>/ladder/<str:key>/diff", episode_stage_diff),
    path("episodes/<int:pk>/ladder/<str:key>/versions/<int:number>", episode_stage_version),
]
