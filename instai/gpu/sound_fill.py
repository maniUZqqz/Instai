# -*- coding: utf-8 -*-
"""افکتِ صوتی را پیش از فرستادن می‌سنجد: آیا صدای پیوسته همهٔ مدت را پر کرده و بلندی‌اش درست است؟

چرا: برای «پاشیدنِ آب روی چمن» مدل یک شالاپِ کوتاه وسطِ شش ثانیه سکوت داد (۱۴۰۵/۱۰/۰۹) و برای «وزنه‌ها در باشگاه» صدا آن‌قدر آرام بود که زیرِ
گوینده گم می‌شد. هیچ‌کدام خطا نبود، پس کسی نمی‌فهمید. حالا:
  - صدایی که باید پیوسته باشد (آب، باران، باد، موتور، شلوغی…) اگر بیشترش سکوت بود با عددِ تصادفیِ دیگری دوباره ساخته می‌شود و پُرترین می‌ماند؛
  - بلندی یکدست می‌شود، بی آن‌که اوجِ صدا بشکند.

فقط کتابخانهٔ خودِ پایتون لازم است. این پرونده در NM (`processing/`) و InstAI (`instai/gpu/`) بایت‌به‌بایت یکی است؛ هر تغییر باید در هر دو برود.
Checks a finished sound effect (16-bit WAV): is a steady sound there all the time, and how loud is it."""
import array
import math
import os
import re
import shutil
import sys
import wave

STEP_S = 0.1             # هر چند ثانیه یک بار بلندی سنجیده می‌شود
QUIET_DB = 20.0          # این‌قدر آرام‌تر از بلندترین جاهای همان صدا = «سکوت»
FILLED = 0.7             # صدای پیوسته باید دستِ‌کم در این سهم از مدت شنیده شود
STEADY_DB, HIT_DB, PEAK_DB = -20.0, -14.0, -1.5      # بلندیِ هدفِ صدای پیوسته، ضربه، و اوجی که از آن رد نمی‌شود (dBFS)
MAX_GAIN_DB = 18.0       # آرام‌تر از این دیگر صدا نیست، خش است؛ بیشتر از این بلند نمی‌شود

#: صداهایی که خودشان پیوسته‌اند. در توضیحِ انگلیسی دنبالشان گشته می‌شود
STEADY = re.compile(r"\b(water|spray\w*|splash\w*|sprinkler|irrigation|rain|wind|blowing|waves?|sea|ocean|river|stream|fountain|waterfall|fire|crackling|traffic|crowd|applause|cheering|engine|motor|"
                    r"machines?|factory|sizzl\w*|frying|boiling|pouring|vacuum|pump|saw|drill|treadmill|train|airplane|birds?|chirping|forest|crickets|bazaar|restaurant|cafe|coffee shop|"
                    r"city|street|office|kitchen|ambien\w*|hum|hiss|buzz\w*|typing|fan|air conditioner|sewing machine|welding)\b", re.I)
#: و این‌ها یک بار اتفاق می‌افتند، حتی کنارِ واژه‌های بالا («water drop»، «car door closing»)
ONCE = re.compile(r"\b(drop|single|one|slam|click|closing|opening|knock\w*|doorbell|notification|impact|hit|explosion|breaking|falling|shutter|beep|ding|pop|whoosh|swoosh|footsteps?)\b", re.I)


def steady(prompt):
    """آیا این توضیح یک صدای پیوسته می‌خواهد؟ (شک ⇒ نه؛ آن‌وقت فقط بلندی درست می‌شود)."""
    return bool(STEADY.search(prompt or "")) and not ONCE.search(prompt or "")


def caption(prompt):
    """توضیح، با چیزی که مدل باید دربارهٔ مدت بداند. خروجی: متنی که به مدل داده می‌شود."""
    said = (prompt or "").strip().rstrip(".,")
    low = said.lower()
    if steady(said) and "continuous" not in low and "seamless" not in low:
        said += ", steady continuous sound from start to end"
    if "no music" not in low:
        said += ", no music, no speech"
    return said


