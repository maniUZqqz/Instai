"""عکسی که فقط «دیدن» می‌خواهد کوچک می‌رود: پرسش از مدلِ بینایی دربارهٔ چند قابِ فیلم.

چرا (۱۴۰۵/۱۰/۱۰): وارسیِ هر کلیپ پنج قابِ PNG (۲٫۸ مگابایت) به سیستمِ پردازش می‌فرستاد؛ روی خطِ ۵ تا ۱۵ کیلوبایتی ده دقیقه طول می‌کشید و مدل همان عکس را
خودش به ۸۹۶×۸۹۶ نقطه کوچک می‌کرد. حالا همان پنج قاب حدودِ ۳۰۰ کیلوبایت است.
که صدا می‌زند: NM ``services/ai/ollama_remote.py::_materialize_images``؛ InstAI ``instai/providers/remote_text.py::_pack``. مدلی که روی خودِ همان رایانه است چیزی
از راهِ اینترنت نمی‌گیرد و عکسِ اصل را می‌بیند. عکس‌هایی که در خروجی می‌نشینند از این راه نمی‌روند (آن‌ها: ``packing.py``).
این فایل در NM (``backend/services/ai/glance.py``) و InstAI (``instai/providers/glance.py``) بایت‌به‌بایت یکی است.

A picture that is only looked at by a vision model travels small. One file, the same in NM and InstAI."""
from __future__ import annotations

import io

SIDE = {"gemma": 1024}      # بلندترین ضلع برای هر خانوادهٔ مدل (Gemma 3 هر عکسی را به ۸۹۶ می‌رساند)
SIDE_ELSE = 1600            # مدل‌هایی که ریزنوشته را هم می‌خوانند (Qwen-VL)
QUALITY = 88
WORTH = 0.7                 # فقط اگر دستِ‌کم ۳۰٪ سبک‌تر شد
MAX_PIXELS = 60_000_000


def small(raw: bytes, model: str = "") -> bytes:
    """نسخهٔ سبکِ همان عکس برای مدلِ بینایی. ورودی: بایت‌های عکس و نامِ مدل؛ خروجی: JPEG ِ کوچک، یا همان بایت‌ها (عکس نیست، متحرک است، یا سبک‌تر نشد)."""
    side = next((n for k, n in SIDE.items() if k in (model or "").lower()), SIDE_ELSE)
    try:
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(raw)) as im:
            if getattr(im, "n_frames", 1) > 1 or im.width * im.height > MAX_PIXELS:
                return raw
            im = ImageOps.exif_transpose(im)
            if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:              # کالای بی‌زمینه روی سفید، نه سیاه
                im = im.convert("RGBA")
                im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im)
            im = im.convert("RGB")
            im.thumbnail((side, side), Image.LANCZOS)
            out = io.BytesIO()
            im.save(out, "JPEG", quality=QUALITY, optimize=True)
    except Exception:  # noqa: BLE001 - باز نشد ⇒ همان که بود می‌رود
        return raw
    return out.getvalue() if out.tell() < WORTH * len(raw) else raw
