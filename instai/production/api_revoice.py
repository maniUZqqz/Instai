"""API «تغییرِ صدا»: فرستادنِ ضبط، تبدیل به متن، و گفتنِ همان حرف با صدای دیگر (voicetone/revoice.py).

The voice changer's API: upload a recording, turn it into text, say it again in another voice."""
from __future__ import annotations

from django.shortcuts import get_object_or_404
from django.urls import path
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from instai.assets.models import Asset
from instai.assets.storage import storage
from instai.core.errors import DomainError
from instai.jobs import queue
from instai.jobs.api import job_response
from instai.providers import tts as tts_mod
from instai.voicetone import catalog, revoice

from .models import VoiceReference


def _source(pk) -> Asset:
    """ضبطِ کاربر؛ دارایی‌های دیگر ⇐ ۴۰۴."""
    return get_object_or_404(Asset, pk=pk, provenance__purpose=revoice.SOURCE)


def _language(value) -> str:
    """زبانِ ضبط: fa یا en. The language of the recording."""
    return "en" if str(value or "").lower().startswith("en") else "fa"


def _listen(source: Asset, language: str):
    """کارِ «به متن تبدیل کن» را در صف می‌گذارد."""
    return queue.enqueue("voice.listen", {"asset_id": source.pk, "language": language}, title=f"شنیدنِ «{(source.provenance or {}).get('name', '')}»", priority=5)


@api_view(["GET", "POST"])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def recordings(request):
    """GET /api/revoice ⇐ ضبط‌ها، صداهای ساخته‌شده و صداهای رضایت‌دار؛ POST (multipart: file, language) ⇐ ضبطِ تازه که همان لحظه به متن تبدیل می‌شود."""
    if request.method == "POST":
        f = request.FILES.get("file")
        if f is None:
            raise DomainError("validation_error", "فایلی فرستاده نشد.", message_en="No file was sent.", http_status=400, details={"file": ["required"]})
        return job_response(_listen(revoice.keep_upload(f, f.name), _language(request.data.get("language"))))
    rows = Asset.objects.filter(kind="audio", is_current=True).order_by("-pk")
    refs = VoiceReference.objects.filter(consent_given=True, base__isnull=True, asset__isnull=False).select_related("character").order_by("-pk")[:50]
    return Response({"sources": [revoice.source_dict(a) for a in rows.filter(provenance__purpose=revoice.SOURCE)[:20]],
                     "results": [revoice.result_dict(a) for a in rows.filter(provenance__purpose=revoice.RESULT)[:20]],
                     "references": [{"id": r.pk, "label": r.label or r.person_name, "character": r.character.name, "language": r.language} for r in refs if r.consent_text.strip()],
                     "limits": {"bytes": revoice.MAX_BYTES, "seconds": revoice.MAX_SECONDS, "line_chars": revoice.MAX_LINE_CHARS}})


@api_view(["GET", "DELETE"])
def recording(request, pk):
    """GET /api/revoice/<pk> ⇐ یک ضبط با متنش؛ DELETE ⇐ ضبط از فهرست برداشته می‌شود (صداهای ساخته‌شده می‌مانند)."""
    a = _source(pk)
    if request.method == "DELETE":
        storage.path_for(a.path).unlink(missing_ok=True)       # somebody's recorded voice: the file goes too, not only the row
        a.delete()
        return Response(status=204)
    return Response(revoice.source_dict(a))


@api_view(["POST"])
def listen(request, pk):
    """POST /api/revoice/<pk>/listen {language} ⇐ دوباره به متن تبدیل کن."""
    return job_response(_listen(_source(pk), _language(request.data.get("language"))))


@api_view(["POST"])
def change(request, pk):
    """POST /api/revoice/<pk>/change {engine, voice | reference_id, lines: [{i, text}], keep_timing, tone, language} ⇐ همان حرف با صدای دیگر."""
    a, d = _source(pk), request.data
    engine, ref = str(d.get("engine") or "auto"), None
    if d.get("reference_id"):
        ref = get_object_or_404(VoiceReference, pk=d["reference_id"], base__isnull=True)
        if not (ref.consent_given and ref.consent_text.strip()):
            raise DomainError("validation_error", "این نمونهٔ صدا رضایت‌نامه ندارد.", message_en="This voice sample has no consent.", http_status=400)
        engine = "moss"                                # only MOSS speaks in a reference voice
    elif engine not in ("auto", *tts_mod.ENGINE_IDS):
        raise DomainError("validation_error", "موتور صدا نامعتبر است.", message_en="Unknown voice engine.", http_status=400, details={"engine": ["invalid"]})
    said = (a.provenance or {}).get("said") or {}
    payload = {"asset_id": a.pk, "engine": engine, "voice": "" if ref else str(d.get("voice") or ""), "reference_id": ref.pk if ref else None,
               "lines": revoice.lines_for(a, d.get("lines")), "keep_timing": d.get("keep_timing") is not False, "language": _language(d.get("language") or said.get("language"))}
    if d.get("tone"):
        payload["tone"] = catalog.normalize_tone(d["tone"], partial=True)
    return job_response(queue.enqueue("voice.change", payload, title=f"صدای تازه برای «{(a.provenance or {}).get('name', '')}»", priority=5))


urlpatterns = [
    path("revoice", recordings),
    path("revoice/<int:pk>", recording),
    path("revoice/<int:pk>/listen", listen),
    path("revoice/<int:pk>/change", change),
]
