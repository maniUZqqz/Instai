"""داورِ GPU: هر لحظه فقط یک کارِ سنگین روی کارت، و هنگامِ عوض شدنِ «ساکن» (LLM، ComfyUI، صدا) مدلِ قبلی صریحاً از حافظه خارج می‌شود. بارِ برنامه‌های دیگرِ رایانه را هم می‌سنجد و اگر کارت اشغالِ بیرونی دارد کار را منتظر می‌گذارد (`gpu_busy`). نمونهٔ مشترک: `ARBITER`.

GPU arbiter: one heavy job at a time, with explicit unloading when the occupant changes.

Adapted from the idea of Qasem processing-server/agent.py ServiceManager.prepare_for (Ollama keep_alive 0, ComfyUI /free, stop idle
voice servers). Rules from the brief:
  * never run an LLM, a ComfyUI video job and a voice model on the GPU together;
  * before a job unload what it does not need;
  * another program (e.g. the NMarketing agent) may use the GPU: detect busy VRAM with nvidia-smi, WAIT and show "GPU busy";
  * never kill another program's process.
`hold()` serialises GPU jobs inside this worker; `Lease.use()` switches occupant (unloading the others) inside one job.
"""
from __future__ import annotations

import logging
import threading
import time
from contextlib import contextmanager
from typing import Callable

from . import gpu_turn

log = logging.getLogger("instai.gpu")

# VRAM that may stay in use by others (desktop compositor etc.) before we consider the GPU "busy": max(abs, fraction of total)
BUSY_ABS_MB = 2500
BUSY_FRACTION = 0.25


class Lease:
    """«اجاره»ٔ GPU برای یک کار: اوجِ VRAM و مدتِ نگه‌داری را می‌شمارد."""

    def __init__(self, arbiter: "GPUArbiter", ctx):
        """داور و ctx را می‌گیرد و شمارنده‌ها و رشتهٔ نمونه‌گیری را آماده می‌کند."""
        self.arbiter, self.ctx = arbiter, ctx
        self.t0 = time.time()
        self.peak_mb = 0
        self._stop = threading.Event()
        self._sampler: threading.Thread | None = None
        self.occupant: str | None = None

    def use(self, occupant: str, model: str | None = None) -> None:
        """اعلام می‌کند بعدی چه چیزی روی GPU اجرا می‌شود («llm» | «comfy» | «tts» | «bench»).

        Declare what will run on the GPU next ('llm' | 'comfy' | 'tts' | 'bench'); everything else is unloaded first."""
        if occupant != self.occupant or (occupant == "llm" and model and model != getattr(self, "model", None)):
            self.arbiter.unload_others(occupant)
            if occupant == "llm":
                self.arbiter.unload_other_llms(model)
            self.arbiter.wait_until_free(self.ctx, occupant=occupant)
        self.occupant, self.model = occupant, model

    def start_sampling(self) -> None:
        """اگر GPU قابلِ سنجش است رشتهٔ نمونه‌گیریِ مصرف را راه می‌اندازد."""
        if self.arbiter.probe() is None:
            return

        def loop():
            """هر ۲ ثانیه مصرفِ VRAM را می‌خواند و بیشینه را نگه می‌دارد."""
            while not self._stop.wait(2.0):
                g = self.arbiter.probe()
                if g and g.get("used_mb"):
                    self.peak_mb = max(self.peak_mb, g["used_mb"])

        self._sampler = threading.Thread(target=loop, daemon=True)
        self._sampler.start()

    def stop(self) -> float:
        """نمونه‌گیری را می‌ایستاند و مدتِ نگه‌داری (ثانیه) را برمی‌گرداند."""
        self._stop.set()
        return time.time() - self.t0


