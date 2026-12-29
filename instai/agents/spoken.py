"""فقط آنچه گفته می‌شود در جملهٔ گوینده می‌ماند: یادداشت، برچسب و دستورِ صحنه از متنِ گفتار بیرون می‌رود.

چرا: از نویسندهٔ متن خواسته بودیم ادعای بحث‌دار را «برچسب بزند» و مدل وسطِ جمله نوشت «[ادعا: … نیاز به بررسی دارد]». همان یادداشت به گوینده و زیرنویس می‌رسید و بلند خوانده می‌شد
(۱۴۰۵/۱۰/۰۸، قسمتِ «خوابیدن با دهان باز»). مدل‌های کوچک «(موسیقیِ آرام)»، «(مکث)» و «راوی:» هم می‌نویسند.
چطور: هر چیز داخلِ [ ] و { } و نشانه‌های مارک‌داون همیشه می‌رود؛ پرانتز فقط وقتی دستور یا یادداشت است («(سازمانِ جهانیِ بهداشت)» می‌ماند)؛ نامِ گوینده فقط وقتی سرِ جمله و پیش از «:» است.
که صدا می‌زند: InstAI ‏`roles` (فیلم‌نامه و استوری‌بورد) و `story/services` (ویرایشِ دستی)؛ NM نویسندهٔ متنِ ویدیو. این فایل در هر دو برنامه یکی است.

Only what is SPOKEN stays in a narrator's line: notes, labels and stage directions leave the text before it reaches the voice and the subtitle."""
from __future__ import annotations

import re

#: شروعِ یادداشت یا دستور در پرانتز
_NOTE = re.compile(
    r"^\s*(?:"
    r"مکث|سکوت|موسیقی|آهنگ|صدایِ?\s|افکت|خنده|لبخند|با\s+(?:لبخند|خنده|هیجان|تعجب|لحن|صدای|انرژی|آرامش)|زمزمه|آرام\b|رو به دوربین|نما|تصویر|کات|زیرنویس|متنِ?\s+روی|راوی|گوینده|مجری"
    r"|ادعا|یادداشت|توضیح\s*:|منبع|نکته\s*:|توجه\s*:"
    r"|pause|beat|silence|music|sfx|sound|laugh|chuckl|smil|whisper|sigh|excited|cheerful|softly|to camera|cut to|shot|scene|visual|on[- ]screen|subtitle|caption|narrator|voice[- ]?over|vo\b"
    r"|claim|contested|note|source|citation"
    r")", re.I)
_LABEL = re.compile(r"^\s*(?:راوی|گوینده|مجری|نریتور|narrator|host|presenter|voice[- ]?over|vo)\s*[:：]\s*", re.I)
_SQUARE = re.compile(r"\[[^\[\]]*\]|\{[^{}]*\}|【[^】]*】")
_ROUND = re.compile(r"\(([^()]*)\)")


def clean_line(text, speaker: str = "") -> str:
    """یک جملهٔ گفتار بی یادداشت و برچسب. `speaker`: اگر همین نام سرِ جمله و پیش از «:» آمده باشد آن هم می‌رود. جمله‌ای که فقط دستور بوده خالی برمی‌گردد."""
    t = str(text or "")
    if not t.strip():
        return ""
    for _ in range(3):                                      # یادداشتِ تودرتو
        t = _SQUARE.sub(" ", t)
    t = re.sub(r"\[[^\]]*$|\{[^}]*$", " ", t)               # کروشه‌ای که بسته نشده: تا پایانِ جمله یادداشت بوده
    t = _ROUND.sub(lambda m: " " if _NOTE.match(m.group(1)) or not m.group(1).strip() else m.group(0), t)
    t = re.sub(r"(\*\*|__|`+)", "", t)
    t = re.sub(r"(?<![\w*])\*([^*\n]{1,60})\*(?![\w*])", lambda m: "" if _NOTE.match(m.group(1)) else m.group(1), t)
    t = re.sub(r"^\s*#{1,6}\s+|^\s*[-•]\s+", "", t, flags=re.M)
    t = _LABEL.sub("", t)
    if speaker.strip():
        t = re.sub(rf"^\s*{re.escape(speaker.strip())}\s*[:：]\s*", "", t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"([.؟?!]) \.(?!\.)|([؟?!])\.(?!\.)", lambda m: m.group(1) or m.group(2), t)      # «بینی. [یادداشت].» ⇐ «بینی.»
    t = re.sub(r"\s+([،؛.!?؟…])", r"\1", t)
    t = t.strip(" \t\r\n،؛")
    return t if re.search(r"\w", t) else ""
