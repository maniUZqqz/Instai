"""یک جای واحد برای اینکه هیچ خطایی انگلیسی و خام به کاربر نرسد: سطرِ اولِ فارسی که می‌گوید چه شد و حالا چه کنی؛ متنِ فنی زیرِ آن می‌ماند.

The one place that turns a stored error into what a person reads: a first line in Persian (what happened, what to do next) and the technical text below it
(the screens show the first line and keep the rest behind «technical details»; the English UI picks the technical line). The stored row is not changed."""
from __future__ import annotations

import re

_PERSIAN = re.compile("[؀-ۿ]")
RETRY = "«دوباره امتحان» را بزنید؛ اگر باز تکرار شد متنِ فنی را برای پشتیبانی بفرستید."
GENERIC = "این کار انجام نشد. " + RETRY
#: کدهایی که توضیحِ عمومیِ `ops/report.py` برایشان نیست یا دقیق نیست
BY_CODE = {
    "crash": "برنامه هنگامِ انجامِ این کار به خطا خورد. " + RETRY,
    "worker_failed": "سیستمِ پردازش نتوانست این کار را انجام بدهد. " + RETRY,
    "gpu_busy": "کارت گرافیک مدتِ زیادی سرگرمِ کارِ دیگری بود. کمی بعد «دوباره امتحان» را بزنید.",
    "lip_sync_failed": "هماهنگ کردنِ لب با صدا انجام نشد. " + RETRY,
    "remotion_render_failed": "ساختِ گرافیکِ متحرک انجام نشد. " + RETRY,
    "validation_error": "ورودیِ این کار کامل یا درست نبود. مقدارها را نگاه کنید و دوباره بسازید.",
}
#: روی سایتِ وصل‌شده راهِ چارهٔ این‌ها روی سیستمِ پردازش است، نه صفحه‌های همین سایت
ON_THE_PC = {"ollama_down", "comfy_down", "comfy_cpu", "out_of_memory", "no_model", "not_ready", "disk_full", "timeout"}


def friendly(text: str, code: str = "") -> str:
    """متنِ خطا با سطرِ اولِ فارسی. متنی که خودش فارسی شروع می‌شود دست نمی‌خورد."""
    text = str(text or "")
    if not text or _PERSIAN.search(text.split("\n", 1)[0]):
        return text
    return f"{headline(text, code)}\n{text}"


def headline(text: str, code: str = "") -> str:
    """جملهٔ فارسیِ یک خطا: اول کدِ خطا، بعد شناختنِ متن، وگرنه جملهٔ عمومی."""
    from instai.core import lightmode
    from instai.ops import report

    if code in BY_CODE:
        return BY_CODE[code]
    found = report.explain(text, code)
    if not found["known"]:
        return GENERIC
    if lightmode.is_connected() and found["code"] in ON_THE_PC:
        return f"{found['what_fa']} این را روی سیستمِ پردازش بررسی کنید و بعد «دوباره امتحان» را بزنید."
    return f"{found['what_fa']} {found['advice_fa']}"