def _read(path):
    """(پارامترهای WAV، نمونه‌ها) ؛ شانزده‌بیتی نبود یا خوانده نشد ⇒ (None, None)."""
    try:
        with wave.open(path, "rb") as w:
            if w.getsampwidth() != 2 or not w.getnframes():
                return None, None
            meta, data = w.getparams(), array.array("h", w.readframes(w.getnframes()))
    except (OSError, EOFError, wave.Error):
        return None, None
    if sys.byteorder == "big":
        data.byteswap()
    return meta, data


def _levels(meta, data):
    """بلندیِ هر ``STEP_S`` ثانیه به dBFS."""
    n = max(1, int(meta.framerate * STEP_S)) * meta.nchannels
    out = []
    for i in range(0, len(data) - n // 2, n):
        piece = data[i:i + n]
        out.append(10 * math.log10(max(1e-10, sum(x * x for x in piece) / len(piece) / 32768.0 ** 2)))
    return out


def _loud(levels):
    """بلندیِ بلندترین جا، میانگینِ سه سنجشِ پشتِ هم تا یک ترقهٔ تنها معیار نشود."""
    power = [10 ** (x / 10.0) for x in levels]
    return 10 * math.log10(max(sum(power[i:i + 3]) / len(power[i:i + 3]) for i in range(max(1, len(power) - 2)))) if power else -100.0


def filled(path):
    """چه سهمی از مدت صدا دارد (۰ تا ۱)؛ خوانده نشد ⇒ ۱ (دلیلی برای دوباره ساختن نیست)."""
    meta, data = _read(path)
    if meta is None:
        return 1.0
    levels = _levels(meta, data)
    top = _loud(levels)
    return sum(1 for x in levels if x > max(top - QUIET_DB, -60.0)) / float(len(levels) or 1)


def set_level(path, prompt=""):
    """بلندی را به هدف می‌رساند (سرِ جایش، روی همان فایل). خروجی: چند دسی‌بل عوض شد؛ ۰ = دست نخورد."""
    meta, data = _read(path)
    if meta is None:
        return 0.0
    peak = max(1, max(abs(x) for x in data))
    gain = (STEADY_DB if steady(prompt) else HIT_DB) - _loud(_levels(meta, data))
    gain = min(gain, MAX_GAIN_DB, PEAK_DB - 20 * math.log10(peak / 32768.0))
    if abs(gain) < 1.0:
        return 0.0
    k = 10 ** (gain / 20.0)
    out = array.array("h", (max(-32768, min(32767, int(round(x * k)))) for x in data))
    if sys.byteorder == "big":
        out.byteswap()
    tmp = path + ".level"
    with wave.open(tmp, "wb") as w:
        w.setparams(meta)
        w.writeframes(out.tobytes())
    os.replace(tmp, path)
    return round(gain, 1)


def best_take(make, path, prompt, seed=0, takes=3, note=None):
    """می‌سازد، می‌سنجد و در صورتِ خالی بودن دوباره می‌سازد. ورودی: make(seed) فایلِ ``path`` را می‌سازد؛ seed: عددِ اول؛ takes: سقفِ دفعات؛
    note(n, share) پیش از هر بارِ دوباره. خروجی: {"takes", "filled", "gain_db", "result"} و فایلِ آماده در ``path``."""
    best, kept, result, n = -1.0, path + ".best", None, 0
    try:
        for n in range(1, (takes if steady(prompt) else 1) + 1):
            made = make(seed + (n - 1) * 101)
            share = filled(path)
            if share > best:
                best, result = share, made
                shutil.copyfile(path, kept)
            if best >= FILLED:
                break
            if note and n < takes:
                note(n, share)
        shutil.copyfile(kept, path)
    finally:
        if os.path.exists(kept):
            os.remove(kept)
    return {"takes": n, "filled": round(best, 2), "gain_db": set_level(path, prompt), "result": result}
