"""سرورِ محلیِ برنامه (waitress). `START.bat` آن را با `python -m instai.serve` اجرا می‌کند: ابتدا migration می‌زند، بعد روی HOST:PORT (پیش‌فرض 127.0.0.1:8765) گوش می‌دهد.

Local production-style server (waitress). Started by START.bat:  python -m instai.serve"""
from __future__ import annotations

import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "instai.settings")


def main() -> None:
    """Django را آماده می‌کند، `migrate` را بی‌صدا اجرا می‌کند، پیام شروع را چاپ می‌کند و سرور waitress را با ۸ رشته (یا `INSTAI_THREADS`؛ روی سرورِ کوچک ۴) بالا می‌آورد (تا Ctrl+C)."""
    import django
    from waitress import serve

    django.setup()
    from django.conf import settings
    from django.core.management import call_command

    call_command("migrate", interactive=False, verbosity=0)
    from instai.wsgi import application

    print(f"InstAI v{settings.VERSION} is running on http://{settings.HOST}:{settings.PORT}/  (Ctrl+C to stop)", flush=True)
    serve(application, host=settings.HOST, port=settings.PORT, threads=int(os.environ.get("INSTAI_THREADS", "8")), ident="instai")


if __name__ == "__main__":
    main()
