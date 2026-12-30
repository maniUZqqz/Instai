"""دو موتورِ جدا از ComfyUI روی سیستمِ پردازش: «دوربینِ عمق» (`image.move`) و «لب‌خوانی» (`video.lipsync`)؛ پیدا کردنِ پایتون و مدل، هیچ‌چیز دانلود نمی‌شود.

`multiangle_engine.py`، `multiangle_core.py` و `lipsync_engine.py` (کنارِ همین فایل) رونوشتِ بی‌تغییرِ همان فایل‌ها در `NMarketing:processing/` هستند
(**در NM ویرایش شود و اینجا کپی شود**؛ آزمونِ `tests/test_engines.py` فقط قراردادِ خطِ فرمان را نگه می‌دارد). مدل‌ها و محیط‌ها همان‌ها که NM در پوشهٔ دادهٔ نود
می‌گذارد. نبودِ هر کدام ⇒ توانش گزارش نمی‌شود و نما به راهِ قبلی می‌رود. فراخوان: `capabilities.py`، `executors.py`.

Finds what the depth camera (Depth-Anything-V2-Small, Apache-2.0) and the lip-sync (LatentSync 1.5) need on this PC. Nothing is ever downloaded.
"""
from __future__ import annotations

import os
from pathlib import Path

from . import guard

HERE = Path(__file__).parent
DEPTH_ENGINE, LIPS_ENGINE, ACTION_ENGINE = HERE / "multiangle_engine.py", HERE / "lipsync_engine.py", HERE / "action_engine.py"
DEPTH, LIPS, ACTION = "image:depth_move", "video:lipsync", "image:action"
#: (فایل، کمترین اندازه)؛ فایلِ نیمه‌دانلود شمرده نمی‌شود
DEPTH_FILES = (("depth-anything-v2-small.onnx", 90_000_000),)
LIPS_FILES = (("latentsync_unet_fp16.safetensors", 2_000_000_000), ("whisper/tiny.pt", 75_000_000), ("vae/diffusion_pytorch_model.safetensors", 334_000_000))


def _folder(name: str, files) -> Path | None:
    """نخستین پوشهٔ `models/<name>` که همهٔ فایل‌ها را کامل دارد، یا None."""
    for d in guard.data_dirs():
        root = d / "models" / name
        try:
            if all((root / rel).stat().st_size >= least for rel, least in files):
                return root
        except OSError:
            continue
    return None


def _off(env: str) -> bool:
    """آیا مالک این موتور را با متغیرِ محیطی خاموش کرده است؟"""
    return os.environ.get(env, "1").strip().lower() in ("0", "off", "no", "false")


def depth() -> tuple[str, Path] | None:
    """`(پایتون، پوشهٔ مدل)` ِ دوربینِ عمق یا None. `INSTAI_DEPTH_CAMERA=0` خاموشش می‌کند. روی پردازندهٔ معمولی کار می‌کند."""
    models = None if _off("INSTAI_DEPTH_CAMERA") else _folder("multiangle", DEPTH_FILES)
    python = guard.find_python() if models else None
    return (python, models) if python else None


def action() -> str | None:
    """پایتونی که موتورِ اکشن با آن اجرا می‌شود (numpy و OpenCV) یا None. مدل و کارتِ گرافیک نمی‌خواهد؛ فقط روی سیستمی که پوشهٔ دادهٔ نود دارد، نه روی سرورِ سایت که دو هسته بیشتر ندارد. `INSTAI_ACTION=0` خاموشش می‌کند."""
    return None if _off("INSTAI_ACTION") or not guard.data_dirs() else guard.find_python()


def lips() -> tuple[str, Path] | None:
    """`(پایتون، پوشهٔ مدل)` ِ لب‌خوانی یا None. `INSTAI_LIPSYNC=0` خاموشش می‌کند. ۳ گیگ حافظهٔ کارت می‌خواهد."""
    models = None if _off("INSTAI_LIPSYNC") else _folder("latentsync-1.5", LIPS_FILES)
    if models is None:
        return None
    for d in guard.data_dirs():
        for tail in (("Scripts", "python.exe"), ("bin", "python")):
            python = d.joinpath("venvs", "lipsync", *tail)
            if python.is_file():
                return str(python), models
    return None
