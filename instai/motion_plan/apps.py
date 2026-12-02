"""پیکربندیِ برنامهٔ motion_plan؛ در `ready()` handlerهای کار (motion.plan، motion.qa، motion.critique) و کارهای جعلیِ نقش‌ها را ثبت می‌کند."""
from django.apps import AppConfig


class MotionPlanConfig(AppConfig):
    """تنظیماتِ Django برای برنامهٔ motion_plan."""

    name = "instai.motion_plan"
    label = "motion_plan"

    def ready(self) -> None:
        """ماژول‌های jobs، role و critique را import می‌کند تا ثبت شوند."""
        from . import jobs  # noqa: F401 - registers the job handlers (motion.plan, motion.qa, motion.critique)
        from . import role, critique  # noqa: F401 - register the fake-provider tasks of the roles
