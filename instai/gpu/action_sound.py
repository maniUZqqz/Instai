"""صدای نبردِ انیمه، فقط با ریاضی (بی هیچ فایلِ آماده و بی مجوزِ کسی): ضربه، باد، غرش، برق، ریزشِ سنگ، طبل و یک زمینهٔ آرام.

همتای صوتیِ ``action_engine.py``: زمان‌ها از همان ضرب‌ها می‌آید، پس صدا درست سرِ قابِ خودش می‌نشیند. ``write(ضرب‌ها، فایل)`` یک WAV ِ استریوی ۴۸ کیلوهرتز می‌نویسد.
قاعده: پیش از ضربه همه‌چیز یک‌باره ساکت می‌شود؛ همین سکوت ضربه را بزرگ می‌کند."""
from __future__ import annotations

import wave

import numpy as np

SR = 48000
_RNG = np.random.default_rng(7)


# ------------------------------------------------------------------ ابزار
def norm(x: np.ndarray) -> np.ndarray:
    """بلندیِ یک."""
    return x / (np.abs(x).max() + 1e-9)


def clock(d: float) -> np.ndarray:
    """زمان‌های یک صدای d ثانیه‌ای."""
    return np.arange(int(d * SR)) / SR


def noise(d: float) -> np.ndarray:
    """نویزِ سفید."""
    return _RNG.standard_normal(int(d * SR))


def band(x: np.ndarray, lo: float, hi: float, soft: float = 0.35) -> np.ndarray:
    """صافیِ نرمِ بسامدی (هرتز)."""
    f = np.fft.rfftfreq(len(x), 1 / SR) + 1e-6
    return np.fft.irfft(np.fft.rfft(x) / (1 + (lo / f) ** (2 / soft)) / (1 + (f / hi) ** (2 / soft)), len(x))


