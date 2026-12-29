"""صفحه‌ها، پروفایل‌ها و شخصیت‌ها: serializerها، نمایش‌ها و آدرس‌ها. فراخوان: `instai/api.py`.

Pages, profiles, characters: serializers, views and urls."""
from __future__ import annotations

from django.shortcuts import get_object_or_404
from django.urls import path
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from instai.core.errors import DomainError
from instai.jobs import queue
from instai.jobs.api import job_response

from . import presets
from . import formats, profiles
from .models import Character, CharacterReference, ContentPage, SettingsProfile


class ReferenceSerializer(serializers.ModelSerializer):
    """مرجعِ شخصیت (برگه، تصویر، LoRA، ژست، حالت، صدا) را به JSON تبدیل می‌کند."""

    asset_url = serializers.SerializerMethodField()

    class Meta:
        """مدل و فیلدها."""

        model = CharacterReference
        fields = ["id", "character", "kind", "label", "asset", "asset_url", "approved", "notes", "created_at"]
        read_only_fields = ["character"]

    def get_asset_url(self, obj):
        """آدرسِ دارایی مرجع یا None."""
        return obj.asset.url if obj.asset_id else None


class CharacterSerializer(serializers.ModelSerializer):
    """شخصیت را همراه مرجع‌ها به JSON تبدیل می‌کند."""

    references = ReferenceSerializer(many=True, read_only=True)

    class Meta:
        """مدل و فیلدها."""

        model = Character
        fields = ["id", "page", "name", "role", "profile", "personality", "appearance", "abilities", "motivations", "voice",
                  "is_original", "franchise", "approved", "references", "created_at"]
        read_only_fields = ["page"]


def page_dict(page: ContentPage, detail: bool = True) -> dict:
    """صفحه را برای API می‌سازد (با `detail` پروفایل‌ها، شمارها و اعلان‌ها)."""
    from instai.story.models import Episode, Series

    d = {"id": page.pk, "name": page.name, "handle": page.handle, "format": page.format, "languages": page.languages, "idea": page.idea,
         "template_key": page.template_key,
         "automation_level": page.automation_level, "status": page.status, "created_at": page.created_at, "updated_at": page.updated_at,
         "format_label": formats.get_format(page.format)["label_fa"], "series_count": Series.objects.filter(page=page).count(),
         "episode_count": Episode.objects.filter(series__page=page).count(),
         "episodes_approved": Episode.objects.filter(series__page=page, state__in=["approved", "scheduled", "published"]).count()}
    if detail:
        d["profiles"] = {k: page.profile(k) for k in profiles.KINDS}
        d["characters"] = CharacterSerializer(page.characters.all(), many=True).data
        d["notices"] = notices_for(page)
    return d


def notices_for(page: ContentPage) -> list[dict]:
    """هشدارها/اعلان‌های سیاستی صفحه (مثلاً محتوای طرفدار)."""
    n = []
    pol = formats.get_format(page.format)["policy"]
    if pol["fan_notice"]:
        n.append({"key": "fan", "text": formats.FAN_NOTICE_FA, "text_en": formats.FAN_NOTICE_EN})
    if pol["sourced"]:
        n.append({"key": "sourced", "text": formats.EXPLAINER_NOTICE_FA, "text_en": formats.EXPLAINER_NOTICE_EN})
    if pol["synthetic_presenter_only"]:
        n.append({"key": "presenter", "text": formats.PRESENTER_NOTICE_FA, "text_en": formats.PRESENTER_NOTICE_EN})
    return n


