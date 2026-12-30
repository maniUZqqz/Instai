"""پس‌پردازشِ آهنگِ گفتار (پروزودی): سرعت، زیروبمیِ صدا، بلندی، تعادلِ زیروبم (EQ)، تراکمِ دینامیک و کشیدنِ مکث‌ها روی یک فایلِ wav. وقتی موتورِ صدا خودش حالتِ احساسی ندارد (یا فقط بخشی از آن را بومی انجام می‌دهد) این ماژول بقیه را انجام می‌دهد؛ یعنی «راهِ پشتیبان» برای همهٔ موتورها. فراخوان: `instai/voicetone/speak.py`؛ ورودی `plan` را `voicetone.plan` می‌سازد.

Prosody post-processing: speed, pitch, loudness, tone (EQ), dynamics and pause stretching on a wav file. It is the fallback that works with ANY speech engine: what an engine
cannot do natively is done here. Pure numpy for the pauses; ffmpeg (rubberband when the build has it, else asetrate + atempo) for the rest. Nothing is invented:
`process` returns exactly which changes it applied, and `analyze` measures a file (duration, level, pitch, silence) so a test or the QC report can check the effect.

plan keys (all optional; a missing key = no change):
  tempo        speed factor of the speech (1.0 = same; 1.1 = 10 % faster), 0.5 .. 2.0
  pitch_st     pitch shift in semitones, -8 .. +8 (the voice keeps its character: formants are preserved when rubberband is there)
  gain_db      loudness change in dB, -18 .. +10
  pause_scale  multiplier of the silences INSIDE the speech (0.5 .. 2.0); the head and tail are left alone
  bass_db / treble_db / presence_db   tone: +-dB at 200 Hz / 4.5 kHz / 3 kHz
  squeeze      dynamics compression amount 0 .. 1
  highpass_hz  cut below this frequency (a close, whispery sound), 0 = off
"""
from __future__ import annotations

import math
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

from instai.core import runtime
from instai.render import ffmpeg

LIMITS = {"tempo": (0.5, 2.0), "pitch_st": (-8.0, 8.0), "gain_db": (-18.0, 10.0), "pause_scale": (0.5, 2.0), "bass_db": (-10.0, 10.0),
          "treble_db": (-10.0, 10.0), "presence_db": (-10.0, 10.0), "squeeze": (0.0, 1.0), "highpass_hz": (0.0, 400.0)}
SILENCE_MIN_SEC = 0.16        # a quiet run shorter than this is a breath between syllables, not a pause
SILENCE_KEEP_SEC = 0.04       # kept untouched at both ends of a stretched pause so words never get clipped
_FILTER_CACHE: dict[str, frozenset[str] | None] = {}
# which plan keys each ffmpeg filter carries (to report exactly what a build without that filter could not do)
FILTER_KEYS = {"highpass": ("highpass_hz",), "rubberband": ("tempo", "pitch_st", "pitch_method"), "asetrate": ("tempo", "pitch_st", "pitch_method"),
               "aresample": ("tempo", "pitch_st", "pitch_method"), "atempo": ("tempo", "pitch_st", "pitch_method"), "bass": ("bass_db",),
               "treble": ("treble_db",), "equalizer": ("presence_db",), "acompressor": ("squeeze",), "volume": ("gain_db",), "alimiter": ()}
_PITCH_GROUP = ("rubberband", "asetrate", "aresample", "atempo")


def clamp_plan(plan: dict | None) -> dict:
    """`plan` را در بازه‌های مجاز می‌گذارد و کلیدهای ناشناخته را می‌اندازد (همیشه امن برای ffmpeg).

    Clamp a plan into the allowed ranges and drop unknown keys."""
    out: dict = {}
    for k, (lo, hi) in LIMITS.items():
        v = (plan or {}).get(k)
        if v is None:
            continue
        try:
            out[k] = max(lo, min(hi, float(v)))
        except (TypeError, ValueError):
            continue
    return out


