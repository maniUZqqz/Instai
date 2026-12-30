"""شنیدنِ یک ضبط، تکه به تکه: ضبط سرِ مکث‌ها بریده می‌شود و هر تکه جدا به مدلِ گفتار می‌رسد؛ زمان‌ها همان زمان‌های ضبط می‌مانند.

چرا (۱۴۰۵/۱۰/۰۸): مدل ضبط را در پنجره‌های ۳۰ ثانیه‌ای می‌شنود و وقتی یک نفر آرام و نفرِ بعد بلند حرف می‌زند، جملهٔ آرام را بی‌صدا رد می‌کند؛ همان جمله تنها که باشد درست شنیده
می‌شود. سنجیده روی ۲۰ جملهٔ واقعی (۵ دقیقه، بلندیِ صداها تا ۲۵ دسی‌بل متفاوت)؛ عددها در README ِ صدا نوشته شده است.
چطور: `level` بلندیِ ضبط را یکدست می‌کند (فقط برای شنیدن؛ خودِ ضبط عوض نمی‌شود)، `cut` جاهای حرف را پیدا می‌کند و تا ۲۵ ثانیه کنارِ هم می‌گذارد، `listen` هر تکه را جدا می‌شنود.
که صدا می‌زند: کارگرهای شنیدن (`asr_worker.py`) که در محیطِ faster-whisper اجرا می‌شوند. این فایل در NM و InstAI بایت‌به‌بایت یکی است: اول در NM عوض کنید.

Hears a recording piece by piece (cut at the pauses, one piece per call), because the recogniser silently skips a quiet sentence that stands next to a louder one.
"""
RATE = 16000
PAUSE = 0.9          # مکثی که دو تکه را از هم جدا می‌کند (ثانیه)
LONGEST = 25.0       # بلندترین تکه؛ پنجرهٔ مدل ۳۰ ثانیه است
EDGE = 0.25          # کمی بیشتر از دو سرِ تکه، تا حرفِ اول و آخر بریده نشود
LOUD = 0.12          # بلندیِ هدف (ریشهٔ میانگینِ مربع)
MOST = 60.0          # بیشترین بزرگ‌نمایی (حدودِ ۳۵ دسی‌بل)


def level(audio):
    """همان صدا با بلندیِ یکدست: هر نیم‌ثانیه به اندازهٔ بلندترین جای سه ثانیهٔ دوروبرش بزرگ می‌شود، پس مکث‌های کوتاه بلند نمی‌شوند. ورودی و خروجی: آرایهٔ float32."""
    import numpy as np
    step = RATE // 2
    n = max(1, -(-len(audio) // step))
    padded = np.zeros(n * step, dtype=np.float32)
    padded[:len(audio)] = audio
    # صدک بالای توانِ پنجره‌های ۵۰ میلی‌ثانیه‌ای: حرف را می‌بیند، نه یک تقهٔ کوتاه را
    power = np.sqrt((padded.reshape(n * 10, step // 10) ** 2).mean(1)).reshape(n, 10)
    near = np.stack([np.roll(np.pad(np.percentile(power, 80, axis=1), 3), k) for k in range(-3, 4)]).max(0)[3:-3]
    gain = np.clip(LOUD / np.maximum(near, 1e-6), 1.0, MOST)
    at = np.arange(n) * step + step / 2
    out = padded * np.interp(np.arange(n * step), at, gain).astype(np.float32)
    return np.clip(out[:len(audio)], -0.98, 0.98)


def join(spans, pause=PAUSE, longest=LONGEST):
    """جاهای حرف را به تکه تبدیل می‌کند: نزدیک‌ها یکی می‌شوند تا جمله معنای خودش را داشته باشد، ولی نه بلندتر از `longest`. ورودی: [(شروع، پایان)] به ثانیه؛ خروجی: همان."""
    out = []
    for start, end in spans:
        if out and start - out[-1][1] < pause and end - out[-1][0] <= longest:
            out[-1] = (out[-1][0], max(end, out[-1][1]))
        else:
            out.append((start, end))
    return out


def cut(audio):
    """جاهای حرف در صدای یکدست‌شده (ثانیه)."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    options = VadOptions(min_silence_duration_ms=300, speech_pad_ms=250, max_speech_duration_s=LONGEST)
    for name, value in (("onset", 0.35), ("threshold", 0.35)):          # نامِ این تنظیم در نسخه‌های faster-whisper فرق می‌کند
        if hasattr(options, name):
            setattr(options, name, value)
    return join([(c["start"] / RATE, c["end"] / RATE) for c in get_speech_timestamps(audio, options)])


def listen(model, path, language=None, words=True, **more):
    """ضبطِ `path` را می‌شنود. خروجی: (جمله‌ها [{start, end, text, avg_logprob, words}]، زبان، احتمالِ زبان، طول به ثانیه).

    `more` همان تنظیم‌های `transcribe` است (مثلِ hotwords). زبان که داده نشود، از تکهٔ اول شناخته می‌شود و برای بقیه می‌ماند."""
    from faster_whisper.audio import decode_audio
    audio = level(decode_audio(path, sampling_rate=RATE))
    total, rows, sure = len(audio) / RATE, [], 0.0
    for start, end in cut(audio):
        a = max(0.0, start - EDGE)
        piece = audio[int(a * RATE):int(min(total, end + EDGE) * RATE)]
        segments, info = model.transcribe(piece, language=language or None, beam_size=5, vad_filter=False, condition_on_previous_text=False, word_timestamps=words, **more)
        for s in segments:
            row = {"start": round(a + s.start, 3), "end": round(min(total, a + s.end), 3), "text": s.text.strip(), "avg_logprob": round(s.avg_logprob, 3)}
            if not row["text"]:
                continue
            if s.words:
                row["words"] = [{"word": w.word, "start": round(a + w.start, 3), "end": round(min(total, a + w.end), 3), "probability": round(w.probability, 3)} for w in s.words]
            rows.append(row)
        if not language:
            language = info.language
        sure = sure or info.language_probability
    return rows, language or "", round(sure, 3), round(total, 2)
