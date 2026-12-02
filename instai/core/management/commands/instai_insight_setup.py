"""فرمانِ `python manage.py instai_insight_setup`: بخشِ «کنترل بازدید و بازخورد مارکتینگ» را برای اولین بار آماده می‌کند (هر بار بی‌خطر قابلِ تکرار است).

۱. ردیفِ تنظیماتِ nm_insight را می‌سازد (ضبطِ نشست خاموش، تلگرام/یادآوری خاموش، ناشناس‌سازیِ آی‌پی روشن: پیش‌فرض‌های خودِ بسته).
۲. قیفِ «ساخت یک قسمت در InstAI» را می‌سازد: ورود ⇒ ساختِ صفحه ⇒ ساختِ قسمت ⇒ شروعِ تولید ⇒ تحویلِ بسته (نامِ رویدادها در `core/insight.FLOW_RULES`).
۳. با `--admin-user NAME` کاربرِ مدیر (superuser) می‌سازد؛ رمز از متغیرِ `INSTAI_ADMIN_PASSWORD` خوانده می‌شود، وگرنه یکی تصادفی ساخته و **یک بار** چاپ می‌شود.
   اگر آن کاربر از قبل هست، دست نمی‌خورد (رمزش عوض نمی‌شود).
فراخوان: مراحلِ استقرارِ سرور (`deploy/server/instai-server.sh`) و آزمونِ `tests/server_mode/test_insight_setup.py`.

Idempotent first-run setup of the nm_insight section: settings row, the InstAI funnel, and (optionally) the admin user."""
import os
import secrets

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

FUNNEL_NAME = "ساخت یک قسمت در InstAI"
# (عنوانِ گام، نوعِ رویداد، نامِ رویدادِ سفارشی) به ترتیب؛ نوع‌ها با `FLOW_RULES` ِ core/insight.py یکی‌اند.
FUNNEL_STEPS = [
    ("ورود به برنامه", "pageview", ""),
    ("ساخت صفحهٔ محتوایی", "signup", ""),
    ("ساخت قسمت", "add_to_cart", ""),
    ("شروع تولید", "checkout", ""),
    ("تحویل بسته", "purchase", ""),
]


def ensure_funnel() -> bool:
    """قیفِ InstAI را اگر نبود می‌سازد (با گام‌هایش). True اگر الان ساخته شد، False اگر از قبل بود (چیزی عوض نمی‌شود)."""
    from nm_insight.models import Funnel, FunnelStep

    funnel, created = Funnel.objects.get_or_create(name=FUNNEL_NAME, defaults={"scope": "visitor", "is_active": True})
    if created:
        for i, (title, etype, ename) in enumerate(FUNNEL_STEPS, start=1):
            FunnelStep.objects.create(funnel=funnel, order=i, name=title, event_type=etype, event_name=ename)
    return created


def ensure_admin(username: str) -> str | None:
    """کاربرِ مدیر را اگر نبود می‌سازد. رمزِ تازه را برمی‌گرداند (از `INSTAI_ADMIN_PASSWORD` یا تصادفی)، یا None اگر کاربر از قبل بود."""
    User = get_user_model()
    if User.objects.filter(username=username).exists():
        return None
    password = os.environ.get("INSTAI_ADMIN_PASSWORD", "").strip() or secrets.token_urlsafe(15)
    User.objects.create_superuser(username=username, email="", password=password)
    return password


class Command(BaseCommand):
    """فرمانِ مدیریتیِ آماده‌سازیِ بخشِ کنترل بازدید."""

    help = "Prepare the nm_insight section for InstAI: settings row, funnel, optional admin user."

    def add_arguments(self, parser):
        """گزینهٔ `--admin-user` (نامِ کاربرِ مدیر) را تعریف می‌کند."""
        parser.add_argument("--admin-user", default="", help="create this superuser if it does not exist (password from INSTAI_ADMIN_PASSWORD or random)")

    def handle(self, *args, **opts):
        """سه کارِ بالا را انجام می‌دهد و خلاصه را چاپ می‌کند؛ رمزِ کاربرِ تازه با پیشوندِ `ADMIN_PASSWORD=` در یک خطِ جدا چاپ می‌شود."""
        from nm_insight.models import InsightSettings

        InsightSettings.load()
        self.stdout.write("settings: ok")
        self.stdout.write("funnel: " + ("created" if ensure_funnel() else "already there"))
        name = (opts.get("admin_user") or "").strip()
        if name:
            pw = ensure_admin(name)
            self.stdout.write("admin: " + ("already there (password untouched)" if pw is None else "created"))
            if pw is not None:
                self.stdout.write("ADMIN_PASSWORD=" + pw)
