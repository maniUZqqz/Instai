"""مسیریابیِ ریشه: `/api/...` به `instai.api`، `/media/...` فایل‌های ساخته‌شده، و هر آدرسِ دیگر (به‌جز api/media/static) صفحهٔ React
(`core.views.spa`) را برمی‌گرداند. یک آدرسِ ناشناخته زیر /api جواب JSON ِ ۴۰۴ می‌گیرد.
"""
from django.urls import include, path, re_path

from instai.core import views as core_views

urlpatterns = [
    path("api/", include("instai.api")),
    re_path(r"^api/(?P<rest>.*)$", core_views.api_not_found),
    re_path(r"^media/(?P<path>.+)$", core_views.serve_media),
    re_path(r"^(?!api/|media/|static/).*$", core_views.spa),
]
