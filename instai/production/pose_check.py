"""کی‌فریمِ هر نمای آدم‌دار پیش از ساختِ ویدیو سنجیده می‌شود: حرکتِ ورزشی با راهنمایش، و هر آدمی برای دستِ اضافه؛ عکسِ غلط دوباره کشیده می‌شود.

چرا: در NM (فیلمِ ۵۶ چغر) مدلِ عکس آرنجِ راهنما را پایین آورد و «کششِ سینه کنارِ در» مردی شد که به در تکیه داده؛ InstAI همان راه را می‌رود.
چطور: راهنما و عکس دو قابِ یک کلیپِ کوتاه می‌شوند؛ کارِ ``video.guard`` (روی پردازنده، چند ثانیه) نقطه‌های تن را می‌دهد و ``pose_match`` زاویه‌ها را
مقایسه می‌کند. فرقِ بیشتر از ``LIMIT`` ⇒ ساختِ دوباره با وفاداریِ بیشتر به راهنما؛ بهترین عکس می‌ماند. سنجش: ۹۰ عکس؛ درست‌ها تا ۲۴ درجه، غلط‌ها از ۴۷ به بالا.
همتا: ``NMarketing:backend/services/video/pose_check.py`` (هر دو را عوض کنید). که صدا می‌زند: ``pipeline.step_keyframes``.

A movement keyframe is measured against its body guide before the video is made; a wrong pose is drawn again, closer to the guide."""
from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
from pathlib import Path

from instai.gpu import compute, guard
from instai.render import ffmpeg

from . import autofix, pose_match

log = logging.getLogger("instai.pose")

#: بیشترین فرقِ پذیرفتنیِ جهتِ یک دست یا پا با راهنما، به درجه
LIMIT = 35.0
#: هر بارِ ساختِ دوباره چقدر از «مقدارِ تغییرِ راهنما» کم شود؛ تعدادِ همین فهرست تعدادِ بارهاست
LESS = (0.0, 0.08, 0.16)
#: عکسی که دستِ اضافه دارد حداکثر چند بار دیگر، با دانهٔ تازه، کشیده می‌شود
AGAIN = 2
#: نمرهٔ یک دستِ اضافه (از هر حالتِ پذیرفتنی بدتر)، و نمرهٔ عکسی که بعد از یک عکسِ خراب آمد و نشد دست‌هایش را شمرد
HAND, UNSURE = 60.0, 50.0
#: گردشِ کارهایی که از راهنمای تن می‌کشند و مقدارِ تغییرشان (denoise) کم‌شدنی است
GUIDED = ("flux_dev_fp8_img2img", "flux_dev_fp8_beside")
#: فشرده‌سازیِ کلیپِ کوتاهِ وارسی: همان کیفیتِ کلیپ‌های واقعی. با «بی‌افت و هر قاب جدا» (crf 8، g 1) یک عکس ۸۵۰ کیلوبایت می‌شد و روی خطِ کند
#: چند دقیقه در راه بود؛ حالا ۲۳۰ کیلوبایت است و موتور همان را می‌بیند (PSNR ۴۵٫۵، ۱۴۰۵/۱۰/۱۰)
PACK = ("-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p")


def enabled() -> bool:
    """متغیرِ ``INSTAI_MOVE_POSE_CHECK=0`` سنجش را خاموش می‌کند (پیش‌فرض روشن)."""
    return os.environ.get("INSTAI_MOVE_POSE_CHECK", "1").strip().lower() not in ("0", "off", "no", "false")


def guide_of(shot) -> Path | None:
    """راهنمای تنِ یک نمای ورزشی؛ مجری و نمای سه‌بعدی راهِ خودشان را دارند ⇒ None."""
    from instai.agents import moves

    if getattr(shot, "technique", "") in ("talking_video", "three_d", "puppet_2d"):
        return None
    return moves.guide_for(shot.image_prompt or "")


