"""پیکربندیِ برنامهٔ channel؛ در `ready()` handlerهای کار را ثبت می‌کند."""
from django.apps import AppConfig


class ChannelConfig(AppConfig):
    """تنظیماتِ Django برای برنامهٔ channel."""

    name = "instai.channel"
    label = "channel"

    def ready(self) -> None:
        """ماژول jobs را برای ثبت import می‌کند."""
        from . import jobs  # noqa: F401 - registers the job handlers
