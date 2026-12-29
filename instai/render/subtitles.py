"""زیرنویسِ فارسیِ راست‌به‌چپ به‌صورتِ فایلِ ASS که libassِ ffmpeg می‌سوزاند (شکل‌دهیِ HarfBuzz و ترتیبِ FriBidi). فونتِ همراهِ Vazirmatn (SIL OFL، `instai/render/fonts`) نتیجه را روی همهٔ رایانه‌ها یکسان می‌کند. زمانِ نشانه‌ها از مدتِ روایتِ هر نما. نسخهٔ قدیمیِ ساده؛ موتورِ کلمه‌به‌کلمه در `captions.py` است.

Persian (RTL) subtitles as an ASS file burned in by ffmpeg's libass (HarfBuzz shaping + FriBidi ordering).

The bundled Vazirmatn font (SIL OFL, instai/render/fonts) makes the result identical on every PC. Cues are timed from the real
narration audio of each shot, split into short readable chunks.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import safezones, titles_ass

RLM = "‏"  # right-to-left mark: forces an RTL paragraph even when a line starts with a number or Latin word
LRM = "\u200e"  # left-to-right mark: a subtitle in another language keeps its last mark on the right
_RTL_LETTERS = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")
MAX_WORDS, MAX_CHARS = 7, 38


@dataclass
class Cue:
    """یک نشانهٔ زیرنویس (شروع، پایان، متن)."""

    start: float
    end: float
    text: str


def split_text(text: str) -> list[str]:
    """تکه‌هایی حداکثر MAX_WORDS واژه / MAX_CHARS نویسه که شکستن بعد از نشانه‌گذاری را ترجیح می‌دهد.

    Chunks of at most MAX_WORDS words / MAX_CHARS characters, preferring to break after punctuation."""
    words = text.split()
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        line = " ".join(cur)
        end_punct = bool(re.search(r"[.!?؟،,؛:…]$", w))
        if len(cur) >= MAX_WORDS or len(line) >= MAX_CHARS or (end_punct and len(cur) >= 3):
            chunks.append(line)
            cur = []
    if cur:
        if chunks and len(cur) == 1 and len(chunks[-1].split()) < MAX_WORDS:  # no one-word orphan
            chunks[-1] += " " + cur[0]
        else:
            chunks.append(" ".join(cur))
    return chunks


def make_cues(text: str, start: float, duration: float) -> list[Cue]:
    """متنِ یک نما را به جمله‌ها/تکه‌ها بر پایهٔ طول تقسیم و بر مدتِ نما پخش می‌کند."""
    chunks = split_text(text)
    if not chunks or duration <= 0:
        return []
    weights = [max(1, len(c)) for c in chunks]
    total = float(sum(weights))
    t, cues = start, []
    for c, w in zip(chunks, weights):
        d = duration * w / total
        cues.append(Cue(round(t, 3), round(t + d, 3), c))
        t += d
    return cues


#: فیلدِ Encoding ِ سبک: با ‎-1 خودِ libass جهتِ هر خط را از اولین نویسه (همان RLM) می‌گیرد؛ با هر عددِ دیگر پایهٔ خط چپ‌به‌راست است و نقطه و «!» ِ آخرِ جمله سرِ جمله می‌افتد.
#: libass: Encoding -1 = the base direction comes from the first strong character (the RLM below); any other value = left to right, which put a sentence's last mark in front of it
AUTO_DIRECTION = -1


def _mark(text: str) -> str:
    """نشانهٔ جهتِ یک خط: خطی که حرفِ فارسی یا عربی دارد راست‌به‌چپ است (حتی با شروعِ عدد یا واژهٔ لاتین)؛ زیرنویسِ زبان‌های دیگر چپ‌به‌راست می‌ماند."""
    return RLM if _RTL_LETTERS.search(text or "") else LRM


def _ts(sec: float) -> str:
    """ثانیه را به زمانِ ASS (`H:MM:SS.cc`) می‌نویسد."""
    cs = int(round(sec * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _esc(text: str) -> str:
    """نویسه‌های خاصِ ASS را از متن برمی‌دارد (تزریقِ دستور ممکن نیست)."""
    return text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ").strip()


def _ass_color(hex_rgb: str) -> str:
    """رنگِ `#rrggbb` را به قالبِ ASS (`&HBBGGRR&`) درمی‌آورد."""
    h = hex_rgb.lstrip("#")
    h = h if len(h) == 6 else "FFFFFF"
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()  # ASS is BGR


def build_ass(cues: list[Cue], width: int, height: int, style: dict | None = None, zone: str = "") -> str:
    """متنِ کاملِ فایلِ ASS (سرآیند، سبک، رویدادها) را می‌سازد. `zone`: ناحیهٔ امنِ پلتفرم (خالی ⇒ از شکلِ قاب).

    `size` اندازهٔ خودِ حرف روی قابِ ۱۹۲۰ است، مثلِ سبک‌های دیگر (`titles_ass`). پیش‌تر همان عدد به ASS داده می‌شد که اندازهٔ «سطر» است: ۶۴ حرفی با اندازهٔ ۳۷ می‌ساخت و
    حاشیهٔ ۹ درصدیِ پایین آن را زیرِ نوشته‌ها و دکمه‌های ریلز می‌برد."""
    style = style or {}
    em = int(style.get("size") or 64) * height / (1920 if height > width else 1440)      # قابِ افقی و مربع کوتاه‌تر است: با همان نسبت حرف ریز می‌شد
    font = "Vazirmatn" if style.get("font") in (None, "", "Tahoma", "Vazirmatn") else style["font"]
    pos = style.get("position", "bottom")
    size = em * (titles_ass.FONTS["vazir"]["line"] if font == "Vazirmatn" else 1.2)
    safe = safezones.margins(zone or safezones.zone_for(width, height))
    align, margin_v = {"top": (8, safe["top"] + 0.012), "middle": (5, 0.0)}.get(pos, (2, safe["bottom"] + 0.012))
    head = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n"
        f"PlayResX: {width}\nPlayResY: {height}\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{font},{size:.0f},{_ass_color(style.get('color', '#FFFFFF'))},&H000000FF,{_ass_color(style.get('outline', '#000000'))},"
        f"&H64000000,-1,0,0,0,100,100,0,0,1,{max(1.5, em / 12):.1f},0,{align},{int(width * safe['left'])},{int(width * safe['right'])},{int(height * margin_v)},{AUTO_DIRECTION}\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    lines = [f"Dialogue: 0,{_ts(c.start)},{_ts(c.end)},Default,,0,0,0,,{_mark(c.text)}{_esc(c.text)}" for c in cues]
    return head + "\n".join(lines) + "\n"


def write_ass(path: str | Path, cues: list[Cue], width: int, height: int, style: dict | None = None, zone: str = "") -> Path:
    """فایلِ ASS را می‌نویسد."""
    Path(path).write_text(build_ass(cues, width, height, style, zone), encoding="utf-8")
    return Path(path)
