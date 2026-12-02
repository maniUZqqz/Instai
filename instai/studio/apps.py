"""پیکربندیِ برنامهٔ studio؛ در `ready()` ماژول‌های jobs، ladder_jobs و selftest را import می‌کند تا handlerهایشان ثبت شوند (کارگر، سرور و آزمون‌ها
همه همین را می‌بینند).
"""
from django.apps import AppConfig


class StudioConfig(AppConfig):
    """تنظیماتِ Django برای برنامهٔ studio."""

    name = "instai.studio"
    label = "studio"

    def ready(self) -> None:
        """handlerهای کارِ studio را با import ثبت می‌کند."""
        # register the job handlers (worker, server and tests all import apps); also registers the fake-provider tasks of the studio roles
        from . import jobs  # noqa: F401
        from . import ladder_jobs  # noqa: F401 - the studio ladder stage writer
        from . import selftest  # noqa: F401 - the automatic self-test job (studio.selftest)
