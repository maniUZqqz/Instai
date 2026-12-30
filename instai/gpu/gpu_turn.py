#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""نوبتِ کارتِ گرافیک بینِ دو برنامه روی یک رایانه (عاملِ NMarketing و کارگرِ InstAI): هر لحظه فقط یکی کارِ سنگین می‌کند و نوبت‌ها یکی‌درمیان است.

چرا: از ۰٫۴۰ سایتِ InstAI هم کارش را به همان رایانه‌ای می‌فرستد که NM می‌فرستد. بی نوبت، دو مدل با هم در یک کارتِ ۱۲ گیگ می‌نشستند: هر دو چند برابر کند
می‌شدند یا یکی با کمبودِ حافظه می‌افتاد؛ و برنامه‌ای که صفِ بلند داشت هیچ‌وقت به دیگری جا نمی‌داد.

چطور: یک فایلِ قفل در پوشهٔ مشترک. قفل را خودِ سیستم‌عامل نگه می‌دارد، پس اگر برنامه‌ای بمیرد یا رایانه خاموش شود، قفل نمی‌ماند. کسی که منتظر است هر ثانیه فایلِ
`want-<نام>` را تازه می‌کند؛ برنامه‌ای که نوبتِ قبلی مالِ خودش بوده و می‌بیند دیگری منتظر است، چند ثانیه عقب می‌ایستد تا نوبت به او برسد. بیشتر از `limit_s`
هم منتظر نمی‌ماند (کار هرگز برای همیشه گیر نمی‌کند). فقط کتابخانهٔ استاندارد؛ هر خطای فایل ⇒ بی‌نوبت ادامه می‌دهد.

جا باز کردن: نوبت که دست‌به‌دست می‌شود، صاحبِ تازه فایلِ `room-<نام>` را می‌زند. برنامهٔ دیگر آن را می‌بیند (`others_need_room`) و مدلی را که بی‌کار در حافظهٔ کارت
نگه داشته (موتورِ صدا) بیرون می‌برد؛ وگرنه صاحبِ نوبت تا یک ربع منتظرِ حافظه‌ای می‌ماند که کسی از آن استفاده نمی‌کند.

دو نصبِ یک برنامه (مثلاً نسخهٔ آزمایشی کنارِ نسخهٔ اصلی) هم‌نام‌اند ولی دو برنامه‌اند: شمارهٔ پروسه داخلِ فایل‌ها جدایشان می‌کند.

این فایل در دو برنامه یکی است: NM `processing/gpu_turn.py`، InstAI `instai/gpu/gpu_turn.py`؛ هر تغییر در هر دو.

