"""پیکربندیِ برنامهٔ ideabank؛ در `ready()` خروجیِ جعلیِ تولیدکنندهٔ ایده را ثبت می‌کند."""
from django.apps import AppConfig


class IdeaBankConfig(AppConfig):
    """تنظیماتِ Django برای برنامهٔ ideabank."""

    name = "instai.ideabank"
    label = "ideabank"

    def ready(self) -> None:
        """ماژول agent را برای ثبتِ خروجیِ جعلی import می‌کند."""
        # registers the fake-provider output of the idea generator (tests, demo mode)
        from . import agent  # noqa: F401
