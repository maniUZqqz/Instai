"""واضح‌سازیِ ویدیوی ساخته‌شده پیش از مونتاژ: نویزِ ریز و لکهٔ گرادیان می‌رود، حرکت نرم‌تر می‌شود، تصویر با lanczos بزرگ و لبه‌ها تیزتر می‌شود.

چرا: Wan تصویرِ ۴۸۰×۸۳۲ با ۱۶ فریم می‌سازد و فیلمِ نهایی ۱۰۸۰×۱۹۲۰ با ۳۰ فریم است؛ تا نسخهٔ ۰٫۳۶ فقط بزرگ می‌شد و کنارِ عکس‌های تیز، نرم و لرزان دیده می‌شد.
همان زنجیرهٔ `backend/services/video/enhance.py` ِ NMarketing است (آنجا روی همین سرور سنجیده شد)؛ اصلاحِ یکی ⇒ دیگری هم.

`chain(info, w, h, fps, smooth)` رشتهٔ فیلتر را می‌دهد، یا "" وقتی کلیپ از پیش به اندازهٔ خروجی است (موشن‌گرافیکِ Remotion، ویدیوی خودِ کاربر).
`smooth=False` برای سبک‌هایی که عمداً کم‌فریم‌اند (استاپ‌موشن، انیمهٔ ۱۲ فریمی): نرم کردنِ حرکت آن سبک را خراب می‌کند.

Finishing pass for generated clips: light denoise, deband, motion-compensated interpolation to the output rate, lanczos upscale, contrast-adaptive
sharpening. An empty chain means the clip is already at the output size. `smooth=False` keeps the frame feel of limited-animation styles.
"""
from __future__ import annotations

#: عوض شدنِ زنجیره ⇒ این شماره هم عوض شود تا کلیپ‌های ذخیره‌شده دوباره ساخته شوند
VERSION = "e1"
DENOISE = "hqdn3d=1.5:1.5:4:4"
DEBAND = "deband=1thr=0.015:2thr=0.015:3thr=0.015:range=16:blur=1"
SHARPEN = "cas=strength=0.45"
#: کلیپی که کوتاه‌ترین ضلعش از این سهمِ خروجی بزرگ‌تر باشد بزرگ‌نمایی‌اش ناچیز است و دست نمی‌خورد
BIG_ENOUGH = 0.9
#: minterpolate یک فریم زودتر تمام می‌شود؛ دو فریمِ آخر پیش از آن تکرار می‌شود
SMOOTH = "tpad=stop_mode=clone:stop=2,minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1:scd=fdiff"


def chain(info: dict, width: int, height: int, fps: int, *, smooth: bool = True) -> str:
    """زنجیرهٔ واضح‌سازی برای کلیپی با مشخصاتِ `info` (خروجیِ `ffmpeg.probe`) و خروجیِ `width`×`height` با `fps`؛ لازم نیست ⇒ "".

    The filter chain for one clip, or "" when it is already about as big as the output."""
    w, h = int(info.get("width") or 0), int(info.get("height") or 0)
    if not w or not h or min(w, h) >= BIG_ENOUGH * min(width, height):
        return ""
    steps = [DENOISE, DEBAND]
    if smooth and 0 < float(info.get("fps") or 0) < fps * 0.95:
        steps.append(SMOOTH.format(fps=fps))
    steps += [f"scale={width}:{height}:force_original_aspect_ratio=increase:force_divisible_by=2:flags=lanczos", f"crop={width}:{height}", SHARPEN]
    return ",".join(steps)
