"""API فاز ۳/۴: هر ماژولِ api_* زیرِ همین‌جا مسیرهای خودش را می‌دهد؛ این فایل فقط آن‌ها را جمع می‌کند (voices، rigs، hero، captions، post، auto).

Phase 3/4 API: every module below contributes its own urlpatterns; this file only gathers them."""
from django.urls import include, path

urlpatterns = [
    path("", include("instai.production.api_voices")),
    path("", include("instai.production.api_revoice")),
    path("", include("instai.production.api_rigs")),
    path("", include("instai.production.api_hero")),
    path("", include("instai.production.api_post")),
    path("", include("instai.production.api_auto")),
    path("", include("instai.production.api_captions")),
]