def look(ctx, pictures: list[Path]) -> list[dict] | None:
    """آنچه موتور در هر عکس می‌بیند (``people``، ``faces``، ``hands``) در اندازهٔ عکسِ اول. همهٔ عکس‌ها قاب‌های یک کلیپ می‌شوند، پس یک کارِ چندثانیه‌ای بس است. None یعنی «نشد بسنجیم»."""
    from PIL import Image

    if not enabled() or not autofix.available():
        return None
    work = Path(tempfile.mkdtemp(prefix="pose-"))
    try:
        with Image.open(pictures[0]) as im:
            size = (im.width // 2 * 2, im.height // 2 * 2)
        for n, path in enumerate([*pictures, pictures[-1]]):                   # موتور دست‌کم دو قاب می‌خواهد؛ یک عکسِ تنها هم سنجیده می‌شود
            with Image.open(path) as im:
                im.convert("RGB").resize(size).save(work / f"f{n}.png")
        ffmpeg.run(["-framerate", "16", "-i", str(work / "f%d.png"), *PACK, str(work / "clip.mp4")])
        res = compute.run_task(ctx, autofix.KIND, {"video": "clip.mp4", "timeout": autofix.SCAN_TIMEOUT_S}, inputs={"clip.mp4": work / "clip.mp4"},
                               needs=[guard.CAPABILITY], vram_mb=0, timeout=autofix.SCAN_TIMEOUT_S + 120, wait_timeout=autofix.SCAN_WAIT_S)
        try:
            frames = json.loads(res.file("observations.json").read_text(encoding="utf-8"))["frames"]
        finally:
            res.cleanup()
        return frames[:len(pictures)] if len(frames) >= len(pictures) else None
    except autofix.STOP:
        raise
    except Exception as e:  # noqa: BLE001 - سنجش هرگز ساختِ کی‌فریم را نمی‌اندازد
        log.warning("%s was not looked at (%s): %s", ", ".join(Path(x).name for x in pictures), type(e).__name__, e)
        return None
    finally:
        shutil.rmtree(work, ignore_errors=True)


def people(ctx, pictures: list[Path]) -> list[list] | None:
    """آدم‌های هر عکس (هر آدم: نقطه‌های تنش)؛ None یعنی «نشد ببینیم»."""
    seen = look(ctx, pictures)
    return seen and [[one["kp"] for one in f.get("people") or []] for f in seen]


def _extra(frame: dict) -> int | None:
    """چند دستِ اضافه در یک عکسِ دیده‌شده؛ None: شمرده نشد (مدلش روی رایانه نیست یا تن دیده نمی‌شود)."""
    return pose_match.extra_hands(frame.get("people") or [], frame["hands"]) if "hands" in frame else None


def extra_hands(ctx, picture: Path) -> int | None:
    """چند دستِ اضافه در این عکس هست؛ ۰ یعنی درست، None یعنی «نشد بشماریم» (عکس همان می‌ماند). همتای NM: ``pose_check.natural``."""
    seen = look(ctx, [picture])
    return _extra(seen[0]) if seen else None


def measure(ctx, guide: Path, picture: Path) -> dict | None:
    """فرقِ حالتِ تنِ عکس با راهنما (``pose_match.compare``)؛ None یعنی «نشد بسنجیم»."""
    from PIL import Image

    from .hero import fit_guide

    if not enabled() or not autofix.available():
        return None
    work = Path(tempfile.mkdtemp(prefix="guide-"))
    try:
        with Image.open(picture) as im:
            size = (im.width // 2 * 2, im.height // 2 * 2)
        fit_guide(guide, work / "guide.png", *size)
        seen = look(ctx, [work / "guide.png", picture])
    except OSError as e:
        log.warning("pose of %s was not checked: %s", Path(picture).name, e)
        return None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    bodies = [[one["kp"] for one in f.get("people") or []] for f in seen or []]
    if not seen or not bodies[0]:
        return None
    found = pose_match.compare(bodies[0][0], bodies[1][0]) if bodies[1] else {"worst": 180.0, "part": "nobody", "parts": {}}
    return {**found, "worst": 180.0, "part": "a hand too many"} if found and _extra(seen[1]) else found
