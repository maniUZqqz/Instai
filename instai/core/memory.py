"""پس دادنِ حافظهٔ بی‌کار به سیستم، برای پروسه‌های چندنخیِ صف.

چرا: هر نخِ پایتون روی لینوکس انبارِ حافظهٔ خودش را می‌گیرد (glibc arena، تا ۸ برابرِ هسته‌ها) و بعد از یک کارِ بزرگ
(عکس، ویدیو، کتابخانهٔ تلفظ) آن را به سیستم پس نمی‌دهد. روی سرورِ ۴ گیگابایتی (۱۴۰۵/۱۰/۰۸) دو پروسهٔ صف بعد از ده ساعت
۵۰۰ و ۴۴۰ مگابایت داشتند و کارهای دیگر با کمبودِ حافظه بسته می‌شدند.

`limit_arenas()` پیش از ساختنِ نخ‌ها تعدادِ انبارها را ۲ می‌کند.
`trim()` بعد از هر کار حافظهٔ آزاد را پس می‌دهد، نه بیش از هر `EVERY` ثانیه یک بار (اندازه‌گیری با ۱۶ نخ: ۵۰ مگابایت ⇐ ۱۴ مگابایت).
`web()` همین دو را برای پروسهٔ سایت (gunicorn) روشن می‌کند؛ آن‌جا هر `WEB_EVERY` ثانیه یک بار بس است.
روی ویندوز و مک هیچ‌کدام کاری نمی‌کند. فراخوان در NMarketing: `config/celery.py` و `config/wsgi.py`؛ در InstAI: `jobs/worker.py` و `wsgi.py`. فایل در هر دو برنامه یکی است.
"""
from __future__ import annotations

import ctypes
import gc
import sys
import threading
import time

ARENAS = 2          # دو انبار برای سرورِ دوهسته‌ای بس است؛ بیشترش فقط حافظه می‌گیرد
WEB_EVERY = 300.0   # سایت: جمع کردنِ حافظه نباید پاسخِ مشتری را هر دقیقه کند کند
EVERY = 60.0        # جمع کردنِ حافظه حدودِ یک دهمِ ثانیه طول می‌کشد؛ بعد از هر کارِ کوچک لازم نیست
_M_ARENA_MAX = -8   # شمارهٔ این گزینه در malloc.h
_last = 0.0
_lock = threading.Lock()


def _libc():
    """کتابخانهٔ C روی لینوکس؛ جای دیگر None."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        libc = ctypes.CDLL("libc.so.6")
        return libc if hasattr(libc, "malloc_trim") and hasattr(libc, "mallopt") else None
    except OSError:
        return None


def limit_arenas(count: int = ARENAS) -> bool:
    """تعدادِ انبارهای حافظهٔ پروسه را محدود می‌کند؛ باید پیش از ساختنِ نخ‌ها صدا زده شود. خروجی: انجام شد؟"""
    libc = _libc()
    return bool(libc and libc.mallopt(_M_ARENA_MAX, count))


def trim(force: bool = False, every: float = EVERY) -> bool:
    """حافظهٔ آزاد را به سیستم پس می‌دهد. خروجی: این بار واقعاً انجام شد؟ (زودتر از `every` ثانیه یا بیرون از لینوکس ⇐ False). هرگز خطا نمی‌دهد."""
    global _last
    if not _lock.acquire(blocking=False):
        return False
    try:
        if not force and time.monotonic() - _last < every:
            return False
        _last = time.monotonic()
        libc = _libc()
        if libc is None:
            return False
        gc.collect()
        libc.malloc_trim(0)
        return True
    finally:
        _lock.release()


def _after_request(**_kwargs):
    """بعد از فرستادنِ هر پاسخ: حافظهٔ آزاد هر چند دقیقه یک بار پس داده می‌شود."""
    trim(every=WEB_EVERY)


def web() -> None:
    """پروسهٔ سایت: انبارها کم، و پس دادنِ حافظه به پایانِ پاسخ‌ها وصل. پیش از ساختنِ نخ‌ها، از wsgi صدا زده می‌شود. چرا: دو پروسهٔ سایت هر کدام ۳۲۰ مگابایت گرفته بودند (۱۴۰۵/۱۰/۰۹)."""
    from django.core.signals import request_finished

    limit_arenas()
    request_finished.connect(_after_request, dispatch_uid="memory.web")
