"""فرمانِ `python manage.py benchmark [--enqueue] [--quick]`: بنچمارکِ فاز ۰ را در صفِ کارها می‌گذارد (همان کاری که START.bat و دکمهٔ رابط می‌کنند).
`--quick` مرحلهٔ کندِ ویدئو را رد می‌کند.
"""
import json

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    """فرمانِ مدیریتیِ بنچمارک."""

    help = "Phase 0 benchmark. --enqueue queues it for the worker (what START.bat and the UI button do)."

    def add_arguments(self, parser):
        """گزینه‌های `--enqueue` و `--quick` را تعریف می‌کند."""
        parser.add_argument("--enqueue", action="store_true")
        parser.add_argument("--quick", action="store_true", help="skip the slow video step")

    def handle(self, *args, **opts):
        """`benchmark.enqueue_run` را صدا می‌زند و `{run_id, status}` را به‌صورت JSON چاپ می‌کند."""
        from instai.core import benchmark

        run = benchmark.enqueue_run({"skip_video": bool(opts["quick"])})
        self.stdout.write(json.dumps({"run_id": run.pk, "status": run.status}))
