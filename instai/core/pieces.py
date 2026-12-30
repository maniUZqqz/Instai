"""فایلی که تکه‌تکه می‌رسد: هر تکه فقط یک بار و فقط سرِ جای خودش نوشته می‌شود.

چرا (۱۴۰۵/۱۰/۱۰): روی خطِ کند فرستنده بعد از مهلت همان تکه را دوباره می‌فرستد، ولی نسخهٔ اول هم هنوز در راه است و هر دو با هم می‌رسند. سایت اندازهٔ فایل را پیش از
نوشتن می‌سنجید و هر دو قبول می‌شدند: فیلمِ ۵٫۴ مگابایتی ۶٫۳ مگابایت شد، چکیده‌اش نخواند و همه‌اش از صفر رفت. تکهٔ اولِ دیررسیده هم کلِ پیشرفت را پاک می‌کرد.

راه: اندازه‌گیری و نوشتن زیرِ یک قفلِ فایل (میانِ همهٔ پردازه‌های سایت). همین فایل در هر دو برنامه یکی است:
NM ``backend/apps/common/pieces.py`` (فراخوان: ``compute/transfer.output_chunks``) = InstAI ``instai/core/pieces.py`` (فراخوان: ``jobs/worker_api``).

A file that arrives in pieces: measuring and writing happen under one file lock, so a piece that was sent twice is written once."""
from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:                 # ویندوز (فقط رایانهٔ توسعه): یک پردازه، پس قفلِ درونِ همان پردازه بس است
    fcntl = None
_HERE = threading.Lock()


@contextmanager
def _alone(fh):
    """تا پایانِ کار کسِ دیگری در همین فایل نمی‌نویسد. ورودی: فایلِ باز."""
    if fcntl is None:
        with _HERE:
            yield
        return
    fcntl.flock(fh, fcntl.LOCK_EX)
    try:
        yield
    finally:
        fcntl.flock(fh, fcntl.LOCK_UN)


def size(part: Path) -> int:
    """چند بایت رسیده است؛ فایل نبود ⇒ صفر."""
    try:
        return part.stat().st_size
    except OSError:
        return 0


def add(part: Path, offset: int, piece: bytes) -> tuple[bool, int]:
    """یک تکه را ته‌ِ فایل می‌نویسد. ورودی: فایل، جای تکه، خودِ تکه؛ خروجی: (نوشته شد؟، اندازهٔ حالا). «نه» یعنی نوبتِ این تکه نیست (تکراری یا دیررسیده)."""
    while True:
        if offset and not part.exists():     # فایل همین حالا کامل شده و جابه‌جا شده؛ نباید فایلِ نیمهٔ خالی ساخت
            return False, 0
        with open(part, "ab") as fh, _alone(fh):
            if fcntl is not None and (not part.exists() or os.stat(part).st_ino != os.fstat(fh.fileno()).st_ino):
                continue                    # همان لحظه کسی فایل را از نو شروع کرد
            have = os.fstat(fh.fileno()).st_size
            if have != offset:
                return False, have
            fh.write(piece)
            fh.flush()
            return True, have + len(piece)


def late_first(part: Path, piece: bytes, total: int) -> bool:
    """آیا این «تکهٔ اول» نسخهٔ دیررسیدهٔ همان است که خیلی وقت پیش نوشته شد؟ (فایل جلوتر رفته و با همین بایت‌ها شروع می‌شود) ⇒ نباید چیزی پاک شود."""
    have = size(part)
    if not piece or not len(piece) <= have <= total:
        return False
    with open(part, "rb") as fh:
        return fh.read(len(piece)) == piece