@api_view(["GET", "POST"])
def pages(request):
    """GET/POST /api/pages ⇐ فهرستِ صفحه‌ها یا ساختِ صفحه (ویزارد)."""
    if request.method == "GET":
        qs = ContentPage.objects.filter(status=request.query_params.get("status", "active")) if request.query_params.get("status") else ContentPage.objects.all()
        return Response([page_dict(p, detail=False) for p in qs])
    from instai.story import services

    data = request.data
    name = (data.get("name") or "").strip()
    if not name:
        raise DomainError("validation_error", "نام صفحه لازم است.", http_status=400, details={"name": ["required"]})
    if data.get("format", formats.ANIME) not in formats.FORMATS:
        raise DomainError("validation_error", "قالب نامعتبر است.", http_status=400, details={"format": ["invalid"]})
    if data.get("template_key"):
        from instai.studio import templates as studio_templates

        if studio_templates.get_template(data["template_key"])["key"] != data["template_key"]:
            raise DomainError("validation_error", "قالب توسعه نامعتبر است.", http_status=400, details={"template_key": ["invalid"]})
    page = services.create_page(data)
    return Response(page_dict(page), status=201)


@api_view(["GET", "PATCH", "DELETE"])
def page_detail(request, pk):
    """GET/PATCH/DELETE /api/pages/<pk> ⇐ خواندن، ویرایش یا حذفِ صفحه."""
    page = get_object_or_404(ContentPage, pk=pk)
    if request.method == "DELETE":
        page.delete()
        return Response(status=204)
    if request.method == "PATCH":
        for f in ("name", "handle", "idea", "automation_level", "status", "languages", "template_key"):
            if f in request.data:
                setattr(page, f, request.data[f])
        if "languages" in request.data:
            page.languages = [l for l in (page.languages or []) if l in ("fa", "en")] or ["fa"]
        if page.automation_level not in ("manual", "assisted", "automatic"):
            raise DomainError("validation_error", "سطح خودکارسازی نامعتبر است.", http_status=400)
        page.save()
    return Response(page_dict(page))


@api_view(["PUT"])
def page_profile(request, pk, kind):
    """PUT /api/pages/<pk>/profiles/<kind> ⇐ پروفایلِ تنظیماتِ صفحه را ذخیره می‌کند."""
    page = get_object_or_404(ContentPage, pk=pk)
    if kind not in profiles.KINDS:
        raise DomainError("not_found", http_status=404)
    bad = profiles.validate_techniques(request.data) if kind == "production" else []
    if bad:
        raise DomainError("validation_error", "تکنیک نامعتبر: " + ", ".join(bad), http_status=400)
    data = request.data.get("data", request.data) if isinstance(request.data.get("data", None), dict) else request.data
    if kind == "production":
        data = presets.on_change(page, data)
    page.set_profile(kind, data)
    if kind == "audio":
        _follow_identity(page)
    return Response(page_dict(page))


def _follow_identity(page) -> None:
    """پس از ذخیرهٔ پروفایلِ صدا: اگر هویتِ کانال «هم‌گام با تنظیماتِ صدا» است، لحنِ تازه به هویت هم می‌رسد (نسخهٔ تازه؛ `chanid.service.follow_audio`، هرگز خطا نمی‌دهد).

    After the audio profile is saved: a synced channel identity takes the new tone too (a new version; never raises)."""
    from instai.chanid import service as chanid_service

    chanid_service.follow_audio(page)


@api_view(["GET", "POST"])
def templates(request):
    """GET/POST /api/profile-templates ⇐ قالب‌های پروفایل (برای کپی روی صفحه‌ها)."""
    if request.method == "POST":
        kind = request.data.get("kind")
        if kind not in profiles.KINDS:
            raise DomainError("validation_error", "نوع پروفایل نامعتبر است.", http_status=400)
        t = SettingsProfile.objects.create(kind=kind, name=request.data.get("name", ""), data=request.data.get("data") or {}, is_template=True)
        return Response({"id": t.pk, "kind": t.kind, "name": t.name, "data": t.data}, status=201)
    qs = SettingsProfile.objects.filter(is_template=True)
    if request.query_params.get("kind"):
        qs = qs.filter(kind=request.query_params["kind"])
    return Response([{"id": t.pk, "kind": t.kind, "name": t.name, "data": t.data} for t in qs])


