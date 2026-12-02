"""پیکربندیِ برنامهٔ identity؛ در `ready()` handlerهای کار و وظیفهٔ جعلیِ لنگرِ هویت را ثبت می‌کند."""
from django.apps import AppConfig


class IdentityConfig(AppConfig):
    """تنظیماتِ Django برای برنامهٔ identity."""

    name = "instai.identity"
    label = "identity"

    def ready(self) -> None:
        """ماژول jobs را برای ثبت import می‌کند."""
        from . import jobs  # noqa: F401 - registers the job handlers and the fake-provider task of the identity role