One heavy GPU job at a time between two programs of one PC, taking turns. An OS file lock (freed by itself when a program dies) plus a fresh `want-<name>` file."""
import os
import sys
import threading
import time

POLL_S = 0.5
#: a `want` file older than this belongs to a program that no longer waits
FRESH_S = 5.0
#: how long the program that had the last turn stands back for a waiting one
YIELD_S = 6.0
#: a `room` request older than this is over
ROOM_S = 12.0


def folder():
    """پوشهٔ مشترکِ همهٔ برنامه‌های این رایانه (`NM_GPU_TURN_DIR` عوضش می‌کند)."""
    base = os.environ.get("PROGRAMDATA") if sys.platform.startswith("win") else "/tmp"
    return os.environ.get("NM_GPU_TURN_DIR") or os.path.join(base or os.path.expanduser("~"), "nm-gpu-turn")


def _try_lock(fh):
    """قفلِ انحصاری بی انتظار. خروجی: گرفته شد یا نه."""
    try:
        if sys.platform.startswith("win"):
            import msvcrt

            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except (OSError, IOError):
        return False


class Turn:
    """نوبتِ یک برنامه. `take()` می‌گیرد، `give()` پس می‌دهد؛ گرفتنِ دوباره پیش از پس دادن بی‌اثر است."""

    def __init__(self, who, where=None):
        """who: نامِ کوتاهِ برنامه («nm»، «instai»). where: پوشه (برای آزمون)."""
        self.who, self.where = who, where or folder()
        self._fh, self._guard = None, threading.Lock()

    def _path(self, name):
        """مسیرِ یک فایلِ نوبت."""
        return os.path.join(self.where, name)

    def _read(self, name):
        """متنِ یک فایل یا رشتهٔ خالی."""
        try:
            with open(self._path(name), encoding="utf-8") as f:
                return f.read().strip()
        except (OSError, ValueError):
            return ""

    def _write(self, name, text):
        """متن را می‌نویسد؛ خطا بی‌صدا (نوبت فقط ادب است)."""
        try:
            with open(self._path(name), "w", encoding="utf-8") as f:
                f.write(text)
        except OSError:
            pass

    def _others(self, kind, fresh_s):
        """نامِ برنامه‌های دیگری که فایلِ تازهٔ `<kind>-<نام>` دارند (هم‌نامِ ما با پروسهٔ دیگر هم «دیگری» است)."""
        out, mine = [], kind + "-" + self.who
        try:
            for n in os.listdir(self.where):
                if n.startswith(kind + "-") and time.time() - os.path.getmtime(self._path(n)) < fresh_s \
                        and (n != mine or self._read(n) not in ("", str(os.getpid()))):
                    out.append(n[len(kind) + 1:])
        except OSError:
            pass
        return sorted(out)

    def others_waiting(self):
        """نامِ برنامه‌های دیگری که همین حالا منتظرند."""
        return self._others("want", FRESH_S)

    def need_room(self):
        """صاحبِ نوبت می‌گوید حافظهٔ کارت را لازم دارد؛ تا چند ثانیه معتبر است و می‌شود دوباره صدایش زد."""
        self._write("room-" + self.who, str(os.getpid()))

    def others_need_room(self):
        """نامِ برنامه‌هایی که نوبت دستشان است و حافظهٔ کارت را می‌خواهند: مدل‌های بی‌کارِ خودت را بیرون ببر."""
        return self._others("room", ROOM_S)

    def holder(self):
        """نامِ برنامه‌ای که نوبت دستِ اوست («» = هیچ‌کس)؛ فقط برای نمایش."""
        return self._read("holder")

    def take(self, waiting=None, limit_s=2700.0):
        """منتظرِ نوبت می‌ماند. waiting(نامِ دارنده): هر چند ثانیه صدا زده می‌شود و می‌تواند با خطا (لغو) انتظار را بشکند. خروجی: گرفته شد یا نه (مهلت/خطای فایل)."""
        if self._fh is not None:
            return True
        try:
            os.makedirs(self.where, exist_ok=True)
            fh = open(self._path("turn.lock"), "a+b")
        except OSError:
            return False
        t0, told, stand_back = time.time(), 0.0, time.time() + YIELD_S
        try:
            while True:
                polite = self._read("last") == self.who and time.time() < stand_back and self.others_waiting()
                if not polite and _try_lock(fh):
                    with self._guard:
                        self._fh, fh = fh, None
                    self._write("holder", self.who)
                    if self._read("last") != self.who:
                        self.need_room()
                    return True
                if time.time() - t0 > limit_s:
                    return False
                self._write("want-" + self.who, str(os.getpid()))
                if waiting is not None and time.time() - told >= 3:
                    told = time.time()
                    waiting(self.holder())
                time.sleep(POLL_S)
        finally:
            try:
                os.remove(self._path("want-" + self.who))
            except OSError:
                pass
            if fh is not None:
                fh.close()

    def give(self):
        """نوبت را پس می‌دهد (اگر دستِ ماست)."""
        with self._guard:
            fh, self._fh = self._fh, None
        if fh is None:
            return
        self._write("last", self.who)
        self._write("holder", "")
        try:
            os.remove(self._path("room-" + self.who))
        except OSError:
            pass
        try:
            if sys.platform.startswith("win"):
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        except (OSError, IOError):
            pass
        fh.close()