@api_view(["POST"])
def apply_template(request, pk):
    """POST /api/pages/<pk>/apply-template ⇐ یک قالبِ پروفایل را روی صفحه می‌نشاند."""
    page = get_object_or_404(ContentPage, pk=pk)
    t = get_object_or_404(SettingsProfile, pk=request.data.get("template_id"), is_template=True)
    page.set_profile(t.kind, t.data)  # copied, never shared live
    if t.kind == "audio":
        _follow_identity(page)
    return Response(page_dict(page))


@api_view(["POST"])
def apply_look(request, pk):
    """ظاهرِ صفحه را یک‌جا تنظیم می‌کند.

    Set the page's look in one call: style preset + theme (+ realism from the style). Writes the visual profile consistently:
    style_key, realism, theme_key, the subtitle look from the theme's typography, the composed negative prompt and the palette."""
    from instai.styles import library, schema

    page = get_object_or_404(ContentPage, pk=pk)
    patch = library.visual_patch(str(request.data.get("style_key") or ""), str(request.data.get("theme_key") or "") if "theme_key" in request.data else None,
                                 realism=str(request.data.get("realism") or ""), style_notes=request.data.get("style_notes") if "style_notes" in request.data else None)
    page.set_profile("visual", patch)
    return Response(page_dict(page))


@api_view(["POST"])
def strategy_proposal(request):
    """گامِ جادوگر «ایده ⇐ استراتژی» (صفحه هنوز نیست).

    Wizard step 'idea -> strategy' (page does not exist yet). Returns a job; the proposal is in job.result.strategy."""
    meta = {k: request.data.get(k) for k in ("page_name", "format", "language", "idea", "niche", "audience", "tone", "episodes_count",
                                             "episode_length_sec") if request.data.get(k) not in (None, "")}
    meta.setdefault("format", formats.ANIME)
    meta.setdefault("language", "fa")
    if not meta.get("idea") and not meta.get("page_name"):
        raise DomainError("validation_error", "ایده یا نام صفحه را بنویسید.", http_status=400)
    job = queue.enqueue("story.strategy", meta, title="پیشنهاد استراتژی")
    return job_response(job)


@api_view(["POST"])
def page_strategy(request, pk):
    """POST /api/pages/<pk>/strategy ⇐ ساختنِ استراتژیِ محتوا با مدل را در صف می‌گذارد."""
    from instai.jobs.handlers.story import page_meta

    page = get_object_or_404(ContentPage, pk=pk)
    job = queue.enqueue("story.strategy", {**page_meta(page), **{k: v for k, v in request.data.items() if v not in (None, "")}, "page_id": page.pk}, page=page,
                        title="پیشنهاد استراتژی")
    return job_response(job)


@api_view(["POST"])
def page_apply_strategy(request, pk):
    """POST /api/pages/<pk>/apply-strategy ⇐ استراتژیِ پیشنهادی را روی صفحه می‌نشاند."""
    from instai.story import services

    page = get_object_or_404(ContentPage, pk=pk)
    if not isinstance(request.data.get("strategy"), dict):
        raise DomainError("validation_error", "strategy لازم است.", http_status=400)
    services.apply_strategy(page, request.data["strategy"])
    return Response(page_dict(page))


@api_view(["GET", "POST"])
def page_characters(request, pk):
    """GET/POST /api/pages/<pk>/characters ⇐ شخصیت‌های صفحه یا افزودنِ شخصیت."""
    from instai.story import services

    page = get_object_or_404(ContentPage, pk=pk)
    if request.method == "POST":
        if not (request.data.get("name") or "").strip():
            raise DomainError("validation_error", "نام شخصیت لازم است.", http_status=400)
        c = services.add_character(page, request.data)
        return Response(CharacterSerializer(c).data, status=201)
    return Response(CharacterSerializer(page.characters.all(), many=True).data)


