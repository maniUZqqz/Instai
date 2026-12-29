# -*- coding: utf-8 -*-
"""صدای مرد باید مرد بماند: زیر و بمیِ صدا را می‌سنجد و قدرتِ لایهٔ فارسیِ مدل را از روی صاحبِ صدا انتخاب می‌کند.

چرا (سنجشِ ۱۴۰۵/۱۰/۰۸ روی کارتِ RTX 3060): لایهٔ فارسیِ MOSS را با گوینده‌های زن آموزش داده‌اند. با قدرتِ کامل، پنج صدای مردِ ما (نمونه‌ها ۸۴ تا ۱۵۵ هرتز)
همگی ۱۹۵ تا ۲۶۰ هرتز درآمدند، یعنی زنانه؛ واژه‌ها درست بود، پس گوشِ برنامه (hear.py) نمی‌فهمید. با قدرتِ کمتر همان مدل صدای خودِ مرد را می‌دهد.

بخش‌ها:
    pitch(wav, sr)            زیر و بمیِ میانیِ گفتار به هرتز؛ ۰ یعنی گفتاری نیست (فقط numpy؛ حدودِ ۱۰ هزارمِ ثانیه برای هر جمله)
    strength_for(hz)          قدرتِ لایهٔ فارسی برای صدایی با این زیر و بمی
    sounds_male(ref, got)     آیا خروجیِ یک صدای مرد هنوز مردانه است؟
    keep_the_person(...)      «بساز، بسنج، اگر زنانه شد با قدرتِ کمتر دوباره بساز»؛ بهترین برداشت برمی‌گردد

فراخوان: moss_tts_server.MossTTS.run. همین فایل، بایت‌به‌بایت، در NM (processing/audio) و InstAI (instai/voice_servers) هست؛ هر دو را با هم عوض کنید.
"""

#: مرجعی با زیر و بمیِ کمتر از این صدای مرد است (زن‌ها در نمونه‌های ما ۲۱۵ تا ۳۰۰ هرتزند و مردها ۸۴ تا ۱۵۵)
MALE_HZ = 170.0
#: قدرتِ لایهٔ فارسی: ۱ = همان که سازنده داده. برای مرد کمتر، تا صدا مالِ خودش بماند
FULL, MALE = 1.0, 0.65
#: خروجیِ صدای مرد تا این اندازه زیرتر از مرجعش باشد هنوز طبیعی است (آدم در جملهٔ پرشور زیرتر حرف می‌زند)
MALE_RISE, MALE_TOP = 1.45, 178.0
#: اگر باز زنانه بود قدرت این‌قدر کم می‌شود، تا این کف (زیرِ آن واژه‌ها خراب می‌شوند)
STEP, FLOOR, TRIES = 0.15, 0.35, 3


def pitch(wav, sr):
    """زیر و بمیِ میانیِ بخش‌های صدادار (هرتز، ۶۰ تا ۴۰۰)؛ ۰ یعنی گفتاری پیدا نشد. ورودی: آرایهٔ نمونه‌ها و نرخِ نمونه."""
    import numpy as np

    x = np.asarray(wav, dtype=np.float64).reshape(-1)
    step = max(1, int(round(sr / 8000.0)))                    # حدودِ ۸ کیلوهرتز برای زیر و بمی بس است و پنج برابر تندتر
    x = x[:len(x) // step * step].reshape(-1, step).mean(1)
    sr = float(sr) / step
    size, hop = int(0.048 * sr), int(0.016 * sr)
    if len(x) < size * 2:
        return 0.0
    frames = x[np.arange(0, len(x) - size, hop)[:, None] + np.arange(size)]
    frames = frames - frames.mean(1, keepdims=True)
    power = (frames ** 2).mean(1)
    window = np.hanning(size)
    frames = frames[power > max(power.max() * 0.01, 1e-9)] * window
    if not len(frames):
        return 0.0
    same = np.fft.irfft(np.abs(np.fft.rfft(frames, 2 * size)) ** 2)[:, :size]
    fade = np.fft.irfft(np.abs(np.fft.rfft(window, 2 * size)) ** 2)[:size]
    same = same / (same[:, :1] + 1e-12) / np.maximum(fade / fade[0], 1e-3)
    low, high = int(sr / 400), min(size - 2, int(sr / 60))
    found = []
    for row in same:
        top = row[low:high].max()
        if top < 0.5:
            continue                                          # بی‌صدا (س، ش، نفس)
        for i in range(low + 1, high - 1):
            # نخستین قله‌ای که تقریباً هم‌قدِ بلندترین است: خودِ دوره، نه دو یا سه برابرش
            if row[i] >= 0.86 * top and row[i] >= row[i - 1] and row[i] >= row[i + 1]:
                found.append(sr / i)
                break
    return float(np.median(found)) if len(found) >= 5 else 0.0


def is_male(hz):
    """آیا صدایی با این زیر و بمی مردانه است؟ ۰ (نامعلوم) ⇒ نه."""
    return 0 < hz < MALE_HZ


def strength_for(hz):
    """قدرتِ لایهٔ فارسی برای مرجعی با این زیر و بمی."""
    return MALE if is_male(hz) else FULL


def sounds_male(reference_hz, got_hz):
    """خروجیِ یک صدای مرد مردانه مانده است؟ مرجعِ زن یا سنجشِ ناموفق ⇒ True (چیزی برای رد کردن نیست)."""
    if not is_male(reference_hz) or not got_hz:
        return True
    return got_hz <= max(MALE_TOP, 0.0) and got_hz <= max(reference_hz * MALE_RISE, 150.0)


def keep_the_person(make, reference_hz, strength=None):
    """می‌سازد، می‌سنجد و اگر صدای مرد زنانه شده بود با قدرتِ کمتر دوباره می‌سازد.

    make(strength) ⇐ (wav، زیر و بمی). strength: قدرتِ خواسته‌شده یا None (خودکار).
    خروجی: (wav، {"pitch", "reference_pitch", "strength", "tries", "same_person"})؛ اگر هیچ‌کدام خوب نبود بم‌ترین می‌ماند و same_person = False."""
    s = float(strength) if strength not in (None, "") else strength_for(reference_hz)
    s = min(1.0, max(0.0, s))
    best = None
    for n in range(1, TRIES + 1):
        wav, hz = make(s)
        row = (wav, {"pitch": round(hz), "reference_pitch": round(reference_hz), "strength": round(s, 2), "tries": n, "same_person": sounds_male(reference_hz, hz)})
        if best is None or row[1]["same_person"] or (hz and hz < best[1]["pitch"]):
            best = row
        if row[1]["same_person"] or s - STEP < FLOOR - 1e-6:
            break
        s -= STEP
    best[1]["tries"] = n
    return best