def sweep(x: np.ndarray, f0: float, f1: float, q: float = 1.7, blocks: int = 48) -> np.ndarray:
    """صافیِ گذرنده که مرکزش در طولِ صدا از f0 به f1 می‌رود (بلوک‌های روی‌هم)."""
    n = max(1024, len(x) // blocks); win, out, pad = np.hanning(2 * n), np.zeros(len(x)), np.concatenate([np.zeros(n), x, np.zeros(2 * n)])
    for i in range(0, len(x) + n, n):
        part = pad[i:i + 2 * n]
        if len(part) < 2 * n:
            break
        c = f0 * (f1 / f0) ** min(1, i / len(x)); y = band(part * win, c / q, c * q); a, b = max(0, i - n), min(len(x), i + n)
        out[a:b] += y[a - (i - n): b - (i - n)]
    return out


class Mixer:
    """میزِ صدا: افکت، موسیقی و طنین، سه گذرگاهِ جدا."""

    def __init__(self, seconds: float):
        """ورودی: درازای کل به ثانیه."""
        self.n = int(seconds * SR); self.bus = {k: np.zeros((self.n, 2)) for k in ("sfx", "mus", "wet")}

    def put(self, x: np.ndarray, at: float, gain: float = 1.0, pan=0.0, bus: str = "sfx", wet: float = 0.0) -> None:
        """صدا را در لحظهٔ `at` می‌گذارد. `pan` از −۱ (چپ) تا ۱ (راست) یا جفتِ (آغاز، پایان)؛ `wet` سهمِ طنین."""
        i = int(at * SR); j = max(0, -i); i = max(0, i); n = min(len(x) - j, self.n - i)
        if n <= 0:
            return
        a, b = (pan, pan) if np.isscalar(pan) else pan; p = (np.linspace(a, b, len(x))[j:j + n] + 1) * np.pi / 4
        st = np.stack([x[j:j + n] * np.cos(p), x[j:j + n] * np.sin(p)], 1) * gain * 1.3; self.bus[bus][i:i + n] += st
        if wet:
            self.bus["wet"][i:i + n] += st * wet


# ------------------------------------------------------------------ صداها
def boom(d: float = 1.6, f0: float = 120, f1: float = 34, click: float = 0.5) -> np.ndarray:
    """ضربهٔ بم که فرکانسش می‌افتد."""
    t = clock(d); x = np.tanh(2.2 * np.sin(2 * np.pi * np.cumsum(f1 + (f0 - f1) * np.exp(-t * 14)) / SR) * np.exp(-t * 4.8 / d))
    return norm(x + 0.5 * norm(band(noise(d), 60, 900) * np.exp(-t * 9)) + click * norm(band(noise(d), 1500, 9000) * np.exp(-t * 70)))


def drum(pitch: float = 1.0) -> np.ndarray:
    """طبلِ بزرگ."""
    t = clock(0.7); x = np.sin(2 * np.pi * np.cumsum(62 * pitch + 70 * np.exp(-t * 30)) / SR) * np.exp(-t * 7)
    return norm(np.tanh(1.8 * x) + 0.35 * norm(band(noise(0.7), 150, 1800)) * np.exp(-t * 28))


def whoosh(d: float, f0: float, f1: float, peak: float = 0.5) -> np.ndarray:
    """هوای شکافته؛ `peak` جای اوج (۰ تا ۱)."""
    x = noise(d); t = np.linspace(0, 1, len(x)); return norm(sweep(x, f0, f1) * np.where(t < peak, (t / peak) ** 2.2, ((1 - t) / (1 - peak)) ** 1.6))


def crackle(d: float, rate: float, seed: int = 0, rising: bool = False) -> np.ndarray:
    """جرقهٔ برق: `rate` ترق در ثانیه؛ `rising` ⇐ رو به آخر بیشتر."""
    r = np.random.default_rng(seed); x = np.zeros(int(d * SR))
    for _ in range(int(rate * d)):
        i = int(r.uniform(0, 1) ** (0.5 if rising else 1) * (len(x) - 1)); m = min(int(r.uniform(0.002, 0.028) * SR), len(x) - i)
        x[i:i + m] += r.standard_normal(m) * np.exp(-np.arange(m) / m * 4) * r.uniform(0.2, 1)
    hum = np.sign(np.sin(2 * np.pi * 100 * np.arange(len(x)) / SR)) * band(np.abs(r.standard_normal(len(x))), 3, 30)
    return norm(band(x, 900, 11000) + 0.12 * norm(band(hum, 150, 2500)))


def roar(d: float = 1.5) -> np.ndarray:
    """غرشِ هیولا: صدای بمِ لرزان با سه تشدیدِ گلو."""
    t = clock(d); f = 58 + 22 * np.sin(np.pi * t / d) + 5 * band(noise(d), 2, 14); ph = 2 * np.pi * np.cumsum(f + 9 * np.sin(2 * np.pi * 27 * t)) / SR
    x = sum(np.sin(k * ph + k * k) / k ** 0.75 for k in range(1, 36)) * (1 + 0.8 * np.sin(2 * np.pi * 31 * t)) + 2.1 * band(noise(d), 200, 2600)
    y = band(x, 90, 260) + 0.95 * band(x, 480, 780) + 0.55 * band(x, 1050, 1500) + 0.22 * band(x, 2300, 3300)
    return norm(np.tanh(2.4 * norm(y)) * np.minimum(1, t / 0.09) * np.minimum(1, (d - t) / (0.36 * d)))


def glint(d: float = 1.4) -> np.ndarray:
    """برقِ نگاه: زنگِ فلزیِ زیر."""
    t = clock(d); x = sum(np.sin(2 * np.pi * f * t * (1 + 0.002 * np.sin(9 * t)) + i) * np.exp(-t * (3 + i * 0.9)) for i, f in enumerate((2093, 3137, 4710, 6290, 7920, 9410)))
    return norm(x * np.minimum(1, t / 0.004) + 0.4 * norm(band(noise(d), 5000, 14000)) * np.exp(-t * 22))


def pad(f: float, d: float, bright: float = 900, rise: float = 0.4, fall: float = 0.6) -> np.ndarray:
    """نتِ کشیدهٔ سازهای زهی."""
    t = clock(d); x = sum(((f * (1 + 0.004 * k) * t + 0.13 * k) % 1) * 2 - 1 for k in (-2, -1, 0, 1, 2)); rise, fall = min(rise, d / 3), min(fall, d / 2)
    return norm(band(x, 35, bright)) * np.minimum(1, t / max(rise, 1e-3)) * np.minimum(1, (d - t) / max(fall, 1e-3))


def rubble(d: float = 1.6) -> np.ndarray:
    """ریختنِ سنگ و خرده‌ریز."""
    x = np.zeros(int(d * SR))
    for _ in range(70):
        i = int(_RNG.uniform(0, 1) ** 1.7 * (len(x) - 4000)); m = min(int(_RNG.uniform(0.01, 0.06) * SR), len(x) - i)
        x[i:i + m] += (np.sin(2 * np.pi * _RNG.uniform(180, 1500) * np.arange(m) / SR) * 0.6 + _RNG.standard_normal(m) * 0.5) * np.exp(-np.arange(m) / m * 5) * _RNG.uniform(0.15, 1) * (1 - i / len(x))
    return norm(band(x, 140, 5200))


def chime(f: float) -> np.ndarray:
    """یک نتِ پیانووارِ آرام."""
    t = clock(2.6); return sum(np.sin(2 * np.pi * f * h * t) / h ** 1.8 for h in (1, 2, 3, 4)) * np.exp(-t * 1.9) * np.minimum(1, t / 0.004)


# ------------------------------------------------------------------ هر ضرب صدای خودش
def _stare(m: Mixer, a: float, d: float, stop: float) -> None:
    """ضربانِ قلب و برقِ نگاه."""
    for x in (0.07, 0.42):
        m.put(boom(0.5, 70, 42, 0.05), a + x * d, 0.55); m.put(boom(0.45, 60, 38, 0.02), a + x * d + 0.17, 0.38)
    m.put(glint(), a + d * 0.70 - 0.03, 0.30, 0.1, wet=0.6); m.put(crackle(0.35, 60, 3), a + d * 0.70 - 0.07, 0.32, (-0.6, 0.6))


def _face_off(m: Mixer, a: float, d: float, stop: float) -> None:
    """کوبهٔ پدیدار شدن و غرشِ حریف."""
    m.put(boom(1.4, 90, 32, 0.4), a, 0.75, wet=0.3); m.put(roar(max(0.8, d * 0.88)), a + d * 0.13, 0.62, 0.15, wet=0.7); m.put(boom(0.8, 60, 30, 0.1), a + d * 0.36, 0.55)


def _charge(m: Mixer, a: float, d: float, stop: float) -> None:
    """برق و زوزه‌ای که بالا می‌رود؛ زه‌ها و طبلی که تندتر می‌شود."""
    c = crackle(d, 85, 5, True); m.put(c * np.linspace(0.25, 1, len(c)), a, 0.42, (-0.5, 0.5)); m.put(whoosh(d + 0.05, 180, 5200, 0.97), a, 0.48)
    t = clock(d); ph = 2 * np.pi * np.cumsum(70 * 2 ** (t / d * 2.2)) / SR; m.put(norm((np.sin(ph) + 0.4 * np.sin(2 * ph)) * (t / d) ** 1.5) * np.minimum(1, (d - t) / 0.05), a, 0.22)


def _dash(m: Mixer, a: float, d: float, stop: float) -> None:
    """جهش و گذشتن از کنارِ گوش."""
    m.put(boom(0.9, 150, 40, 0.8), a, 0.8); m.put(whoosh(d * 0.92, 5200, 320, 0.22), a, 0.95, (-0.9, 0.9), wet=0.25); m.put(whoosh(d * 0.6, 700, 4200, 0.75), a + d * 0.52, 0.55, (0.2, 0.9))


def _strike(m: Mixer, a: float, d: float, stop: float) -> None:
    """مشتی که نزدیک می‌شود."""
    m.put(whoosh(d + 0.02, 260, 7200, 0.93), a, 0.95); m.put(crackle(d, 110, 9, True), a, 0.42, (0.5, -0.5))


def _flash(m: Mixer, a: float, d: float, stop: float) -> None:
    """سکوت؛ فقط یک زنگِ نازک در گوش."""
    t = clock(0.55); m.put(np.sin(2 * np.pi * 3520 * t) * np.exp(-t * 4) * np.minimum(1, t / 0.005), a, 0.05)


def _impact(m: Mixer, a: float, d: float, stop: float) -> None:
    """برخورد، درنگ، انفجار، پرتاب و ریزشِ سنگ؛ آکوردِ «رِ مینور»."""
    b = a + stop; m.put(boom(0.5, 210, 60, 1.0), a, 0.75); m.put(crackle(0.32, 150, 12), a, 0.4); m.put(boom(2.6, 190, 27, 1.0), b, 1.25, wet=0.55)
    m.put(norm(band(noise(1.8), 50, 1700) * np.exp(-clock(1.8) * 3.0)), b, 0.62, wet=0.5); m.put(whoosh(0.8, 2600, 160, 0.08), b, 0.7, (0.0, 0.9)); m.put(rubble(2.2), b + 0.12, 0.42, (0.3, -0.2), wet=0.3)
    m.put(crackle(0.7, 90, 21), b, 0.34, (-0.7, 0.7)); r = roar(0.9)[::-1]; m.put(r * np.linspace(1, 0.1, len(r)), b + 0.05, 0.30, (0.2, 0.9), wet=0.8)
    for f, g in ((36.71, 0.6), (73.42, 0.45), (110.0, 0.3), (174.61, 0.2), (220.0, 0.16)):
        m.put(pad(f, 1.9, 1100, 0.01, 1.7), b, g * 0.8, bus="mus", wet=0.4)


def _after(m: Mixer, a: float, d: float, stop: float) -> None:
    """جرقه‌های آخر، نشستنِ خاک و چهار نتِ آرام."""
    m.put(crackle(0.9, 16, 31), a + 0.1, 0.16, 0.1); m.put(rubble(1.4), a + 0.3, 0.12, -0.3, wet=0.5)
    for i, f in enumerate((293.66, 349.23, 440.0, 587.33)):
        m.put(chime(f), a + d * (0.13 + 0.12 * i), 0.12, -0.3 + 0.2 * i, bus="mus", wet=1.0)
    for f, g in ((73.42, 0.3), (110.0, 0.2), (146.83, 0.16)):
        m.put(pad(f, d + 0.4, 520, 0.9, 1.2), a, g * 0.7, bus="mus")


VOICES = {"stare": _stare, "face_off": _face_off, "charge": _charge, "dash": _dash, "strike": _strike, "flash": _flash, "impact": _impact, "after": _after}


def _score(m: Mixer, at: dict[str, tuple[float, float]]) -> None:
    """موسیقیِ زیرِ همه: زمینهٔ بم تا جمع شدنِ نیرو، بعد زه و طبلی که تندتر می‌شود تا لحظهٔ سکوت."""
    calm = next((at[n][0] for n in ("charge", "dash", "strike") if n in at), 0.0); stop = next((at[n][0] for n in ("flash", "impact") if n in at), calm)
    if calm > 0.5:
        for f, g in ((36.71, 0.5), (73.42, 0.35), (110.0, 0.2)):
            m.put(pad(f, calm + 0.3, 320, 1.2, 0.3), 0, g * 0.75, bus="mus")
    if stop - calm < 0.4:
        return
    for f, g in ((73.42, 0.4), (110.0, 0.25), (146.83, 0.22), (174.61, 0.18)):
        x = pad(f, stop - calm, 1500, 0.5, 0.02); m.put(x * np.linspace(0.45, 1, len(x)), calm, g, bus="mus", wet=0.2)
    gap, x, k = 0.40, calm, 0
    while x < stop - 0.03:
        m.put(drum(1 if k % 4 else 0.85), x, 0.42 + 0.28 * (x - calm) / (stop - calm), -0.35 if k % 2 else 0.35, bus="mus", wet=0.2)
        x += gap; gap = max(0.10, gap * 0.86); k += 1


def write(beats: list[tuple[str, float]], path: str, *, stop: float = 0.30, tail: float = 0.0) -> float:
    """صدای همهٔ ضرب‌ها ⇐ WAV؛ `stop` درنگِ داخلِ ضربِ impact، `tail` ثانیهٔ اضافه برای طنین. خروجی: درازای فایل به ثانیه."""
    global _RNG
    _RNG = np.random.default_rng(7)
    at, a = {}, 0.0
    for name, d in beats:
        at.setdefault(name, (a, d)); a += d
    m = Mixer(a + tail); ts = np.arange(m.n) / SR
    wind = norm(band(noise(a + tail), 120, 700) * (1 + 0.5 * norm(band(noise(a + tail), 0.1, 0.8)))); m.put(wind * np.where(ts > at["after"][0], 0.17, 0.10) if "after" in at else wind * 0.10, 0, 1, (-0.3, 0.4))
    t0 = 0.0
    for name, d in beats:
        if name in VOICES:
            VOICES[name](m, t0, d, stop)
        t0 += d
    _score(m, at)
    t = clock(2.2); size = len(t) + m.n; wet = []
    for ch, seed in enumerate((1, 2)):
        ir = norm(band(np.random.default_rng(seed).standard_normal(len(t)), 150, 4500)) * np.exp(-t * 3.1); wet.append(np.fft.irfft(np.fft.rfft(m.bus["wet"][:, ch], size) * np.fft.rfft(ir, size), size)[:m.n])
    x = m.bus["sfx"] + 0.75 * m.bus["mus"] + 0.42 * np.stack(wet, 1) / (np.abs(np.stack(wet, 1)).max() + 1e-9); hush = np.ones(m.n)
    if "flash" in at:
        s0, d = at["flash"]; hush[(ts > s0 + 0.01) & (ts < s0 + d - 0.005)] = 0.10; hush = np.convolve(hush, np.ones(300) / 300, "same")
    x = np.tanh(x * hush[:, None] * 0.95); f = min(int(0.5 * SR), m.n // 4); x[-f:] *= np.linspace(1, 0, f)[:, None]; x = x / (np.abs(x).max() + 1e-9) * 0.94
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((x * 32767).astype("<i2").tobytes())
    return m.n / SR
