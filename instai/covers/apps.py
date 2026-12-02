"""پیکربندیِ برنامهٔ covers؛ در `ready()` ideation و jobs را import می‌کند تا handlerِ کار و پاسخِ جعلیِ ایده ثبت شود."""
from django.apps import AppConfig


class CoversConfig(AppConfig):
    """تنظیماتِ Django برای برنامهٔ covers."""

    name = "instai.covers"
    label = "covers"

    def ready(self) -> None:
        """ماژول‌های ideation و jobs را برای ثبت import می‌کند."""
        from . import ideation, jobs  # noqa: F401 - registers the job handler and the fake-provider answer of the cover-ideas task