@api_view(["GET", "PATCH", "DELETE"])
def character_detail(request, pk):
    """GET/PATCH/DELETE /api/characters/<pk> ⇐ خواندن، ویرایش یا حذفِ شخصیت."""
    c = get_object_or_404(Character, pk=pk)
    if request.method == "DELETE":
        c.delete()
        return Response(status=204)
    if request.method == "PATCH":
        ser = CharacterSerializer(c, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
    return Response(CharacterSerializer(c).data)


@api_view(["POST"])
def character_references(request, pk):
    """POST /api/characters/<pk>/references ⇐ مرجعِ تازه (با دارایی موجود) می‌افزاید."""
    c = get_object_or_404(Character, pk=pk)
    ser = ReferenceSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    ser.save(character=c)
    return Response(CharacterSerializer(c).data, status=201)


@api_view(["POST"])
def character_reference_upload(request, pk):
    """تصویرِ مرجع (برگهٔ شخصیت، ژست، حالتِ چهره) را به‌صورتِ JSON با base64 بارگذاری می‌کند.

    Upload a reference image (character sheet, pose, expression) as base64 JSON: {data, kind, label}. Stored as an Asset."""
    import base64
    import io
    import tempfile
    import uuid
    from pathlib import Path

    from django.conf import settings
    from PIL import Image, ImageOps, UnidentifiedImageError

    from instai.assets import storage as asset_storage

    c = get_object_or_404(Character, pk=pk)
    raw = request.data.get("data") or ""
    if "," in raw[:80]:
        raw = raw.split(",", 1)[1]
    try:
        blob = base64.b64decode(raw, validate=False)
        if not blob or len(blob) > 10 * 1024 * 1024:
            raise ValueError("size")
        im = Image.open(io.BytesIO(blob))
        im.load()
        im = ImageOps.exif_transpose(im)        # a phone photo lies on its side until its EXIF rotation is applied
    except (ValueError, UnidentifiedImageError, OSError):
        raise DomainError("validation_error", "تصویر نامعتبر است (فرمت png/jpg/webp و حداکثر ۱۰ مگابایت).", http_status=400)
    tmpdir = Path(tempfile.mkdtemp(prefix="ref-", dir=settings.MEDIA_ROOT))
    tmp = tmpdir / "ref.png"
    im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB").save(tmp)
    kind = request.data.get("kind", "image")
    kind = kind if kind in dict(CharacterReference.KINDS) else "image"
    asset = asset_storage.register(tmp, f"characters/{c.pk}/{uuid.uuid4().hex[:10]}.png", kind="image", role="reference", page=c.page,
                                   provenance={"source": "uploaded by the owner", "character": c.pk})
    import shutil

    shutil.rmtree(tmpdir, ignore_errors=True)
    CharacterReference.objects.create(character=c, kind=kind, label=request.data.get("label", ""), asset=asset)
    return Response(CharacterSerializer(c).data, status=201)


@api_view(["PATCH", "DELETE"])
def reference_detail(request, pk):
    """PATCH/DELETE /api/references/<pk> ⇐ ویرایش (تأیید) یا حذفِ مرجع."""
    r = get_object_or_404(CharacterReference, pk=pk)
    char = r.character
    if request.method == "DELETE":
        r.delete()
    else:
        ser = ReferenceSerializer(r, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
    return Response(CharacterSerializer(char).data)


urlpatterns = [
    path("pages", pages),
    path("pages/<int:pk>", page_detail),
    path("pages/<int:pk>/profiles/<str:kind>", page_profile),
    path("pages/<int:pk>/apply-template", apply_template),
    path("pages/<int:pk>/apply-look", apply_look),
    path("pages/<int:pk>/strategy", page_strategy),
    path("pages/<int:pk>/apply-strategy", page_apply_strategy),
    path("pages/<int:pk>/characters", page_characters),
    path("profile-templates", templates),
    path("strategy", strategy_proposal),
    path("characters/<int:pk>", character_detail),
    path("characters/<int:pk>/references", character_references),
    path("characters/<int:pk>/references/upload", character_reference_upload),
    path("references/<int:pk>", reference_detail),
]
