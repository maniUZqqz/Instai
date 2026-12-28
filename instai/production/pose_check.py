"""کی‌فریمِ هر حرکتِ ورزشی پیش از ساختِ ویدیو با راهنمایش سنجیده می‌شود؛ حالتِ غلط دوباره کشیده می‌شود.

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
#: گردشِ کارهایی که از راهنمای تن می‌کشند و مقدارِ تغییرشان (denoise) کم‌شدنی است
GUIDED = ("flux_dev_fp8_img2img", "flux_dev_fp8_beside")


def enabled() -> bool:
    """متغیرِ ``INSTAI_MOVE_POSE_CHECK=0`` سنجش را خاموش می‌کند (پیش‌فرض روشن)."""
    return os.environ.get("INSTAI_MOVE_POSE_CHECK", "1").strip().lower() not in ("0", "off", "no", "false")


def guide_of(shot) -> Path | None:
    """راهنمای تنِ یک نمای ورزشی؛ مجری و نمای سه‌بعدی راهِ خودشان را دارند ⇒ None."""
    from instai.agents import moves

    if getattr(shot, "technique", "") in ("talking_video", "three_d", "puppet_2d"):
        return None
    return moves.guide_for(shot.image_prompt or "")


def measure(ctx, guide: Path, picture: Path) -> dict | None:
    """فرقِ حالتِ تنِ عکس با راهنما (``pose_match.compare``)؛ None یعنی «نشد بسنجیم»."""
    from PIL import Image

    from .hero import fit_guide

    if not enabled() or not autofix.available():
        return None
    work = Path(tempfile.mkdtemp(prefix="pose-"))
    try:
        with Image.open(picture) as im:
            size = (im.width // 2 * 2, im.height // 2 * 2)
            im.convert("RGB").resize(size).save(work / "f1.png")
        fit_guide(guide, work / "f0.png", *size)
        ffmpeg.run(["-framerate", "16", "-i", str(work / "f%d.png"), "-c:v", "libx264", "-crf", "8", "-g", "1", "-pix_fmt", "yuv420p", str(work / "clip.mp4")])
        res = compute.run_task(ctx, autofix.KIND, {"video": "clip.mp4", "timeout": autofix.SCAN_TIMEOUT_S}, inputs={"clip.mp4": work / "clip.mp4"},
                               needs=[guard.CAPABILITY], vram_mb=0, timeout=autofix.SCAN_TIMEOUT_S + 120, wait_timeout=autofix.SCAN_WAIT_S)
        try:
            frames = json.loads(res.file("observations.json").read_text(encoding="utf-8"))["frames"]
        finally:
            res.cleanup()
        people = [f["people"][0]["kp"] if f.get("people") else None for f in frames[:2]]
        if len(people) < 2 or people[0] is None:
            return None
        return pose_match.compare(people[0], people[1]) if people[1] is not None else {"worst": 180.0, "part": "nobody", "parts": {}}
    except autofix.STOP:
        raise
    except Exception as e:  # noqa: BLE001 - سنجش هرگز ساختِ کی‌فریم را نمی‌اندازد
        log.warning("pose of %s was not checked (%s): %s", Path(picture).name, type(e).__name__, e)
        return None
    finally:
        shutil.rmtree(work, ignore_errors=True)
