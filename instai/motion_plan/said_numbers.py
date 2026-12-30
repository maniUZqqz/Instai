"""عددی که روی صفحه می‌آید باید گفته شده باشد: نمودار و شمارنده فقط از عددهای متن ساخته می‌شود، نه از عددِ ساختگیِ مدل. این فایل در NM و InstAI بایت‌به‌بایت یکی است.

چرا: برای «آیا خوابیدن با دهان باز مضر است؟» مدل نموداری کشید با «مضر نیست ۱، مضر است ۰»؛ بیننده چیزی از آن نمی‌فهمد و به کانال اعتماد نمی‌کند (فیلمِ آزمایشیِ ۱۴۰۵/۱۰/۰۸).
چطور: ``allowed`` می‌گوید متن عدد دارد یا خودش نمودار خواسته؛ اگر نه، تکه‌های عددی اصلاً به مدل پیشنهاد نمی‌شود. ``true_numbers`` جوابِ مدل را می‌سنجد: عددی که در متن و منبع نیست
از صحنه می‌رود و صحنه‌ای که بی عدد می‌ماند تیتر می‌شود، با همان جملهٔ گوینده.
که صدا می‌زند: InstAI ⇐ ``motion_plan.promptkit`` و ``role``؛ NM ⇐ ``apps.motion.promptkit`` و ``ai``.

A number on screen must have been said: charts and counters are built from the numbers of the text, never from numbers the model made up. Byte-identical in NM and InstAI."""
from __future__ import annotations

import re

#: تکه‌هایی که عدد نشان می‌دهند ⇐ نامِ فهرستِ بندهایشان (خالی: یک عددِ تنها در ``value``)
PIECES = {"stat": "", "progress_ring": "", "counter": "items", "progress_bars": "items", "bar_chart": "bars", "line_chart": "points", "donut": "slices"}

_DIGITS = {ord(c): str(i % 10) for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩")}
_NUMBER = re.compile(r"\d+(?:[.,/٫]\d+)*")
_FA = {w: n for n, w in enumerate("صفر یک دو سه چهار پنج شش هفت هشت نه ده یازده دوازده سیزده چهارده پانزده شانزده هفده هجده نوزده بیست".split())}
_FA.update({w: 10 * n for n, w in enumerate("سی چهل پنجاه شصت هفتاد هشتاد نود صد".split(), 3)}, دویست=200, سیصد=300, چهارصد=400, پانصد=500, ششصد=600, هفتصد=700, هشتصد=800, نهصد=900)
_EN = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
_EN.update({w: 10 * n for n, w in enumerate("thirty forty fifty sixty seventy eighty ninety".split(), 3)})
_WORDS = {**_FA, **_EN}
_SCALE = {"هزار": 1000, "میلیون": 10 ** 6, "میلیارد": 10 ** 9, "hundred": 100, "thousand": 1000, "million": 10 ** 6, "billion": 10 ** 9}
#: واژهٔ سهم ⇐ درصد
_SHARE = {"نصف": 50, "نیمی": 50, "half": 50, "ثلث": 33, "ربع": 25, "quarter": 25}
_PART = {"دوم": 2, "سوم": 3, "چهارم": 4, "پنجم": 5, "ششم": 6, "هفتم": 7, "هشتم": 8, "نهم": 9, "دهم": 10, "third": 3, "thirds": 3, "quarters": 4, "fifth": 5, "fifths": 5, "tenth": 10, "tenths": 10}
#: خودِ متن نمودار خواسته («نمودارِ میله‌ایِ سه گزینه»)؛ عددها را صاحبِ متن بعد می‌نویسد
_ASKS = re.compile(r"نمودار|چارت|آمار|درصد|شمارنده|\b(?:chart|graph|statistics?|percent(?:age)?|counter)\b", re.I)


def said(text: str) -> set[float]:
    """عددهایی که در متن گفته شده، با رقم یا با واژه: «هشتاد و پنج درصد» ⇐ ۸۵، «سه هزار» ⇐ ۳ و ۳۰۰۰، «از هر ده نفر هشت نفر» ⇐ ۸ و ۱۰ و ۸۰، «یک‌سوم» ⇐ ۳۳. «یک» به تنهایی عدد نیست («یک نکته»)."""
    plain = str(text or "").translate(_DIGITS).replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ").lower()
    out, run = set(), []
    total, word, joined, last = 0.0, False, False, ""

    def close() -> None:
        """عددِ واژه‌ایِ جمع‌شده را ثبت می‌کند."""
        nonlocal total, word, joined
        if word and total != 1:
            out.add(total)
            run.append(total)
        total, word, joined = 0.0, False, False

    for token in re.findall(r"\d+(?:[.,/٫]\d+)*|[^\W\d_]+", plain):
        if token[0].isdigit():
            close()
            for n in _floats(token):
                out.add(n)
                run.append(n)
        elif token in _SCALE:
            before = total if word else run[-1] if last[:1].isdigit() else 1
            close()
            out.add(before * _SCALE[token])
        elif token in _PART and (word or last[:1].isdigit()):                                     # «یک سوم»، «two thirds»
            top = total if word else run[-1]
            out.add(round(100 * top / _PART[token]))
            total, word, joined = 0.0, False, False
        elif token in _SHARE:
            close()
            out.add(_SHARE[token])
        elif token in _WORDS:
            if word and not joined and not (token in _EN and total >= 20 and _EN[token] < 10):
                close()
            total, word, joined = total + _WORDS[token], True, False
        elif token in ("و", "and") and word:
            joined = True
        else:
            close()
        last = token
    close()
    if len(run) >= 2 and re.search(r"از\s+(?:هر\s+)?(?:\S+)|\bout of\b|\bin\s+(?:ten|\d+)\b", plain):   # «هشت نفر از ده نفر» ⇐ ۸۰ درصد
        out.update(round(100 * min(a, b) / max(a, b)) for a, b in zip(run, run[1:]) if a != b and min(a, b) > 0)
    return out


def _floats(value) -> list[float]:
    """عددهای یک مقدار («1,300»، «۳/۵»، 72)؛ جداکنندهٔ هزارگان برداشته می‌شود."""
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, (int, float)):
        return [float(value)]
    out = []
    for m in _NUMBER.findall(str(value).translate(_DIGITS)):
        text = re.sub(r"[,٫/]", ".", m if not re.fullmatch(r"\d{1,3}(?:[,٫.]\d{3})+", m) else re.sub(r"\D", "", m))
        out += [float(text)] if text.count(".") <= 1 else [float(p) for p in text.split(".") if p]
    return out


