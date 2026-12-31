"""عکسی که مدلِ بینایی فقط نگاهش می‌کند سبک به سیستمِ پردازش می‌رود (`providers/glance.py`)."""
import base64
import io

from PIL import Image

from instai.providers import glance, remote_text


def _png(size=(1080, 1920)):
    """عکسی با جزئیات، تا PNG اش مثلِ قابِ واقعی سنگین باشد."""
    out = io.BytesIO()
    Image.effect_noise((size[0] // 4, size[1] // 4), 60).resize(size).convert("RGB").save(out, "PNG")
    return out.getvalue()


def test_a_question_about_a_picture_travels_small(tmp_path):
    """قابِ فیلم برای Gemma تا ۱۰۲۴ نقطه؛ پیامِ بی عکس دست نمی‌خورد."""
    raw = _png()
    said, files = remote_text._pack([{"role": "user", "content": "a", "images": [base64.b64encode(raw).decode()]}, {"role": "user", "content": "b"}], tmp_path, "gemma3:12b")
    assert said[0]["images"] == ["image0.bin"] and "images" not in said[1]
    sent = files["image0.bin"].read_bytes()
    assert len(sent) < len(raw) // 4 and Image.open(io.BytesIO(sent)).size == (576, 1024)


def test_what_is_no_picture_goes_as_it_is():
    """بایتِ نامعلوم همان می‌ماند."""
    assert glance.small(b"not a picture", "gemma3") == b"not a picture"
