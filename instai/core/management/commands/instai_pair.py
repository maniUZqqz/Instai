"""فرمانِ `python manage.py instai_pair`: یک کدِ یک‌بارمصرف (۱۵ دقیقه) برای وصل کردنِ یک سیستمِ پردازش چاپ می‌کند.

روی آن سیستم: `python -m instai.remote.agent --server https://<نشانیِ سایت> --code <کد> --name <نام>`. همان کد را رابط هم در «آزمایشگاه ⇐ کارگرها» می‌دهد."""
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    """کدِ جفت‌سازی."""

    help = "Print a one-time pairing code (15 minutes) for a processing PC."

    def handle(self, *args, **opts):
        """کدِ تازه می‌سازد (کدهای استفاده‌نشدهٔ قبلی باطل می‌شوند) و چاپش می‌کند."""
        from instai.jobs import workers

        code, _ = workers.new_pairing_code()
        self.stdout.write(code)