def allowed(text: str) -> bool:
    """آیا این متن تکهٔ عددی می‌خواهد؟ (عددی در آن هست، یا خودش نمودار و آمار خواسته)"""
    return bool(said(text)) or bool(_ASKS.search(str(text or "")))


def _backed(value, known: set[float]) -> bool:
    """آیا این مقدار گفته شده؟ «۳» با یکای «هزار» همان ۳۰۰۰ است."""
    numbers = _floats(value)
    return bool(numbers) and all(any(abs(n * k - x) < 0.51 if x >= 10 else abs(n * k - x) < 0.01 for x in known for k in (1, 1000, 10 ** 6)) for n in numbers)


def _card(scene: dict, card: str) -> dict | None:
    """صحنهٔ عددیِ بی‌پشتوانه ⇐ تیتری با همان جملهٔ گوینده (یا عنوانِ خودش)؛ متنی ندارد ⇐ None."""
    text = next((str(scene[k]).strip() for k in ("narration", "title", "label", "kicker", "note") if len(str(scene.get(k) or "").split()) > 1), "")
    if not text:
        return None
    keep = {k: scene[k] for k in ("id", "duration", "narration", "transition", "enter", "exit", "cues") if scene.get(k) not in (None, "")}
    return {**keep, "type": card, "text": text[:140]}


def true_numbers(scenes: list, known: str, *, card: str = "kinetic_title") -> tuple[list, int]:
    """صحنه‌ها بی عددِ ساختگی. ورودی: صحنه‌های مدل، و همهٔ متن‌هایی که عدد از آن‌ها می‌آید (روایت، ایده، منبع، مشخصهٔ کالا)؛ خروجی: (صحنه‌ها، چند صحنه عوض یا حذف شد).

    شمارنده و نوارها بندِ بی‌پشتوانه را از دست می‌دهند؛ نمودار باید همهٔ عددهایش گفته شده باشد، جز آخرین سهم که جمع را ۱۰۰ می‌کند. متنی که خودش نمودار خواسته و عدد نداده دست نمی‌خورد."""
    numbers = said(known)
    if not numbers and _ASKS.search(str(known or "")):
        return scenes, 0
    out, changed = [], 0
    for scene in scenes:
        rows_key = PIECES.get(scene.get("type")) if isinstance(scene, dict) else None
        if rows_key is None:
            out.append(scene)
            continue
        if not rows_key:
            good = _backed(scene.get("value"), numbers)
        else:
            rows = [r for r in scene.get(rows_key) or [] if isinstance(r, dict)]
            told = [r for r in rows if _backed(r.get("value"), numbers)]
            if rows_key == "items":
                good = bool(told)
                scene = {**scene, rows_key: told} if good and len(told) < len(rows) else scene
            else:
                values = [sum(_floats(r.get("value"))) for r in rows]
                good = bool(told) and (len(told) == len(rows) or len(told) == len(rows) - 1 and abs(sum(values) - 100) < 1.5)
        if good:
            out.append(scene)
            continue
        changed += 1
        new = _card(scene, card)
        if new:
            out.append(new)
    return out, changed
