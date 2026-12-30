"""«آیا این رایانه می‌تواند همهٔ فریم‌های یک کلیپ را وارسی کند؟»: پیدا کردنِ پایتون و مدل‌های نگهبانِ ویدیو؛ هیچ‌چیز دانلود نمی‌شود.

`vguard_engine.py` (کنارِ همین فایل) رونوشتِ بی‌تغییرِ `NMarketing:processing/vguard_engine.py` است (**در NM ویرایش شود و اینجا کپی شود**) و مدل‌ها همان‌ها که
NM در `<پوشهٔ دادهٔ نود>/models/vguard` و `models/multiangle` می‌گذارد. پایتونش هر محیطی است که numpy، OpenCV و onnxruntime دارد (اول `venvs/multiangle` ِ NM).
اگر NM روی این رایانه نباشد، بسته‌های `video-guard` و `depth-camera` ِ `manifests/guard.json` همین‌ها را در پوشهٔ خودِ InstAI می‌گذارند (`Download-Models.bat` یا صفحهٔ مدل‌ها).
نبودِ هر کدام ⇒ توانِ `video:guard` گزارش نمی‌شود و ساختِ ویدیو دقیقاً مثلِ پیش است. کارِ `video.guard` در `executors.py` است و تصمیم‌ها در سایت
(`production/guard_core.py`, `production/autofix.py`). فراخوان: `capabilities.py`، `executors.py`.

Finds what the whole-frame video guard needs on this PC (the engine copied from NMarketing, its models, a Python with numpy + OpenCV + onnxruntime).
Nothing is ever downloaded from here (the packages of manifests/guard.json are fetched by the downloader); when something is missing the capability is simply absent.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from django.conf import settings

ENGINE = Path(__file__).with_name("vguard_engine.py")
CAPABILITY = "video:guard"
#: (زیرپوشهٔ models، فایل، اندازهٔ دقیق)؛ همتا: NMarketing processing/vguard_jobs.py::FILES
MODEL_FILES = (
    ("vguard", "object_detection_yolox_2022nov.onnx", 35858002),
    ("vguard", "dw-ll_ucoco_384.onnx", 134399116),
    ("vguard", "face_recognition_sface_2021dec.onnx", 38696353),
    ("multiangle", "face_detection_yunet_2023mar.onnx", 232589),
)
#: شمارندهٔ دست (Grounding DINO tiny، Apache-2.0)؛ اختیاری: اگر نباشد نگهبان کار می‌کند و فقط دستِ اضافه را نمی‌شمارد. موتور خودش پیدایش می‌کند
HANDS_FILE = ("vguard", "grounding_dino_tiny_uint8.onnx", 203824675)
PROBE = "import numpy, cv2, onnxruntime; cv2.FaceDetectorYN; cv2.FaceRecognizerSF"
RETRY_S = 600                                     # a Python that could not import is asked again after this (packages may arrive later)
_PROBED: dict[tuple[str, float], tuple[bool, float]] = {}


def data_dirs() -> list[Path]:
    """پوشه‌هایی که ممکن است پوشهٔ دادهٔ سیستمِ پردازش باشند، محتمل‌ترین اول.

    Folders that may be the processing node's data folder, most likely first."""
    from instai.core import discovery
    from instai.voicetone import ear

    out = [os.environ.get("INSTAI_VGUARD_DATA", "")]
    out.append(str(ear.shared_dir()))
    if discovery.defaults_enabled():
        out += [os.environ.get(v, "") for v in ("NM_DATA", "NM_DATA_DIR", "NMARKETING_DATA", "NMARKETING_DATA_DIR")]
        try:
            pointer = Path(os.environ.get("LOCALAPPDATA") or "") / "NMarketing" / "data-root.txt"
            if os.environ.get("LOCALAPPDATA") and pointer.is_file():
                out.append(pointer.read_text(encoding="utf-8-sig").strip().strip('"'))
        except (OSError, UnicodeError):
            pass
        out.append(str(Path.home() / "NMarketing-data"))
    # last: what InstAI itself downloaded (manifests/guard.json): <InstAI>/models/vguard + models/multiangle + venvs/multiangle
    models = Path(settings.MODELS_DIR)
    out += [str(models.parent)] if models.name == "models" else []
    out.append(str(settings.BASE_DIR))
    return [Path(d) for d in dict.fromkeys(x.strip() for x in out if x and x.strip())]


def find_models(dirs: list[Path] | None = None) -> Path | None:
    """نخستین پوشهٔ `models` که هر چهار فایل را کامل دارد، یا None.

    The first models folder that holds all four files at their exact size."""
    for d in data_dirs() if dirs is None else dirs:
        root = d / "models"
        try:
            if all((root / sub / name).stat().st_size == size for sub, name, size in MODEL_FILES):
                return root
        except OSError:
            continue
    return None


def _can_run(python: str) -> bool:
    """آیا این پایتون کتابخانه‌های موتور را بار می‌کند؟ (نتیجه نگه داشته می‌شود)."""
    try:
        key = (python, os.path.getmtime(python))
    except OSError:
        return False
    seen = _PROBED.get(key)
    if seen and (seen[0] or time.time() - seen[1] < RETRY_S):
        return seen[0]
    try:
        ok = subprocess.run([python, "-c", PROBE], capture_output=True, timeout=120, stdin=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode == 0
    except (OSError, subprocess.SubprocessError):
        ok = False
    _PROBED[key] = (ok, time.time())
    return ok


def find_python(dirs: list[Path] | None = None) -> str | None:
    """پایتونی که numpy + OpenCV + onnxruntime دارد: تنظیمِ مالک، بعد محیط‌های پوشهٔ داده (اول multiangle)، بعد پایتونِ خودِ InstAI.

    A Python with numpy, OpenCV and onnxruntime."""
    cands = [os.environ.get("INSTAI_VGUARD_PYTHON", "")]
    for d in data_dirs() if dirs is None else dirs:
        for name in ("multiangle", "asr", "rvm"):
            cands += [str(d / "venvs" / name / "Scripts" / "python.exe"), str(d / "venvs" / name / "bin" / "python")]
    cands.append(sys.executable)
    return next((c for c in cands if c and os.path.isfile(c) and _can_run(c)), None)


def find() -> tuple[str, Path] | None:
    """`(پایتون، پوشهٔ مدل‌ها)` اگر وارسی همین حالا روی این رایانه شدنی است؛ وگرنه None. `INSTAI_VGUARD=0` خاموشش می‌کند.

    (python, models folder) when the guard can run here."""
    if os.environ.get("INSTAI_VGUARD", "1").strip().lower() in ("0", "off", "no", "false"):
        return None
    dirs = data_dirs()
    models = find_models(dirs)          # first: without the models no Python is started at all
    if models is None:
        return None
    python = find_python(dirs)
    return (python, models) if python else None
