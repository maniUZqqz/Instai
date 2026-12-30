"""«رنگِ یکسان»: همهٔ تکه‌های درونیِ فیلم با رنگِ خانه (BT.601) ساخته می‌شوند و فیلمِ آخر با BT.709 و برچسبش بیرون می‌آید؛
`HOUSE`، `FINISH`، `TAGS`، `HOUSE_TAGS` و `space`.

One way of storing colour, start to finish.  Every engine of ours (ComfyUI clips, the puppet and action renderers, stills through zoompan) makes RGB pictures and ffmpeg
turns them into YUV with the BT.601 numbers.  The finished film carried those numbers without saying so; phones and browsers take an unlabelled HD film for BT.709 and showed
greens and reds up to 20 steps of 255 away from the picture that was approved (measured 1405/10/09).  So:

* a shot's clip is brought to BT.601 whatever came in (a retaken or uploaded clip may be BT.709 or full range) and says so: `HOUSE`;
* the very last step of the film turns the numbers into BT.709 and writes the tags: `FINISH` + `TAGS`; subtitles are burned before it.

NM has the same rule in `services/editing/sourcecolour.py`."""
from __future__ import annotations

import subprocess

from . import ffmpeg

_NAMES = "colorspace={m}:color_primaries={m}:color_trc={m}"
_FINE = "flags=bicubic+accurate_rnd+full_chroma_int+full_chroma_inp"
#: frames that already have the house numbers, said out loud (concat and xfade then see equal inputs)
IS_HOUSE = "setparams=range=tv:" + _NAMES.format(m="smpte170m")
#: whatever came in → the house numbers
HOUSE = f"scale=out_color_matrix=bt601:out_range=tv:{_FINE},format=yuv420p,{IS_HOUSE}"
_IS_709 = "setparams=range=tv:" + _NAMES.format(m="bt709")
#: house numbers → the film people get
FINISH = f"scale=in_color_matrix=bt601:in_range=tv:out_color_matrix=bt709:out_range=tv:{_FINE},format=yuv420p,{_IS_709}"
#: any labelled film → the film people get (`scale=…` of the caller may stand before it)
TO_709 = f"scale=out_color_matrix=bt709:out_range=tv:{_FINE},format=yuv420p,{_IS_709}"


def _tags(name: str) -> list[str]:
    """گزینه‌های رمزگذار که برچسبِ رنگ را در فایل می‌نویسند."""
    return ["-color_range", "tv", "-colorspace", name, "-color_primaries", name, "-color_trc", name]


TAGS, HOUSE_TAGS = _tags("bt709"), _tags("smpte170m")


def space(path) -> str:
    """«bt709» اگر فایل خودش گفته باشد، وگرنه «bt601» (رنگِ خانه). خوانده نشد ⇒ «bt601»."""
    try:
        text = subprocess.run([ffmpeg.binaries()[0], "-hide_banner", "-i", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stderr
    except (ffmpeg.FFmpegError, OSError, subprocess.TimeoutExpired):
        return "bt601"
    line = next((ln for ln in text.splitlines() if "Video:" in ln and "Stream #" in ln), "")
    return "bt709" if "bt709" in line else "bt601"


def same_as(path) -> tuple[str, list[str]]:
    """(فیلتر، گزینه‌ها) برای فایلی که باید همان رنگِ `path` را داشته باشد (نمای از‌نو‌ساخته‌شده کنارِ بقیهٔ فیلم)."""
    return (TO_709, TAGS) if space(path) == "bt709" else (HOUSE, HOUSE_TAGS)
