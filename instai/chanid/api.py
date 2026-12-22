"""API «هویتِ کانال»: خواندن/ذخیرهٔ نسخه‌دارِ هویت، جادوگر، نسخه‌ها و بازگرداندن، نمرهٔ ثبات، فهرستِ الگوریتم، و بررسیِ هر قسمت با «اصلاحِ یک‌کلیکی». جملهٔ فارسیِ خروجی (کلیدهای `*_fa`) رقمِ فارسی دارد.

The channel-identity API: read / versioned save of the identity, the wizard, versions and restore, the consistency score, the algorithm checklist, and the per-episode check with one-click fixes.
Persian sentences in the output (keys ending `_fa`) carry Persian digits.
"""
from __future__ import annotations

from django.shortcuts import get_object_or_404
from django.urls import path
from rest_framework.decorators import api_view
from rest_framework.response import Response

from instai.core.errors import DomainError
from instai.core.fa_digits import fa_numbers
from instai.pages.models import ContentPage
from instai.story.models import Episode

from . import algo, analysis, brief, guard, schema, score, service, wizard


def faize(obj):
    """رقمِ جمله‌های فارسی (کلیدهای `*_fa`) را فارسی می‌کند؛ ساختار را درجا نمی‌شکند."""
    if isinstance(obj, dict):
        return {k: (fa_numbers(v) if (k.endswith("_fa") and isinstance(v, str)) else faize(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [faize(x) for x in obj]
    return obj


def _payload(page: ContentPage) -> dict:
    """بارِ کاملِ هویتِ یک صفحه برای رابط."""
    row = service.get(page)
    data = schema.normalize(row.data) if row else schema.default_data()
    chars = [{"id": c.pk, "name": c.name} for c in page.characters.all()]
    from instai.styles import library

    st = library.get_style(data["visual"]["style_key"]) if data["visual"]["style_key"] else None
    return {"exists": row is not None, "blank": schema.is_blank(data), "version": row.version if row else 0, "data": data, "options": schema.public_options(),
            "characters": chars, "style_name": (st or {}).get("name_fa") or (st or {}).get("name_en") or "", "updated_at": row.updated_at if row else None}


def _check_style(data: dict) -> None:
    """`visual.style_key` باید در کتابخانهٔ سبک (داخلی یا پریستِ کاربر) باشد؛ کلیدِ ناشناخته ⇒ ۴۰۰ با پیامِ فارسی (۰٫۳۰؛ پیش‌تر هر رشته‌ای ذخیره می‌شد).
    خالی یعنی «سبک ثبت نشده» و مجاز است."""
    vis = data.get("visual") if isinstance(data.get("visual"), dict) else {}
    key = str(vis.get("style_key") or "").strip()
    if not key:
        return
    from instai.styles import library

    if library.get_style(key) is None:
        raise DomainError("validation_error", "این سبک در کتابخانهٔ سبک نیست؛ از فهرستِ سبک‌ها یکی را انتخاب کنید.", http_status=400,
                          details={"visual.style_key": ["unknown style"]}, message_en="This style is not in the style library; pick one from the list.")


@api_view(["GET", "PUT"])
def identity(request, pk):
    """GET/PUT /api/pages/<pk>/identity ⇐ هویتِ کانال؛ PUT `{data, note}` نسخهٔ تازه می‌سازد اگر چیزی عوض شده باشد."""
    page = get_object_or_404(ContentPage, pk=pk)
    if request.method == "PUT":
        if not isinstance(request.data, dict) or not isinstance(request.data.get("data"), dict):
            raise DomainError("validation_error", "دادهٔ هویت لازم است.", http_status=400, details={"data": ["required"]}, message_en="The identity data is required.")
        _check_style(request.data["data"])
        row, made = service.save(page, request.data["data"], note=str(request.data.get("note") or ""), actor="user")
        out = _payload(page)
        out["new_version"] = made
        return Response(faize(out))
    return Response(faize(_payload(page)))


@api_view(["POST"])
def identity_wizard(request, pk):
    """POST /api/pages/<pk>/identity/wizard ⇐ پیشنهادِ هویت از دادهٔ موجودِ کانال؛ با `{save: true}` همان را (به‌عنوانِ نسخهٔ تازه) ذخیره می‌کند.

    A proposal from the channel's existing data; with `{save: true}` it is saved as a new version (only when the page has no identity yet or the owner asked)."""
    page = get_object_or_404(ContentPage, pk=pk)
    prop = wizard.propose(page)
    if request.data.get("save"):
        service.save(page, prop["data"], note="ساخته‌شده با جادوگرِ هویت از دادهٔ موجودِ کانال", actor="wizard")
        prop["saved"] = True
        prop["version"] = service.get(page).version
    return Response(faize(prop))


@api_view(["GET"])
def identity_versions(request, pk):
    """GET /api/pages/<pk>/identity/versions ⇐ تاریخچهٔ نسخه‌ها."""
    return Response({"versions": service.versions(get_object_or_404(ContentPage, pk=pk))})


@api_view(["GET"])
def identity_version(request, pk, number):
    """GET /api/pages/<pk>/identity/versions/<n> ⇐ دادهٔ یک نسخه."""
    return Response({"version": number, "data": service.version_data(get_object_or_404(ContentPage, pk=pk), number)})


@api_view(["POST"])
def identity_restore(request, pk):
    """POST /api/pages/<pk>/identity/restore `{version}` ⇐ نسخهٔ قدیمی را به‌عنوانِ نسخهٔ تازه برمی‌گرداند."""
    page = get_object_or_404(ContentPage, pk=pk)
    try:
        number = int(request.data.get("version"))
    except (TypeError, ValueError):
        raise DomainError("validation_error", "شمارهٔ نسخه لازم است.", http_status=400, details={"version": ["required"]}, message_en="The version number is required.")
    service.restore(page, number)
    return Response(faize(_payload(page)))


@api_view(["GET", "POST"])
def identity_consistency(request, pk):
    """GET /api/pages/<pk>/identity/consistency?window=12 ⇐ نمرهٔ ثباتِ پست‌های اخیر؛ POST آن را برای روند هم ذخیره می‌کند."""
    page = get_object_or_404(ContentPage, pk=pk)
    try:
        window = max(3, min(40, int(request.query_params.get("window") or request.data.get("window") or 12)))
    except (TypeError, ValueError):
        window = 12
    out = score.consistency(page, window, record=request.method == "POST")
    out["history"] = score.history(page)
    return Response(faize(out))


@api_view(["GET"])
def identity_algorithm(request, pk):
    """GET /api/pages/<pk>/identity/algorithm ⇐ فهرستِ صادقانهٔ الگوریتم با وضعیتِ هر مورد."""
    return Response(faize(algo.checklist(get_object_or_404(ContentPage, pk=pk))))


@api_view(["GET"])
def identity_brief(request, pk):
    """GET /api/pages/<pk>/identity/brief ⇐ متنی که به پرامپتِ تولیدکننده‌ها اضافه می‌شود (برای دیدنِ آنچه مدل می‌بیند)."""
    return Response({"brief": brief.for_page(get_object_or_404(ContentPage, pk=pk))})


@api_view(["GET"])
def episode_check(request, pk):
    """GET /api/episodes/<pk>/identity-check ⇐ بررسیِ تازهٔ قسمت با هویتِ کانال (و ثبتِ آن)؛ یافته‌ها با اصلاحِ یک‌کلیکی."""
    return Response(faize(guard.check(get_object_or_404(Episode, pk=pk), record=True)))


@api_view(["POST"])
def episode_fix(request, pk):
    """POST /api/episodes/<pk>/identity-check/fix `{finding}` ⇐ اصلاحِ یک‌کلیکیِ یک یافته؛ `{finding, dismiss: true}` آن را «استثنا» می‌کند."""
    ep = get_object_or_404(Episode, pk=pk)
    fid = str(request.data.get("finding") or "")
    if not fid:
        raise DomainError("validation_error", "شناسهٔ مورد لازم است.", http_status=400, details={"finding": ["required"]}, message_en="The finding id is required.")
    if request.data.get("dismiss"):
        return Response(faize({"ok": True, "message_fa": "به‌عنوانِ استثنا پذیرفته شد.", "report": guard.dismiss(ep, fid)}))
    return Response(faize(guard.apply_fix(ep, fid)))


urlpatterns = [
    path("pages/<int:pk>/identity", identity),
    path("pages/<int:pk>/identity/wizard", identity_wizard),
    path("pages/<int:pk>/identity/versions", identity_versions),
    path("pages/<int:pk>/identity/versions/<int:number>", identity_version),
    path("pages/<int:pk>/identity/restore", identity_restore),
    path("pages/<int:pk>/identity/consistency", identity_consistency),
    path("pages/<int:pk>/identity/algorithm", identity_algorithm),
    path("pages/<int:pk>/identity/brief", identity_brief),
    path("episodes/<int:pk>/identity-check", episode_check),
    path("episodes/<int:pk>/identity-check/fix", episode_fix),
]
