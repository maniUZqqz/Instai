"""پیکربندیِ برنامهٔ choice؛ در `ready()` handlerهای کار را ثبت می‌کند."""
from django.apps import AppConfig


class ChoiceConfig(AppConfig):
    """تنظیماتِ Django برای برنامهٔ choice."""

    name = "instai.choice"
    label = "choice"

    def ready(self) -> None:
        """ماژول jobs را برای ثبتِ handlerها import می‌کند."""
        from . import jobs  # noqa: F401 - registers the job handlers
