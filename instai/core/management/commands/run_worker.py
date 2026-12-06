"""فرمانِ `python manage.py run_worker`: کارگرِ صفِ کارها (یک خطِ GPU و چند خطِ CPU). START.bat آن را اجرا می‌کند؛ با `--once` کارهای آماده را انجام
می‌دهد و می‌ایستد. پیش از شروع صبر می‌کند تا migrationهای سرور تمام شود.
"""
import os

from django.core.management.base import BaseCommand


def migrations_pending() -> bool:
    """تا وقتی دیتابیس جدول یا ستونی را که یک migration می‌افزاید ندارد True است (سرور هنگامِ شروع آن‌ها را اعمال می‌کند).

    True while the database lacks a table or column a migration adds (the server applies them when it starts)."""
    from django.db import OperationalError, connection
    from django.db.migrations.executor import MigrationExecutor

    try:
        executor = MigrationExecutor(connection)
        return bool(executor.migration_plan(executor.loader.graph.leaf_nodes()))
    except OperationalError:
        return True


def wait_for_database(sleep, tries: int = 90) -> bool:
    """وقتی سرور و کارگر با هم شروع می‌شوند سرور شاید هنوز در حالِ migrate باشد (بعد از به‌روزرسانی)؛ این تابع صبر می‌کند.

    The server may still be migrating when both are started together (after an update, new migrations): wait for ALL of them, not just for the
    first table, otherwise the worker dies on `no such column`. Gives up after `tries` seconds (it then starts anyway and says what is wrong)."""
    for _ in range(tries):
        if not migrations_pending():
            return True
        sleep(1)
    return False


class Command(BaseCommand):
    """فرمانِ مدیریتیِ اجرای کارگر."""

    help = "Run the InstAI job worker (GPU lane + CPU lanes). START.bat runs this."

    def add_arguments(self, parser):
        """گزینه‌های `--once` و `--cpu-lanes` (پیش‌فرض از INSTAI_WORKER_CPU_THREADS یا ۲) را تعریف می‌کند."""
        parser.add_argument("--once", action="store_true", help="run the queued jobs that are ready, then exit")
        parser.add_argument("--cpu-lanes", type=int, default=int(os.environ.get("INSTAI_WORKER_CPU_THREADS", "2")))

    def handle(self, *args, **opts):
        """منتظرِ آماده شدنِ دیتابیس می‌ماند، `WorkerRunner` می‌سازد و یا یک‌بار صف را خالی می‌کند (`--once`) یا برای همیشه حلقهٔ کار را اجرا می‌کند."""
        import time

        from instai.jobs.worker import WorkerRunner

        wait_for_database(sleep=time.sleep)

        runner = WorkerRunner(cpu_lanes=opts["cpu_lanes"])
        if opts["once"]:
            n = runner.drain()
            self.stdout.write(f"ran {n} job(s)")
            return
        from instai.version import read_version

        self.stdout.write(f"InstAI worker v{read_version()} is running (Ctrl+C to stop)")
        runner.run_forever()
