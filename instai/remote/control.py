"""پنجرهٔ کوچکی به کارِ عاملِ کارگر برای برنامهٔ همسایه و کنسولِ همان رایانه: `now.json` می‌گوید الان چه می‌شود و `control.json` فرمان می‌آورد.

عاملِ InstAI روی رایانهٔ پردازش پنهان اجرا می‌شود (بی پنجره). برای اینکه صاحبِ آن رایانه ببیند چه می‌کند و بتواند نگهش دارد، دو فایل در پوشهٔ دادهٔ کارگر هست:
  now.json      ⇐ عامل می‌نویسد: {at, pid, version, server, state, task{id, kind, title, started, progress, text}, recent[…], paused{until, by}, online, note}
  control.json  ⇒ همسایه (کنسولِ NMarketing، یا خودِ آدم) می‌نویسد: {"pause_until": ثانیهٔ یونیکس یا 0 = تا «ادامه»، "by": "...", "requeue": true، "quit": true}
مکث: کارِ تازه برداشته نمی‌شود؛ با requeue کارِ در حالِ اجرا رها می‌شود و به صفِ سایت برمی‌گردد (بی آن‌که خطای کار حساب شود).
quit: وقتی کاری در دست نیست عامل تمیز بسته می‌شود، تا همسایه کد را به‌روز و دوباره روشنش کند.

What the hidden worker of a processing PC is doing, and how to hold it: two small files next to its other data. Standard library only, never raises."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

NOW, CONTROL = "now.json", "control.json"
KEEP_RECENT = 12
#: نامِ فارسیِ کارها، همان واژه‌هایی که کنسول نشان می‌دهد
KIND_FA = {"text.chat": "نوشتنِ متن", "comfy.workflow": "ساختنِ تصویر یا ویدیو", "comfy.run": "ساختنِ تصویر یا ویدیو", "remotion.run": "ساختنِ موشن‌گرافیک", "tts": "ساختنِ صدا",
           "voice": "ساختنِ صدا", "music": "ساختنِ موسیقی", "lipsync": "لب‌خوانی", "guard": "سنجشِ ویدیو", "sfx": "ساختنِ افکتِ صدا", "asr": "گوش دادن به صدا"}


def kind_fa(kind: str) -> str:
    """نامِ فارسیِ یک نوعِ کار؛ نوعِ ناشناخته ⇐ «کارِ InstAI»."""
    if kind in KIND_FA:
        return KIND_FA[kind]
    return next((v for k, v in KIND_FA.items() if k in (kind or "")), "کارِ InstAI")


class Control:
    """نوشتنِ حال و خواندنِ فرمان؛ هر دو ارزان (حداکثر یک بار در ثانیه از دیسک)."""

    def __init__(self, folder: Path, server: str = "", version: str = ""):
        """folder: پوشهٔ دادهٔ کارگر؛ server و version فقط برای نشان دادن."""
        self.folder, self.server, self.version = Path(folder), server, version
        self.lock = threading.Lock()
        self.task: dict | None = None
        self.recent: list[dict] = []
        self.online, self.note = False, ""
        self._read_at, self._order = 0.0, {}

    # ---- فرمان
    def order(self) -> dict:
        """آخرین فرمان ({} اگر نیست یا خراب است)."""
        if time.time() - self._read_at >= 1.0:
            self._read_at = time.time()
            try:
                got = json.loads((self.folder / CONTROL).read_text(encoding="utf-8"))
                self._order = got if isinstance(got, dict) else {}
            except (OSError, ValueError):
                self._order = {}
        return self._order

    def paused(self) -> dict | None:
        """اگر مکث است {until, by}، وگرنه None؛ مکثِ تمام‌شده خودش بی‌اثر است."""
        o = self.order()
        if "pause_until" not in o:
            return None
        try:
            until = float(o.get("pause_until") or 0)
        except (TypeError, ValueError):
            return None
        return None if until and until <= time.time() else {"until": until or None, "by": str(o.get("by") or "")[:80]}

    def let_go(self) -> bool:
        """آیا کارِ در حالِ اجرا هم باید رها شود (مکث با requeue)؟"""
        return bool(self.paused()) and bool(self.order().get("requeue"))

    def should_quit(self) -> bool:
        """آیا همسایه خواسته عامل بسته شود؟"""
        return bool(self.order().get("quit"))

    def clear(self) -> None:
        """فرمانِ «بسته شو» که انجام شد پاک می‌شود، تا اجرای بعدی بی‌درنگ بسته نشود؛ مکث سرِ جایش می‌ماند."""
        o = {k: v for k, v in self.order().items() if k != "quit"}
        try:
            if o:
                (self.folder / CONTROL).write_text(json.dumps(o), encoding="utf-8")
            else:
                (self.folder / CONTROL).unlink(missing_ok=True)
        except OSError:
            pass
        self._read_at = 0.0

    # ---- حال
    def began(self, task: dict) -> None:
        """کاری شروع شد."""
        self.task = {"id": task.get("id"), "kind": task.get("kind") or "", "title": kind_fa(task.get("kind") or ""), "started": time.time(), "progress": 0.0, "text": ""}
        self.write()

    def progress(self, fraction: float, text: str) -> None:
        """پیشرفتِ کارِ جاری."""
        if self.task is not None:
            self.task.update(progress=round(float(fraction or 0), 3), text=str(text or "")[:160])

    def ended(self, ok: bool, error: str = "", back: bool = False) -> None:
        """کار تمام شد (back: به صف برگشت)."""
        t, self.task = self.task, None
        if t:
            self.recent.insert(0, {"id": t["id"], "kind": t["kind"], "title": t["title"], "at": time.time(), "seconds": round(time.time() - t["started"], 1),
                                   "outcome": "requeued" if back else "done" if ok else "failed", "error": str(error or "")[:200]})
            del self.recent[KEEP_RECENT:]
        self.write()

    def write(self) -> None:
        """now.json را (یک‌جا، بی حالتِ نیمه‌کاره) می‌نویسد؛ خطای دیسک کار را نمی‌ایستاند."""
        paused = self.paused()
        body = {"at": time.time(), "pid": os.getpid(), "version": self.version, "server": self.server, "online": self.online, "note": self.note[:200],
                "state": "working" if self.task else "paused" if paused else "idle", "task": self.task, "recent": self.recent, "paused": paused}
        with self.lock:
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                tmp = self.folder / (NOW + ".tmp")
                tmp.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, self.folder / NOW)
            except OSError:
                pass
