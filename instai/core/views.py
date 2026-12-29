"""نمایش‌های پایه: سلامت، سخت‌افزار، پخشِ فایل‌های ساخته‌شده (با Range برای پرشِ ویدئو) و پوستهٔ صفحهٔ React. فراخوان: `instai/urls.py` و `core/urls.py`. `mode_view` حالتِ سبکِ سرور را می‌گوید و `spa` در حالتِ سرور نوارِ سبک و ردیابِ بازدید را به صفحه می‌چسباند (`core/insight.py`).

Core views: health, hardware detection, media serving (with Range for video seeking) and the SPA shell."""
from __future__ import annotations

import mimetypes
import os
import re
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from . import hardware, lightmode, runtime


@api_view(["GET"])
def health(request):
    """سلامتِ ارزان: زنده‌بودن و آماده‌بودن (`/api/health`)؛ نسخه و وضعیتِ دیتابیس.

    Cheap liveness + readiness: database, worker heartbeat, ffmpeg, free disk."""
    db_ok, workers = True, 0
    try:
        from instai.jobs.models import Worker

        workers = Worker.objects.filter(last_seen__gte=timezone.now() - timedelta(seconds=30)).count()
    except Exception:  # noqa: BLE001 - e.g. database not migrated yet: report it instead of failing
        db_ok = False
    ff = runtime.ffmpeg_info()
    d = hardware.disk_info(runtime.media_root())
    return Response({"ok": db_ok, "version": settings.VERSION, "db": db_ok, "workers": workers,
                     "ffmpeg": bool(ff["ffmpeg"]), "disk_free_gb": d["free_gb"], "time": timezone.now().isoformat(),
                     "light_mode": lightmode.is_light()})


@api_view(["GET"])
def hardware_view(request):
    """GET /api/system/hardware ⇐ نتیجهٔ `hardware.detect_all` (با `?refresh=1` کش را رد می‌کند)."""
    return Response(hardware.detect_all(refresh=request.query_params.get("refresh") in ("1", "true")))


# ------------------------------------------------------------------ media (Range support: Chrome needs it to seek in <video>)

_RANGE = re.compile(r"bytes=(\d*)-(\d*)")


def serve_media(request, path: str):
    """GET /media/<مسیر> ⇐ فایلِ ساخته‌شده را از `MEDIA_ROOT` می‌دهد (با Range برای پرشِ ویدئو)؛ بیرون از آن پوشه یا ناموجود ⇐ ۴۰۴."""
    root = Path(settings.MEDIA_ROOT).resolve()
    full = (root / path).resolve()
    if root not in full.parents or not full.is_file():
        raise Http404()
    ctype = mimetypes.guess_type(str(full))[0] or "application/octet-stream"
    size = full.stat().st_size
    rng = _RANGE.match(request.headers.get("Range", ""))
    if rng and (rng.group(1) or rng.group(2)):
        start = int(rng.group(1)) if rng.group(1) else max(0, size - int(rng.group(2)))
        end = int(rng.group(2)) if rng.group(1) and rng.group(2) else size - 1
        end = min(end, size - 1)
        if start > end or start >= size:
            resp = HttpResponse(status=416)
            resp["Content-Range"] = f"bytes */{size}"
            return resp
        f = open(full, "rb")
        f.seek(start)
        length = end - start + 1

        def chunks(fh=f, remaining=length):
            """فایل را تکه‌های ۱ مگابایتی می‌خواند و می‌دهد و در پایان می‌بندد."""
            try:
                while remaining > 0:
                    data = fh.read(min(1 << 20, remaining))
                    if not data:
                        break
                    remaining -= len(data)
                    yield data
            finally:
                fh.close()

        resp = FileResponse(chunks(), status=206, content_type=ctype)
        resp["Content-Range"] = f"bytes {start}-{end}/{size}"
        resp["Content-Length"] = str(length)
    else:
        resp = FileResponse(open(full, "rb"), content_type=ctype)
        resp["Content-Length"] = str(size)
    resp["Accept-Ranges"] = "bytes"
    resp["Cache-Control"] = "no-cache"
    return resp


def api_not_found(request, rest=""):
    """هر آدرسِ ناشناخته زیرِ /api ⇐ JSON استانداردِ ۴۰۴ (به‌جای صفحهٔ HTML)."""
    from rest_framework.response import Response as R

    from .errors import MESSAGES_FA

    return JsonResponse({"error": {"code": "not_found", "message": MESSAGES_FA["not_found"]}}, status=404)


def spa(request):
    """پوستهٔ برنامهٔ تک‌صفحه‌ای (index.html ساخته‌شدهٔ رابط) برای هر آدرسِ صفحه‌های رابط.

    Single-page app shell. Unknown non-API paths return index.html so client-side routes survive a reload."""
    index = Path(settings.UI_DIR) / "index.html"
    if not index.is_file():
        return HttpResponse("<h1>InstAI</h1><p>The UI is not built yet (instai/static/app/index.html is missing). "
                            "The API is available under /api/.</p>", content_type="text/html; charset=utf-8", status=503)
    from . import insight

    # server mode only: the light-mode banner and the nm_insight tracker are added to the page here (nothing changes on the owner's PC)
    resp = HttpResponse(insight.inject_scripts(index.read_bytes()), content_type="text/html; charset=utf-8")
    resp["Cache-Control"] = "no-cache"
    return resp


@api_view(["GET"])
def mode_view(request):
    """GET /api/system/mode ⇐ `{light, insight, message_fa/en, banner_fa/en}`؛ نوارِ «حالتِ سبک» (`static/light/banner.js`) این را می‌خواند."""
    from . import lightmode

    return Response(lightmode.mode_payload())


@api_view(["GET"])
def processing_pc_view(request):
    """GET /api/system/processing-pc ⇐ رایانه‌های پردازشِ جفت‌شده و توانشان (برای سایتِ وصل‌شده)."""
    from . import processing_pc

    return Response(processing_pc.snapshot())
