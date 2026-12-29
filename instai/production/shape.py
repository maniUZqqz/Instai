"""شکلِ قابِ فیلم (نسبتِ تصویر): یک جای واحد برای اندازهٔ عکس، ویدیو، مونتاژ و واژه‌هایی که در دستورِ ساختِ تصویر می‌آید.

The frame shape of a film (aspect ratio), in one place: keyframe, video clip, preview and final sizes, and the words a prompt writer uses.
The page chooses it (`visual.aspect_ratio`). Every size is a multiple the engines accept (16) with about the pixel count of 9:16, so memory and
time do not grow; the 9:16 numbers are exactly the ones InstAI always used. 4:5 is not offered: the motion-graphics renderer cannot draw it."""
from __future__ import annotations

DEFAULT = "9:16"
ASPECTS = ("9:16", "1:1", "16:9")

#: عکسِ هر نما (کی‌فریم): پیش‌نویس و نهایی
_KEYFRAME = {"9:16": {"preview": (448, 800), "final": (832, 1472)},
             "1:1": {"preview": (592, 592), "final": (1104, 1104)},
             "16:9": {"preview": (800, 448), "final": (1472, 832)}}
#: کلیپِ متحرکِ مدلِ ویدیو
_VIDEO = {"9:16": (480, 832), "1:1": (624, 624), "16:9": (832, 480)}
#: برگهٔ طراحیِ قاب (نه برگهٔ شخصیت)
_SHEET = {"9:16": (576, 1024), "1:1": (768, 768), "16:9": (1024, 576)}
_WORDS = {"9:16": "vertical 9:16", "1:1": "square 1:1", "16:9": "horizontal 16:9"}


def clean(value) -> str:
    """نسبتِ پشتیبانی‌شده؛ هر مقدارِ دیگر (مثلاً ۴:۵ِ ذخیره‌شده از پیش) همان ۹:۱۶ می‌شود."""
    return value if value in ASPECTS else DEFAULT


def of_page(page) -> str:
    """نسبتِ تصویرِ صفحه؛ بی صفحه همان ۹:۱۶."""
    if page is None:
        return DEFAULT
    return clean(page.profile("visual").get("aspect_ratio"))


def keyframe_size(aspect: str, mode: str) -> tuple[int, int]:
    """اندازهٔ عکسِ نما در پیش‌نویس یا نهایی."""
    return _KEYFRAME[clean(aspect)][mode]


def video_size(aspect: str) -> tuple[int, int]:
    """اندازه‌ای که مدلِ ویدیو می‌سازد."""
    return _VIDEO[clean(aspect)]


def sheet_size(aspect: str) -> tuple[int, int]:
    """اندازهٔ برگهٔ طراحیِ قاب."""
    return _SHEET[clean(aspect)]


def render_size(aspect: str, height_9x16: int) -> tuple[int, int]:
    """اندازهٔ فیلمِ مونتاژشده. `height_9x16` همان «بلندیِ خروجی» تنظیمات است (بلندیِ قابِ عمودی)؛ ضلعِ کوتاهِ هر شکل برابرِ پهنای همان است."""
    long_side = height_9x16 // 2 * 2
    short = int(long_side * 9 / 16) // 2 * 2
    return {"9:16": (short, long_side), "1:1": (short, short), "16:9": (long_side, short)}[clean(aspect)]


def frame_words(aspect: str) -> str:
    """واژهٔ شکلِ قاب برای دستورِ ساختِ عکس و ویدیو (انگلیسی، چون مدل‌ها انگلیسی می‌خوانند)."""
    return _WORDS[clean(aspect)]
