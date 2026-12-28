"""مسیریابیِ ریشه: `/api/...` به `instai.api`، `/media/...` فایل‌های ساخته‌شده، و هر آدرسِ دیگر (به‌جز api/media/static) صفحهٔ React
(`core.views.spa`) را برمی‌گرداند. یک آدرسِ ناشناخته زیر /api جواب JSON ِ ۴۰۴ می‌گیرد.
فقط در حالتِ سرور (`INSTAI_INSIGHT=1`) دو مسیرِ دیگر هم پیش از «صفحهٔ React» اضافه می‌شود: `/admin/` (مدیریتِ Django: کاربرها، همهٔ مدل‌ها و «کنترل بازدید»)، `/login/` و `/logout/` (`core/site_login.py`) و
مسیرهای `nm_insight` (`/insight/...` و `/go/<نام>/`)؛ روی رایانهٔ مالک این دو وجود ندارند.
"""
from django.conf import settings
from django.urls import include, path, re_path

from instai.core import views as core_views

urlpatterns = [
    path("api/", include("instai.api")),
    re_path(r"^api/(?P<rest>.*)$", core_views.api_not_found),
    re_path(r"^media/(?P<path>.+)$", core_views.serve_media),
    re_path(r"^(?!api/|media/|static/).*$", core_views.spa),
]

if getattr(settings, "INSIGHT_ENABLED", False):
    from django.contrib import admin

    from instai.core import site_login

    admin.site.site_header = "InstAI — مدیریت"
    admin.site.site_title = "InstAI"
    admin.site.index_title = "مدیریتِ InstAI"
    # these must come BEFORE the catch-all React route above
    urlpatterns = [
        path("admin/", admin.site.urls),
        path("login/", site_login.login_view),
        path("login/me/", site_login.me_view),
        path("logout/", site_login.logout_view),
        path("", include("nm_insight.urls")),
    ] + urlpatterns