class GPUArbiter:
    """داور: یک قفلِ کلی، خروجی‌دادنِ مدل‌های دیگر و انتظار تا آزاد شدنِ کارت."""

    def __init__(self, probe: Callable[[], dict | None] | None = None, unloaders: dict[str, Callable[[], None]] | None = None,
                 poll: float = 5.0, ours: Callable[[], int] | None = None, turn=None, drawing: Callable[[], bool] | None = None):
        """تابعِ سنجشِ GPU، تابع‌های خارج‌کننده، مدلِ «مالِ خودمان» و فاصلهٔ سرکشی را می‌گیرد (برای آزمون قابلِ تزریق است). `turn`: نوبتِ کارت با برنامه‌های دیگرِ همین رایانه (`gpu_turn.Turn`)."""
        self._lock = threading.Lock()
        self.turn = turn
        self._probe = probe
        self._unloaders = unloaders
        self._ours = ours
        self._drawing = drawing          # آیا ComfyUI همین حالا کار می‌کند (آزمون‌ها جایش می‌گذارند)
        self.poll = poll
        self.holder: int | None = None   # job id currently holding the GPU
        self.busy_reason = ""
        self._left: tuple[str, int] | None = None      # what our last job left on the card: (occupant, MB in use when it ended)

    @property
    def busy(self) -> bool:
        """تا وقتی یک کارِ GPUیِ این پردازه کارت را در اختیار دارد True است (برای هر GPU یک کارِ سنگین).

        True while a GPU job of this process holds the card (one heavy job per GPU)."""
        return self._lock.locked()

    # --- injectable pieces (tests replace them)
    def probe(self) -> dict | None:
        """وضعیتِ فعلیِ GPU (مصرف، حافظه) یا None."""
        if self._probe is not None:
            return self._probe()
        from instai.core import hardware

        return hardware.gpu_status()

    def unloaders(self) -> dict[str, Callable[[], None]]:
        """توابعِ خارج‌کردنِ مدل‌ها از GPU: `llm` (Ollama)، `comfy` (ComfyUI.free) و `voice` (سرورهای صدایی که خودمان راه انداخته‌ایم)."""
        if self._unloaders is not None:
            return self._unloaders
        from instai.core import runtime
        from instai.providers.comfy.client import ComfyClient
        from instai.providers.ollama import OllamaProvider

        def llm():
            """همهٔ مدل‌های Ollama را از حافظه بیرون می‌کشد."""
            OllamaProvider(runtime.ollama_url()).unload()

        def comfy():
            """اگر ComfyUI روشن است مدل‌هایش را آزاد می‌کند (`free`)."""
            c = ComfyClient(runtime.comfyui_url())
            if c.is_up():
                c.free()

        def voice():  # the voice servers this process started (never a server another program runs)
            """سرورهای صدایی را که همین برنامه شروع کرده آزاد می‌کند (هرگز سروری را که برنامهٔ دیگری راه انداخته)."""
            from instai.providers.audio import services

            services.unload_voice()

        return {"llm": llm, "comfy": comfy, "voice": voice}

    def unload_others(self, occupant: str) -> None:
        """همهٔ ساکنان به‌جز `occupant` را از GPU بیرون می‌کشد (گفتار/افکت/موسیقی یک ساکن‌اند: «voice»)."""
        unloaders = self.unloaders()
        if occupant in ("tts", "sfx", "music") and "voice" in unloaders:
            occupant = "voice"                      # speech, effects and music all live in the voice servers
        for name, fn in unloaders.items():
            if name != occupant:
                try:
                    fn()
                except Exception as e:  # noqa: BLE001 - unloading is best effort
                    log.warning("unload %s failed: %s", name, e)
        if self._left is not None and self._left[0] != occupant:
            self._left = None                       # those models were just sent away: what is on the card from now on is somebody else's

    def unload_other_llms(self, keep: str | None) -> None:
        """مدلِ Ollamaی دیگری که هنوز در حافظه است (از کارِ قبلی مانده یا برنامهٔ دیگری بار کرده) VRAM می‌خورد؛ خالی‌اش می‌کند.

        Another Ollama model still in memory (kept alive after an earlier job, or loaded by another program) takes VRAM the new model
        needs: Ollama then puts fewer of its layers on the GPU and runs the rest on the CPU. Unload every model except the one we are
        about to use."""
        if self._unloaders is not None or not keep:        # tests inject their own unloaders
            return
        try:
            from instai.core import runtime
            from instai.providers.ollama import OllamaProvider

            OllamaProvider(runtime.ollama_url()).unload(keep=keep)
        except Exception as e:  # noqa: BLE001 - best effort
            log.warning("unload other llms failed: %s", e)

    def our_load_mb(self) -> int:
        """VRAMِ سرویس‌هایی که خودمان مدیریت می‌کنیم (مدل‌های بارشدهٔ Ollama و تخصیصِ torchِ ComfyUI).

        VRAM held by services WE manage (Ollama's loaded models, ComfyUI's torch allocation). With an injected probe (tests) it is 0
        unless `ours` is injected too. Without this, a model ComfyUI keeps loaded after our own job would look like 'another program'."""
        if self._ours is not None:
            return self._ours()
        if self._probe is not None:
            return 0
        from instai.core import hardware, runtime

        mb = 0
        try:
            for m in hardware._get_json(runtime.ollama_url().rstrip("/") + "/api/ps", 1.0).get("models", []):
                mb += int((m.get("size_vram") or 0) / 1048576)
        except Exception:  # noqa: BLE001
            pass
        try:
            dev = (hardware._get_json(runtime.comfyui_url().rstrip("/") + "/system_stats", 1.0).get("devices") or [{}])[0]
            if dev.get("torch_vram_total"):
                mb += int(dev["torch_vram_total"] / 1048576) + 600  # + the CUDA context
        except Exception:  # noqa: BLE001
            pass
        from instai.providers.audio import services

        return mb + services.our_vram_mb()

    def foreign_load_mb(self) -> int:
        """VRAMِ برنامه‌های دیگر.

        VRAM used by OTHER programs: total used minus what Ollama/ComfyUI report as theirs (0 when there is no GPU/nvidia-smi)."""
        g = self.probe()
        if not g or g.get("used_mb") is None:
            return 0
        # ComfyUI از ۰٫۲۰ مدل را بیرون از حسابِ torch نگه می‌دارد: ۱۰ گیگ در کارت بود و خودش ۶۴ مگابایت می‌گفت، پس عکسِ دوم منتظرِ مدلِ عکسِ اول می‌ماند. برای همین آنچه در پایانِ
        # کارِ خودمان در کارت بود هم «مالِ ما» حساب می‌شود، تا وقتی که خودمان بیرونش کنیم.
        ours = max(self.our_load_mb(), self._left[1] if self._left else 0)
        other = max(0, g["used_mb"] - ours)
        limit = max(BUSY_ABS_MB, int((g.get("total_mb") or 0) * BUSY_FRACTION))
        return other if other > limit else 0

    def comfy_at_work(self) -> bool:
        """آیا ComfyUI همین حالا چیزی می‌سازد؟ کارهای خودمان پشتِ `_lock` یکی‌یکی‌اند، پس این مالِ کسی دیگر است: برنامهٔ دیگری یا آدمی که با ComfyUI کار می‌کند."""
        if self._drawing is not None:
            return self._drawing()
        if self._probe is not None:                    # tests inject their own card
            return False
        try:
            from instai.core import runtime
            from instai.providers.comfy.client import ComfyClient

            return ComfyClient(runtime.comfyui_url()).queue_busy() is True
        except Exception:  # noqa: BLE001 - it cannot be told: behave as before
            return False

    def wait_until_free(self, ctx, timeout: float = 7200, occupant: str = "") -> None:
        """تا وقتی برنامهٔ دیگری از کارت استفاده می‌کند منتظر می‌ماند (و دلیل را به کار نشان می‌دهد)؛ بعد از `timeout` خطای قابلِ‌تلاشِ gpu_busy."""
        t0, asked = time.time(), 0.0
        while True:
            used = self.foreign_load_mb()
            # مدلِ متن یا صدا کنارِ کلیپِ نیمه‌کارهٔ کسی دیگر: هر دو روی یک کارت قفل می‌شوند و هیچ‌کدام جلو نمی‌رود. کارِ خودِ ComfyUI در صفِ خودش می‌ایستد.
            drawing = occupant != "comfy" and self.comfy_at_work()
            if not used and not drawing:
                if self.busy_reason:
                    self.busy_reason = ""
                    ctx.waiting("")
                return
            self.busy_reason = "GPU busy: ComfyUI is making a picture or clip for another program" if drawing else f"GPU busy: another program uses {used / 1024:.1f} GB of VRAM"
            ctx.waiting(self.busy_reason)
            if self.turn is not None:
                self.turn.need_room()          # the neighbour may hold a model it does not use right now
            if time.time() - asked > 60:       # ComfyUI may still hold the model of an earlier job (ours before a restart, or the neighbour's)
                asked = time.time()
                self._let_go_of_leftovers()
            ctx.check()
            if time.time() - t0 > timeout:
                from instai.providers.base import ProviderError

                raise ProviderError("The GPU stayed busy (used by another program); try again later.", retryable=True, code="gpu_busy")
            ctx.sleep(self.poll)

    def _let_go_of_leftovers(self) -> None:
        """اگر ComfyUI بی‌کار است مدل‌های مانده در حافظه‌اش را رها می‌کند؛ کارِ در حالِ اجرای کسی دست نمی‌خورد."""
        if self._probe is not None:                    # tests inject their own card
            return
        try:
            from instai.core import runtime
            from instai.providers.comfy.client import ComfyClient

            c = ComfyClient(runtime.comfyui_url())
            if c.is_up() and c.queue_busy() is False:
                c.free()
        except Exception as e:  # noqa: BLE001 - best effort
            log.warning("could not free ComfyUI: %s", e)

    def _not_our_turn(self, ctx, who: str) -> None:
        """هنگامِ انتظار برای نوبت: دلیل را به کار نشان می‌دهد، مدلِ صدای بی‌کارِ خودمان را به صاحبِ نوبت می‌دهد و اگر کار لغو شده باشد انتظار را می‌شکند.

        The waiting job of ours holds `_lock`, so make_room() can do nothing now: without the release here the holder waited for memory
        that only we could free, and we waited for its turn (12/29: a film stood still for 12 minutes)."""
        if self.turn.others_need_room():
            self._drop_voice()
        ctx.waiting("GPU busy: " + ({"nm": "NMarketing"}.get(who, who) or "another program") + " is using the card; ours is the next turn")
        ctx.check()

    @staticmethod
    def _drop_voice() -> None:
        """سرورهای صدایی را که خودمان روشن کرده‌ایم می‌بندد (فقط وقتی کاری از ما در حالِ اجرا نیست)."""
        from instai.providers.audio import services

        if services.our_vram_mb():
            services.unload_voice()

    def make_room(self, idle_s: float = 90.0) -> bool:
        """برنامهٔ همسایه جا می‌خواهد، یا موتورِ صدا مدتی بی‌کار مانده: اگر خودمان کاری در دست نداریم سرورهای صدا بسته می‌شوند. True اگر چیزی بسته شد.

        Called every few seconds by the worker of a processing PC (remote/agent.py)."""
        from instai.providers.audio import services

        if not services.our_vram_mb() or not self._lock.acquire(blocking=False):
            return False
        try:
            if self.turn is not None and self.turn.others_need_room():
                services.unload_voice()
            else:
                services.MANAGER.reap_idle(idle_s)
        finally:
            self._lock.release()
        return not services.our_vram_mb()

    @contextmanager
    def hold(self, ctx, occupant: str = "llm", model: str | None = None):
        """کارهای GPU را پشتِ هم می‌چیند؛ یک `Lease` می‌دهد.

        Serialise GPU jobs; yields a Lease. Waiting for the lock or for foreign VRAM keeps the job responsive to cancel."""
        while not self._lock.acquire(timeout=1.0):
            ctx.waiting("waiting for another GPU job of InstAI")
            ctx.check()
        try:
            # from here the lock is ours: whatever fails (even the first database write) it must be given back
            if self.turn is not None:
                self.turn.take(lambda who: self._not_our_turn(ctx, who))
            ctx.waiting("")
            self.holder = ctx.job.pk
            lease = Lease(self, ctx)
            try:
                lease.use(occupant, model)
                lease.start_sampling()
                yield lease
            finally:
                secs = lease.stop()
                g = self.probe()
                if g and g.get("used_mb") is not None and lease.occupant:
                    self._left = (lease.occupant, int(g["used_mb"]))
                ctx.add_gpu_seconds(secs, lease.peak_mb)
        finally:
            self.holder = None
            if self.turn is not None:
                self.turn.give()
            self._lock.release()


ARBITER = GPUArbiter(turn=gpu_turn.Turn("instai"))
