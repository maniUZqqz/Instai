"""بلندیِ یکسان برای همهٔ جمله‌های یک فیلم: هر جمله بعد از گفته شدن به `TARGET` می‌رسد، پیش از آن‌که لحن رویش بنشیند.

چرا: صداهای آماده یک اندازه بلند نیستند. اندازه‌گیری روی سیستمِ پردازش (۱۴۰۵/۱۰/۰۸): «نسیم» حدودِ ۲۲- دسی‌بل و «مانا» حدودِ ۲۷-؛ در گفت‌وگو یکی داد می‌زد و دیگری زمزمه می‌کرد.
میکسِ پایانی فقط بلندیِ کلِ فیلم را می‌سنجد، نه فاصلهٔ دو گوینده را. همان کارِ NMarketing (`services/audio/loudness.py`، هدفِ ۱۸- LUFS).

فقط یک ضریبِ ثابت است: چیزی فشرده نمی‌شود و قله از `PEAK` بالاتر نمی‌رود. زمزمه و فریاد بعد از این، با لحنِ خودش (`render/prosody.py`) ساخته می‌شود و می‌ماند.
نبودِ ffmpeg یا فایلِ ناخوانا ⇐ صدا همان‌طور می‌ماند. فراخوان: `speak.speak_line`.

One loudness for every spoken line of a film: a plain gain after the line was spoken and before its tone is applied. Nothing is compressed.
"""
from __future__ import annotations

import wave
from pathlib import Path

TARGET = -18.0      # LUFS
PEAK = -1.5         # dBTP: بالاتر از این در AAC بریده می‌شود
LEAST = 0.7         # کمتر از این را گوش نمی‌فهمد
MOST = 18.0         # جملهٔ تقریباً ساکت بلند نمی‌شود تا نویزش بیرون نزند


def gain_for(lufs: float | None, peak: float | None) -> float:
    """چند دسی‌بل باید عوض شود تا جمله به `TARGET` برسد و قله‌اش زیرِ `PEAK` بماند؛ صفر یعنی دست نزن."""
    if lufs is None:
        return 0.0
    gain = min(TARGET - lufs, MOST)
    if peak is not None:
        gain = min(gain, PEAK - peak)
    return 0.0 if abs(gain) < LEAST else round(gain, 2)


def even(path) -> float:
    """بلندیِ یک WAVِ ۱۶بیتی را در جا یکسان می‌کند. خروجی: دسی‌بلی که عوض شد (صفر: عوض نشد). هرگز خطا نمی‌دهد."""
    from instai.render import loudness

    try:
        seen = loudness.measure(path) or {}
        gain = gain_for(seen.get("lufs"), seen.get("tp"))
        if not gain:
            return 0.0
        import numpy as np

        with wave.open(str(path), "rb") as w:
            shape, data = w.getparams(), w.readframes(w.getnframes())
        if shape.sampwidth != 2:
            return 0.0
        louder = np.frombuffer(data, dtype="<i2").astype("float32") * 10 ** (gain / 20)
        tmp = Path(path).with_suffix(".even.wav")
        with wave.open(str(tmp), "wb") as w:
            w.setparams(shape)
            w.writeframes(np.clip(np.rint(louder), -32768, 32767).astype("<i2").tobytes())
        tmp.replace(path)
        return gain
    except Exception:  # noqa: BLE001 - گفتار هرگز برای این نمی‌ایستد
        return 0.0
