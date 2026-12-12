"""فهرستِ همهٔ مسیرهای API زیرِ /api/. هر زیربرنامه فایل `api.py` (یا `urls.py`) خودش را دارد و اینجا فقط include می‌شود؛ برای افزودنِ یک بخشِ تازه یک خط `path("", include("instai.<app>.api"))` بنویسید. فراخوان: `instai/urls.py`.

API routing. Each app contributes its own `api.urlpatterns`; everything lives under /api/."""
from django.urls import include, path

urlpatterns = [
    path("", include("instai.core.urls")),
    path("", include("instai.core.api")),
    path("", include("instai.core.api_models")),
    path("", include("instai.core.api_gpu")),
    path("", include("instai.pages.api")),
    path("", include("instai.styles.api")),
    path("", include("instai.ideabank.api")),
    path("", include("instai.story.api")),
    path("", include("instai.studio.api")),
    path("", include("instai.studio.ladder_api")),
    path("", include("instai.identity.api")),
    path("", include("instai.choice.api")),
    path("", include("instai.channel.api")),
    path("", include("instai.covers.api")),
    path("", include("instai.jobs.api")),
    path("", include("instai.assets.api")),
    path("", include("instai.publishing.api")),
    path("", include("instai.production.api")),
    path("", include("instai.voicetone.api")),
    path("", include("instai.chanid.api")),
    path("", include("instai.ops.api")),
    path("", include("instai.ops.selftest_api")),
    path("", include("instai.remotion.api")),
    path("", include("instai.motion_plan.api")),
]