def is_noop(plan: dict) -> bool:
    """True اگر هیچ تغییرِ شنیدنی در برنامه نیست (همهٔ مقدارها خنثی‌اند).

    True when the plan changes nothing audible."""
    neutral = {"tempo": 1.0, "pitch_st": 0.0, "gain_db": 0.0, "pause_scale": 1.0, "bass_db": 0.0, "treble_db": 0.0, "presence_db": 0.0,
               "squeeze": 0.0, "highpass_hz": 0.0}
    tol = {"tempo": 0.005, "pitch_st": 0.05, "gain_db": 0.1, "pause_scale": 0.02, "bass_db": 0.1, "treble_db": 0.1, "presence_db": 0.1,
           "squeeze": 0.03, "highpass_hz": 1.0}
    return all(abs(plan.get(k, n) - n) <= tol[k] for k, n in neutral.items())


def ffmpeg_filters() -> frozenset[str] | None:
    """نامِ همهٔ فیلترهای ffmpegِ این رایانه (یک بار برای هر مسیر کش می‌شود)؛ ffmpeg نبود یا پاسخ نداد ⇐ None (یعنی «نامعلوم»، نه «هیچ»).

    The names of every filter this ffmpeg build has (cached per ffmpeg path); None when ffmpeg is missing or did not answer (= unknown, not «none")."""
    exe = runtime.ffmpeg_info().get("ffmpeg") or ""
    if not exe:
        return None
    if exe not in _FILTER_CACHE:
        try:
            out = subprocess.run([exe, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=15,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
            names = frozenset(m.group(1) for m in re.finditer(r"^\s*[A-Z.|]{2,4}\s+(\w+)\s", out or "", re.M))
            _FILTER_CACHE[exe] = names or None
        except (OSError, subprocess.SubprocessError):
            _FILTER_CACHE[exe] = None
    return _FILTER_CACHE[exe]


def has_rubberband() -> bool:
    """آیا ffmpegِ این رایانه فیلترِ rubberband (تغییرِ زیروبمی با حفظِ شخصیتِ صدا) دارد؟ (از `ffmpeg_filters`)

    Does this ffmpeg build have the rubberband filter? (from ffmpeg_filters)"""
    return "rubberband" in (ffmpeg_filters() or ())


def drop_missing(filters: list[str], applied: dict, available: frozenset[str] | set[str] | None) -> tuple[list[str], dict, dict]:
    """فیلترهایی را که این ffmpeg ندارد از زنجیره برمی‌دارد تا بقیه هنوز اعمال شوند (پیش از این یک فیلترِ ناموجود، مثلاً `bass` در ffmpegِ کوچکِ همراهِ
    Remotion، کلِ پس‌پردازش را بی‌اثر می‌کرد). ورودی: زنجیره و «اعمال‌شده»های `build_filters` و مجموعهٔ فیلترهای موجود (None = نامعلوم ⇐ بی‌تغییر).
    خروجی: `(زنجیرهٔ تازه, اعمال‌شده‌های تازه, skipped)`؛ `skipped` برای هر کلیدِ کنارگذاشته دلیل دارد. زیروبمی/سرعت یک گروه‌اند: یکی نبود ⇐ همه کنار.
    اگر فقط محدودکننده (alimiter) ماند، زنجیره خالی می‌شود.

    Remove the filters this ffmpeg build lacks so the rest is still applied (one missing filter used to void the whole chain). available=None (unknown) ->
    unchanged. Pitch/tempo filters are one group. Returns (filters, applied, skipped-with-reason)."""
    if available is None or not filters:
        return filters, applied, {}
    names = [f.split("=", 1)[0] for f in filters]
    missing = {n for n in names if n not in available}
    if not missing:
        return filters, applied, {}
    if missing & set(_PITCH_GROUP):
        missing |= {n for n in names if n in _PITCH_GROUP}
    keep = [f for f, n in zip(filters, names) if n not in missing]
    applied = dict(applied)
    skipped: dict = {}
    for n in sorted(missing):
        for k in FILTER_KEYS.get(n, ()):
            if k in applied:
                applied.pop(k)
                skipped[k] = f"ffmpeg of this computer has no «{n}» filter"
    if all(f.startswith("alimiter") for f in keep):
        keep = []
    return keep, applied, skipped


# ------------------------------------------------------------------ wav in / out (numpy)

def read_wav(path: Path) -> tuple[np.ndarray, int]:
    """یک wav (۱۶ بیتی) را به آرایهٔ تک‌کانالهٔ float32 در بازهٔ -1..1 و نرخِ نمونه می‌خواند.

    Read a 16-bit wav into a mono float32 array (-1..1) and its sample rate."""
    with wave.open(str(path), "rb") as w:
        n, ch, sw, sr = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(n)
    if sw != 2:
        raise ValueError("only 16-bit PCM wav is supported here")
    data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    return data, sr


def write_wav(path: Path, data: np.ndarray, sr: int) -> None:
    """آرایهٔ float32 را به wav ۱۶ بیتیِ تک‌کانال می‌نویسد.

    Write a float32 array as a mono 16-bit wav."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(data, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def _frame_db(data: np.ndarray, sr: int, hop_sec: float = 0.01) -> np.ndarray:
    """انرژیِ هر قابِ ۱۰ میلی‌ثانیه‌ای بر حسبِ dBFS (برای پیدا کردنِ سکوت‌ها)."""
    hop = max(1, int(sr * hop_sec))
    n = len(data) // hop
    if n == 0:
        return np.array([-120.0])
    frames = data[: n * hop].reshape(n, hop)
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    return 20.0 * np.log10(rms)


def silent_runs(data: np.ndarray, sr: int, *, min_sec: float = SILENCE_MIN_SEC) -> list[tuple[int, int]]:
    """بازه‌های (شروع، پایان) بر حسبِ نمونه برای سکوت‌های طولانی‌تر از `min_sec`؛ آستانه نسبت به بلندترین بخشِ گفتار است.

    (start, end) sample ranges of quiet runs longer than `min_sec`; the threshold follows the loud part of the speech, so a quiet recording works too."""
    db = _frame_db(data, sr)
    if len(db) < 3:
        return []
    loud = float(np.percentile(db, 95))
    thr = max(-60.0, loud - 32.0)
    quiet = db < thr
    hop = max(1, int(sr * 0.01))
    runs, start = [], None
    for i, q in enumerate(quiet):
        if q and start is None:
            start = i
        if (not q or i == len(quiet) - 1) and start is not None:
            end = i + (1 if q else 0)
            if (end - start) * hop / sr >= min_sec:
                runs.append((start * hop, end * hop))
            start = None
    return runs


def stretch_pauses(data: np.ndarray, sr: int, scale: float, marks: list | None = None) -> tuple[np.ndarray, int]:
    """سکوت‌های «میانِ» گفتار را `scale` برابر می‌کند (سرِ فایل و ته‌اش دست نمی‌خورد). برمی‌گرداند: (صدای تازه، تعدادِ مکثِ تغییرکرده).

    `marks`: فهرستی که سرِ هر مکث (ثانیهٔ پیش، ثانیهٔ پس) در آن نوشته می‌شود تا زمانِ واژه‌ها هم جابه‌جا شود (`moved`).

    Scale the silences INSIDE the speech by `scale` (the head and tail are untouched). Returns (new audio, number of pauses changed); `marks` collects (old, new) seconds."""
    lo, hi = LIMITS["pause_scale"]
    scale = max(lo, min(hi, scale))
    if abs(scale - 1.0) < 0.02 or len(data) < sr * 0.5:
        return data, 0
    runs = [r for r in silent_runs(data, sr) if r[0] > sr * 0.05 and r[1] < len(data) - sr * 0.05]
    if not runs:
        return data, 0
    keep = int(sr * SILENCE_KEEP_SEC)
    parts, pos, changed, grown = [], 0, 0, 0
    for a, b in runs:
        inner_a, inner_b = a + keep, b - keep
        if inner_b - inner_a < int(sr * 0.04):
            continue
        parts.append(data[pos:inner_a])
        inner = data[inner_a:inner_b]
        new_len = int(len(inner) * scale)
        if new_len >= len(inner):
            parts.append(np.concatenate([inner, np.zeros(new_len - len(inner), dtype=np.float32)]))
        else:
            half = new_len // 2
            parts.append(np.concatenate([inner[:half], inner[len(inner) - (new_len - half):]]))
        if marks is not None:
            marks += [(inner_a / sr, (inner_a + grown) / sr), (inner_b / sr, (inner_b + grown + new_len - len(inner)) / sr)]
        grown += new_len - len(inner)
        pos = inner_b
        changed += 1
    parts.append(data[pos:])
    return np.concatenate(parts).astype(np.float32), changed


def moved(t: float, info: dict) -> float:
    """ثانیهٔ `t` ِ صدای خام بعد از لحن کجاست؟ `info` خروجیِ `process` است (مکث‌های کش‌آمده با `marks`، سرعت با `rate`). Where second `t` of the raw audio is after the tone."""
    old, new = zip((0.0, 0.0), *(info.get("marks") or []))
    t = t + new[-1] - old[-1] if t >= old[-1] else float(np.interp(t, old, new))
    return round(max(0.0, t) * float(info.get("rate") or 1.0), 3)


# ------------------------------------------------------------------ measuring

def estimate_f0(data: np.ndarray, sr: int, lo: float = 70.0, hi: float = 400.0) -> float | None:
    """زیروبمیِ پایهٔ تقریبی (هرتز) با خودهمبستگیِ بلندترین بخش؛ برای آزمون و گزارش (نه برای تشخیصِ دقیقِ آواشناسی).

    A rough fundamental frequency (Hz) by autocorrelation of the loudest stretch; for tests and the report, not for precise phonetics."""
    if len(data) < sr // 10:
        return None
    win = int(sr * 0.08)
    hop = win // 2
    best, best_e = None, 0.0
    for s in range(0, len(data) - win, hop):
        seg = data[s:s + win]
        e = float((seg ** 2).mean())
        if e > best_e:
            best, best_e = seg, e
    if best is None or best_e < 1e-6:
        return None
    seg = best - best.mean()
    ac = np.correlate(seg, seg, mode="full")[len(seg) - 1:]
    lo_i, hi_i = int(sr / hi), min(int(sr / lo), len(ac) - 1)
    if hi_i <= lo_i:
        return None
    lag = lo_i + int(np.argmax(ac[lo_i:hi_i]))
    return round(sr / lag, 1) if lag else None


def voice_hz(data: np.ndarray, sr: int, seconds: float = 8.0) -> float | None:
    """زیروبمیِ میانهٔ گفتار (هرتز) از چند ثانیهٔ اول، برای شناختنِ صدای بم (`voicetone.moss_level`)؛ نامعلوم ⇐ None.

    The median pitch (Hz) of the speech in the first seconds: tells a low voice from a high one. None when there is too little voiced sound."""
    x = data[: int(seconds * sr)]
    win, hop = int(sr * 0.05), int(sr * 0.02)
    if len(x) < win * 4:
        return None
    top, out = float(np.abs(x).max()), []
    for s in range(0, len(x) - win, hop):
        seg = x[s:s + win] - x[s:s + win].mean()
        if float(np.sqrt((seg ** 2).mean())) < max(top * 0.05, 1e-4):
            continue
        ac = np.fft.irfft(np.abs(np.fft.rfft(seg, 2 * win)) ** 2)[:win]
        lo, hi = int(sr / 400), int(sr / 65)
        lag = lo + int(np.argmax(ac[lo:hi]))
        if ac[lag] > 0.5 * ac[0]:
            out.append(sr / lag)
    return round(float(np.median(out)), 1) if len(out) >= 10 else None


def analyze(path: Path) -> dict:
    """`{seconds, rms_db, peak_db, f0_hz, pause_sec, pauses}` اندازهٔ یک فایلِ wav (برای بررسیِ اثرِ تغییر).

    Measure a wav: duration, level, rough pitch and the silence inside it."""
    data, sr = read_wav(path)
    runs = silent_runs(data, sr)
    rms = float(np.sqrt((data ** 2).mean() + 1e-12))
    return {"seconds": round(len(data) / sr, 3), "rms_db": round(20 * math.log10(rms), 2), "peak_db": round(20 * math.log10(float(np.abs(data).max()) + 1e-9), 2),
            "f0_hz": estimate_f0(data, sr), "pause_sec": round(sum(b - a for a, b in runs) / sr, 3), "pauses": len(runs), "sample_rate": sr}


# ------------------------------------------------------------------ the ffmpeg chain

def build_filters(plan: dict, sample_rate: int, *, rubberband: bool | None = None) -> tuple[list[str], dict]:
    """زنجیرهٔ فیلترِ ffmpeg و فهرستِ «چه چیزی اعمال شد». ترتیب: برش‌ زیر ⇐ زیروبمی/سرعت ⇐ تعادلِ زیروبم ⇐ تراکم ⇐ بلندی ⇐ محدودکننده.

    The ffmpeg filter chain and a dict of what it applies. Order: high-pass, pitch/tempo, tone, compression, loudness, limiter."""
    rb = has_rubberband() if rubberband is None else rubberband
    f: list[str] = []
    applied: dict = {}
    if plan.get("highpass_hz", 0) >= 20:
        f.append(f"highpass=f={plan['highpass_hz']:.0f}")
        applied["highpass_hz"] = round(plan["highpass_hz"])
    tempo, pitch = plan.get("tempo", 1.0), plan.get("pitch_st", 0.0)
    ratio = 2.0 ** (pitch / 12.0)
    if abs(pitch) >= 0.05 or abs(tempo - 1.0) >= 0.005:
        if rb:
            f.append(f"rubberband=tempo={tempo:.4f}:pitch={ratio:.5f}:formant=preserved:pitchq=quality:transients=smooth")
        else:
            eff = tempo / ratio                                  # asetrate speeds the audio up by `ratio`; atempo takes that back and adds the wanted tempo
            chain = []
            if abs(pitch) >= 0.05:
                chain += [f"asetrate={sample_rate * ratio:.1f}", f"aresample={sample_rate}"]
            while eff > 2.0:
                chain.append("atempo=2.0")
                eff /= 2.0
            while eff < 0.5:
                chain.append("atempo=0.5")
                eff /= 0.5
            if abs(eff - 1.0) >= 0.002:
                chain.append(f"atempo={eff:.5f}")
            f += chain
        if abs(tempo - 1.0) >= 0.005:
            applied["tempo"] = round(tempo, 3)
        if abs(pitch) >= 0.05:
            applied["pitch_st"] = round(pitch, 2)
        applied["pitch_method"] = "rubberband" if rb else "asetrate"
    if abs(plan.get("bass_db", 0)) >= 0.1:
        f.append(f"bass=g={plan['bass_db']:.2f}:f=200")
        applied["bass_db"] = round(plan["bass_db"], 2)
    if abs(plan.get("treble_db", 0)) >= 0.1:
        f.append(f"treble=g={plan['treble_db']:.2f}:f=4500")
        applied["treble_db"] = round(plan["treble_db"], 2)
    if abs(plan.get("presence_db", 0)) >= 0.1:
        f.append(f"equalizer=f=3000:t=q:w=1:g={plan['presence_db']:.2f}")
        applied["presence_db"] = round(plan["presence_db"], 2)
    sq = plan.get("squeeze", 0.0)
    if sq >= 0.05:
        f.append(f"acompressor=threshold=-20dB:ratio={1.5 + 3.5 * sq:.2f}:attack=15:release=140:makeup={1 + 3 * sq:.2f}")
        applied["squeeze"] = round(sq, 2)
    if abs(plan.get("gain_db", 0)) >= 0.1:
        f.append(f"volume={plan['gain_db']:.2f}dB")
        applied["gain_db"] = round(plan["gain_db"], 2)
    if f:
        f.append("alimiter=limit=0.97:level=0")
    return f, applied


def spectral_tilt(data: np.ndarray, sr: int, win: int = 1024) -> float | None:
    """شیبِ طیفیِ بخشِ گفتار (dB): انرژیِ بالای ۳kHz در برابرِ ۸۰Hz تا ۳kHz؛ قاب‌های آرام‌تر از ۳۵dB زیرِ قلهٔ ۹۵٪ کنار می‌روند.
    فایلِ کوتاه/بی‌صدا ⇒ None. (۰٫۳۰، voicech2)

    Spectral tilt of the speech (dB): energy above 3 kHz against 80 Hz-3 kHz, quiet frames ignored. None for a short/silent file."""
    x = np.asarray(data, dtype=np.float32)
    n = x.size // win
    if n < 4:
        return None
    frames = x[: n * win].reshape(n, win)
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
    ref = float(np.percentile(rms, 95))
    if ref < 1e-4:
        return None
    keep = frames[rms > ref * (10 ** (-35 / 20.0))]
    if keep.shape[0] < 2:
        return None
    power = (np.abs(np.fft.rfft(keep * np.hanning(win), axis=1)) ** 2).sum(axis=0)
    freqs = np.fft.rfftfreq(win, 1.0 / sr)
    hi, lo = float(power[freqs >= 3000].sum()), float(power[(freqs >= 80) & (freqs < 3000)].sum())
    return 10.0 * math.log10((hi + 1e-12) / (lo + 1e-12))


#: بیشترین جبرانِ روشنی (dB) پس از مرحلهٔ زیروبمی/سرعت، و کمترین اختلافی که جبران می‌خواهد
AIR_FIX_MAX_DB = 8.0
AIR_FIX_MIN_DB = 0.5


#: مرحله‌هایی که روشنی را «ناخواسته» عوض می‌کنند: زیروبمی/سرعت (rubberband/asetrate بالای صدا را می‌برد) و فشرده‌ساز (همخوان‌ها را بالا می‌آورد)
SIDE_EFFECT_FILTERS = frozenset(_PITCH_GROUP) | {"acompressor"}
#: فیلترهای EQ ِ لحن (روشنیِ خواسته‌شده فقط از این‌ها می‌آید)
EQ_FILTERS = frozenset({"bass", "treble", "equalizer"})


def air_fix_db(before: float | None, after: float | None, target: float = 0.0) -> float:
    """جبرانِ لازم (dB، قفسهٔ ۴kHz) تا تغییرِ روشنیِ کلِ زنجیره برابرِ `target` (اثرِ EQ ِ تنها) شود؛ ۰ اگر لازم نیست یا سنجش نشد.

    چرا (اجرای واقعیِ MOSS روی رایانهٔ پردازش، ۱۲/۲۰): جابه‌جاییِ زیروبمی با rubberband «هوای» بالای صدا را می‌برد (+۳ نیم‌پرده ⇐ حدود
    ۶٫۵dB تیره‌تر) و فشرده‌سازِ «یکنواختی» تا ۱٫۴dB روشن‌تر می‌کرد؛ پس «هیجان‌زده» از خنثی تیره‌تر و «گرم» روشن‌تر درمی‌آمد.
    ورودی: شیبِ طیفیِ ورودی و خروجیِ زنجیره و هدف؛ خروجی محدود به ±`AIR_FIX_MAX_DB`.
    The shelf (dB) that makes the whole chain change the brightness by exactly what the EQ alone does (measured: pitch shift darkened, the compressor brightened)."""
    if before is None or after is None:
        return 0.0
    need = float(target) - (after - before)
    if abs(need) < AIR_FIX_MIN_DB:
        return 0.0
    return max(-AIR_FIX_MAX_DB, min(AIR_FIX_MAX_DB, need))


def _tilt_of(path: Path) -> float | None:
    """شیبِ طیفیِ یک فایلِ wav (`spectral_tilt`)؛ خطا ⇒ None."""
    try:
        d, sr = read_wav(path)
        return spectral_tilt(d, sr)
    except Exception:  # noqa: BLE001
        return None


def _bright_check(mid: Path, chained: Path, filters: list[str], sr: int, work: Path, extra: float = 0.0) -> tuple[float, float | None, float]:
    """جبرانِ روشنیِ زنجیره (dB): هدف = اثرِ فیلترهای EQ به‌تنهایی روی همان ورودی (یک اجرای کوتاهِ ffmpeg)، رسیده = خروجیِ کلِ زنجیره.
    ورودی: فایلِ ورودیِ زنجیره، خروجیِ آن، فهرستِ فیلترها، نرخِ نمونه، پوشهٔ کار، و `extra` (dB ِ ترازِ روشنیِ MOSS که به هدف اضافه می‌شود). خروجی: (dB برای قفسهٔ ۴kHz — ۰ = لازم نیست، شیبِ ورودی، هدف)."""
    before = _tilt_of(mid)
    eq = [f for f in filters if f.split("=", 1)[0] in EQ_FILTERS]
    target = 0.0
    if eq and before is not None:
        eq_out = work / "eq-only.wav"
        ffmpeg.run(["-i", str(mid), "-af", ",".join(eq), "-ar", str(sr), "-ac", "1", "-c:a", "pcm_s16le", str(eq_out)])
        after_eq = _tilt_of(eq_out)
        target = (after_eq - before) if after_eq is not None else 0.0
    return air_fix_db(before, _tilt_of(chained), target + extra), before, target + extra


def process(src: Path, dst: Path, plan: dict | None, *, bright_level=None) -> dict:
    """`src` را با `plan` پردازش و در `dst` می‌نویسد؛ برمی‌گرداند `{applied, skipped, seconds_before, seconds_after}`.

    ffmpeg نبود یا شکست خورد ⇐ مکث‌ها (numpy) همچنان اعمال می‌شود و بقیه در `skipped` با دلیل می‌آید؛ هرگز استثنا نمی‌دهد و `dst` همیشه ساخته می‌شود.

    `bright_level` (۰٫۳۲، فقط MOSS): تابعی «شیبِ طیفیِ خام و زیروبمیِ همین اجرا ⇐ dB» که روشنیِ اجرا را پیش از لحن به مقدارِ معمولِ جمله نزدیک می‌کند (`voicetone.moss_level`)؛
    نتیجه با کلیدِ `level_db` در `applied` گزارش می‌شود. برنامهٔ بی‌تغییر (خنثی) همچنان دست نمی‌خورد.

    Process `src` with `plan` into `dst`. `bright_level` (MOSS only): raw tilt of this take -> dB, levels the take before the tone. When ffmpeg is missing or fails the pauses (numpy) are still applied and the rest is listed in `skipped` with the reason;
    it never raises and `dst` always exists afterwards (a plain copy at worst)."""
    plan = clamp_plan(plan)
    src, dst = Path(src), Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    out = {"applied": {}, "skipped": {}, "seconds_before": None, "seconds_after": None}
    try:
        data, sr = read_wav(src)
    except Exception as e:  # noqa: BLE001 - an unreadable file is returned untouched
        if Path(src) != dst:
            shutil.copyfile(src, dst)
        out["skipped"]["all"] = f"unreadable wav: {type(e).__name__}"
        return out
    out["seconds_before"] = round(len(data) / sr, 3)
    if is_noop(plan):
        if src != dst:
            shutil.copyfile(src, dst)
        out["seconds_after"] = out["seconds_before"]
        return out
    work = Path(tempfile.mkdtemp(prefix="prosody-"))
    try:
        stage = data
        n_pauses = 0
        if abs(plan.get("pause_scale", 1.0) - 1.0) >= 0.02:
            stage, n_pauses = stretch_pauses(data, sr, plan["pause_scale"], out.setdefault("marks", []))
            if n_pauses:
                out["applied"]["pause_scale"] = round(plan["pause_scale"], 2)
                out["applied"]["pauses_changed"] = n_pauses
            else:
                out["skipped"]["pause_scale"] = "no pause in this line"
        level = round(float(bright_level(spectral_tilt(data, sr), voice_hz(data, sr)) or 0.0), 2) if bright_level else 0.0
        mid = work / "mid.wav"
        write_wav(mid, stage, sr)
        filters, applied = build_filters(plan, sr)
        if level and not filters:
            filters = ["alimiter=limit=0.97:level=0"]           # هیچ فیلترِ دیگری نیست ولی ترازِ روشنی لازم است
            applied = {}
        filters, applied, missing = drop_missing(filters, applied, ffmpeg_filters())   # a filter this build lacks is skipped alone, never the whole chain
        out["skipped"].update(missing)
        if not filters:
            shutil.copyfile(mid, dst)
        else:
            try:
                names = {f.split("=", 1)[0] for f in filters}
                if names & SIDE_EFFECT_FILTERS or level:
                    # ۰٫۳۰: زنجیره اجرا و سنجیده می‌شود؛ اگر زیروبمی/سرعت یا فشرده‌ساز روشنی را از «اثرِ EQ» دور کرده، یک قفسهٔ ۴kHz جبران می‌کند
                    chained = work / "chained.wav"
                    ffmpeg.run(["-i", str(mid), "-af", ",".join(filters), "-ar", str(sr), "-ac", "1", "-c:a", "pcm_s16le", str(chained)])
                    fix, before, want = _bright_check(mid, chained, filters, sr, work, extra=level)
                    if fix and "highshelf" in (ffmpeg_filters() or {"highshelf"}):
                        # ۰٫۳۲: یک قفسهٔ ۴kHz حدودِ یک‌سوم کم می‌آورد (بازهٔ ۳ تا ۵kHz را کامل نمی‌گیرد)؛ نتیجه سنجیده و یک بار دقیق‌تر ساخته می‌شود
                        for again in (True, False):
                            ffmpeg.run(["-i", str(chained), "-af", f"highshelf=f=4000:g={fix:.2f},alimiter=limit=0.97:level=0", "-ar", str(sr), "-ac", "1",
                                        "-c:a", "pcm_s16le", str(dst)])
                            rest = air_fix_db(before, _tilt_of(dst), want) if again else 0.0
                            if not rest:
                                break
                            fix = max(-AIR_FIX_MAX_DB, min(AIR_FIX_MAX_DB, fix + rest))
                        applied["air_fix_db"] = round(fix, 2)
                        if level:
                            applied["level_db"] = level
                    else:
                        shutil.copyfile(chained, dst)
                else:
                    ffmpeg.run(["-i", str(mid), "-af", ",".join(filters), "-ar", str(sr), "-ac", "1", "-c:a", "pcm_s16le", str(dst)])
                out["applied"].update(applied)
            except (ffmpeg.FFmpegError, OSError, subprocess.SubprocessError) as e:
                shutil.copyfile(mid, dst)
                for k in applied:
                    out["skipped"][k] = "ffmpeg: " + str(e)[:120]
        try:
            d2, sr2 = read_wav(dst)
            out["seconds_after"] = round(len(d2) / sr2, 3)
            out["rate"] = out["seconds_after"] / (len(stage) / sr) if len(stage) else 1.0
        except Exception:  # noqa: BLE001
            out["seconds_after"] = None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return out
