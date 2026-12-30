"""«همین حرف، با صدای دیگر» — نیمهٔ بی‌وابستگی: واژه‌های شنیده‌شده ⇐ جمله‌ها، چیدنِ جمله‌های تازه سرِ
زمان‌های ضبط، و چسباندنِ آن‌ها به یک صدا. همین پرونده در NM و InstAI یکی است.

`lines_from(words)`، `schedule(lines, lengths, total, keep=…)`، `assemble(files, plan, out, ffmpeg=…)`.

Why re-speaking and not converting the sound: on 40 real Persian recordings the best voice converter we may
use (Seed-VC, best of six takes) still turned 3.3 % of the words into something else, the recording itself
being heard at 1.4 %. Hearing the recording, letting the person correct the text and saying it again with the
shop's Persian voices is at 1.2 % — and the text stays editable.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

RATE = 44100
MAX_CHARS = 170            # a line this long is cut at its best pause
SENTENCE_END = ".!?؟…؛"
PAUSE = 0.65               # seconds of silence that end a line even without a full stop
MIN_WORDS = 3              # shorter crumbs join their neighbour: the voice reads a sentence better than a word
GAP = 0.06                 # the least breath between two lines
FASTEST = 1.25             # past this a hurried voice stops sounding like a person
#: بلندیِ هر جمله و سقفِ قلّه‌ها. تا ۱۴۰۵/۱۰/۰۸ ۲۰- بود و صدای تازه کنارِ ویدیوهای دیگرِ شبکه‌ها آهسته شنیده می‌شد؛ ۱۶- حدِ معمولِ گفتار است.
TARGET_DB, PEAK = -16.0, 0.84


def lines_from(words) -> list[dict]:
    """واژه‌های زمان‌دار (`w`، `s`، `e`) ⇒ جمله‌ها: [{start, end, text}]؛ برش سرِ نقطه، مکث یا وسطِ جملهٔ خیلی بلند."""
    rows = [w for w in words or [] if str(w.get("w") or "").strip()]
    lines, now = [], []
    for i, word in enumerate(rows):
        now.append(word)
        after = rows[i + 1]["s"] - word["e"] if i + 1 < len(rows) else 99
        ends = str(word["w"]).strip()[-1] in SENTENCE_END
        if after >= PAUSE or (ends and after >= 0.05) or ends and len(now) >= MIN_WORDS:
            lines.append(now)
            now = []
    if now:
        lines.append(now)
    joined: list[list] = []
    for line in lines:
        near = joined and line[0]["s"] - joined[-1][-1]["e"] < 0.9
        if near and (len(line) < MIN_WORDS or len(joined[-1]) < MIN_WORDS):
            joined[-1] = joined[-1] + line
        else:
            joined.append(line)
    out: list[list] = []
    for line in joined:
        out += _split(line)
    return [{"start": round(float(x[0]["s"]), 3), "end": round(float(x[-1]["e"]), 3),
             "text": " ".join(str(w["w"]).strip() for w in x)} for x in out]


def _split(line: list) -> list[list]:
    """جملهٔ بلندتر از `MAX_CHARS` را سرِ بلندترین مکثِ میانه‌اش دو تکه می‌کند (تا کوتاه شود)."""
    if len(" ".join(str(w["w"]) for w in line)) <= MAX_CHARS or len(line) < 2 * MIN_WORDS:
        return [line]
    best, at = -1.0, len(line) // 2
    for i in range(MIN_WORDS, len(line) - MIN_WORDS + 1):
        pause = float(line[i]["s"]) - float(line[i - 1]["e"])
        middle = 1 - abs(2 * i / len(line) - 1)           # near the middle, all else being equal
        score = pause + 0.25 * middle + (0.3 if str(line[i - 1]["w"]).strip()[-1:] in "،," else 0)
        if score > best:
            best, at = score, i
    return _split(line[:at]) + _split(line[at:])


def schedule(lines, lengths, total: float, *, keep: bool = True) -> list[dict]:
    """جای هر جمله و سرعتش: [{at, tempo, late}].

    keep: سرِ زمانِ خودِ ضبط (برای گذاشتن روی همان فیلم)؛ جملهٔ بلندتر اول کمی تندتر و بعد، اگر باز جا نشد، جملهٔ
    بعدی را کمی عقب می‌برد. بی keep: پشتِ سرِ هم، با مکث‌های طبیعیِ خودِ ضبط (۰٫۱۵ تا ۰٫۷ ثانیه).
    """
    out, end = [], 0.0
    for i, (line, length) in enumerate(zip(lines, lengths)):
        length = max(0.05, float(length))
        if keep:
            at = max(float(line["start"]), end + GAP if out else 0.0)
            until = float(lines[i + 1]["start"]) if i + 1 < len(lines) else max(float(total), float(line["end"]))
            tempo = min(FASTEST, max(1.0, length / max(0.3, until - at - GAP)))
        else:
            pause = float(line["start"]) - float(lines[i - 1]["end"]) if i else 0.0
            at, tempo = (end + min(0.7, max(0.15, pause)) if i else 0.0), 1.0
        out.append({"at": round(at, 3), "tempo": round(tempo, 3),
                    "late": round(max(0.0, at - float(line["start"])), 3) if keep else 0.0})
        end = at + length / tempo
    return out


def limited(x: np.ndarray, peak: float = PEAK) -> np.ndarray:
    """قلّه‌های بالاتر از `peak` را نرم پایین می‌آورد (با چند میلی‌ثانیه پیش‌بینی، بی تق)؛ بقیهٔ صدا دست نمی‌خورد.

    چرا: یک «پ» یا «ت»ی تیز نباید کلِ جمله را کم‌صدا کند؛ پیش‌تر همهٔ جمله با همان یک قلّه پایین می‌آمد.
    """
    hop, r = RATE // 200, 3
    n = -(-len(x) // hop)
    tops = np.abs(np.pad(x, (0, n * hop - len(x)))).reshape(n, hop).max(1)
    if not n or tops.max() <= peak:
        return x
    need = np.pad(np.minimum(1.0, peak / np.maximum(tops, 1e-9)), 2 * r + 1, mode="edge")
    low = np.lib.stride_tricks.sliding_window_view(need, 2 * r + 3).min(1)      # every block obeys its neighbours, so the average below never passes the peak
    gain = np.convolve(low, np.ones(2 * r + 1) / (2 * r + 1), "valid")[:n]
    return (x * np.interp(np.arange(len(x)), (np.arange(n) + 0.5) * hop, gain)).astype(np.float32)


def spoken(path, ffmpeg: str = "ffmpeg", tempo: float = 1.0) -> np.ndarray:
    """صدای یک جمله، بی سکوتِ سر و ته و با بلندیِ یکسان (float32 تک‌کاناله، ۴۴۱۰۰)."""
    cmd = [str(ffmpeg), "-nostdin", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(RATE)]
    if tempo > 1.001:
        cmd += ["-af", f"atempo={tempo:.4f}"]
    raw = subprocess.run([*cmd, "-f", "f32le", "-"], capture_output=True, timeout=300)
    x = np.frombuffer(raw.stdout, np.float32).copy()
    if raw.returncode or len(x) < RATE // 20:
        raise ValueError(f"صدای {Path(path).name} خوانده نشد")
    hop = RATE // 100
    n = len(x) // hop
    db = 20 * np.log10(np.sqrt((x[: n * hop].reshape(n, hop) ** 2).mean(1)) + 1e-9)
    loud = np.flatnonzero(db > max(-55.0, np.percentile(db, 95) - 38))
    if len(loud):
        x = x[max(0, (loud[0] - 3) * hop): (loud[-1] + 9) * hop]
        level = 10 * np.log10(np.mean(10 ** (db[loud] / 10)))
        x = limited(x * np.float32(10 ** (float(np.clip(TARGET_DB - level, -16, 16)) / 20)))
    edge = min(len(x) // 4, RATE // 120)
    ramp = np.linspace(0, 1, edge, dtype=np.float32)
    x[:edge] *= ramp
    x[len(x) - edge:] *= ramp[::-1]
    return x


def assemble(files, lines, total: float, out, *, keep: bool = True, ffmpeg: str = "ffmpeg") -> dict:
    """جمله‌های ساخته‌شده را سرِ جایشان می‌چیند و در `out` (wav) می‌نویسد؛ گزارش: {seconds, late, fast, plan}."""
    import wave

    lengths = [len(spoken(f, ffmpeg)) / RATE for f in files]
    plan = schedule(lines, lengths, total, keep=keep)
    pieces = [spoken(f, ffmpeg, p["tempo"]) for f, p in zip(files, plan)]
    end = max([p["at"] + len(x) / RATE for p, x in zip(plan, pieces)] or [0.0])
    seconds = max(float(total) if keep else 0.0, end + 0.25)
    track = np.zeros(int(seconds * RATE) + 1, np.float32)
    for p, x in zip(plan, pieces):
        i = int(p["at"] * RATE)
        track[i: i + len(x)] += x[: len(track) - i]
    with wave.open(str(out), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(RATE)
        handle.writeframes((np.clip(track, -1, 1) * 32767).astype("<i2").tobytes())
    return {"seconds": round(seconds, 2), "late": max([p["late"] for p in plan] or [0.0]),
            "fast": sum(p["tempo"] > 1.12 for p in plan), "plan": plan}
