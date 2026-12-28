"""اعراب‌گذاریِ املای اصلی: «صبح» + ``sobh`` ⇐ «صُبح» (نه «سُبه»). توابع: `vocalize`، `aligns`.

موتورهایی که متن می‌خوانند (MOSS، Edge) املای درستِ فارسی را دیده‌اند، نه بازنویسیِ آوایی را. پس به‌جای عوض کردنِ حرف‌ها،
حرف‌های خودِ واژه با آواها هم‌تراز می‌شوند و فقط نشانه (زبر، زیر، پیش، تشدید، تنوین) اضافه می‌شود. اگر هم‌ترازی شدنی نباشد
``None`` برمی‌گردد؛ همین برای پیدا کردنِ غلطِ خودِ واژه‌نامه هم به کار می‌رود (``مصاحبه moSAhebe`` هم‌تراز نمی‌شود، چون «ص» آوای «ش» نمی‌دهد).

پایتونِ خالص، بی وابستگی به Django؛ نسخهٔ InstAI همین فایل است (instai/voicetone/fa_vocalize.py).
"""
from __future__ import annotations

from functools import lru_cache

from . import phones as P

FATHA, KASRA, DAMMA, SHADDA, FATHATAN = "َ", "ِ", "ُ", "ّ", "ً"
ZWNJ = "\u200c"
_SHORT = {"a": FATHA, "e": KASRA, "o": DAMMA}
_CONS = {
    "ب": "b", "پ": "p", "ت": "t", "ط": "t", "ث": "s", "س": "s", "ص": "s", "ج": "j", "چ": "C", "ح": "h", "ه": "h", "خ": "x",
    "د": "d", "ذ": "z", "ز": "z", "ض": "z", "ظ": "z", "ر": "r", "ژ": "Z", "ش": "S", "غ": "q", "ق": "q", "ف": "f", "ک": "k",
    "گ": "g", "ل": "l", "م": "m", "ن": "n",
}
_HAMZA = set("عءئؤأ")
_MARKS = set("ًٌٍَُِّْٰ")


def _solve(word: str, toks: tuple[str, ...]):
    """ارزان‌ترین هم‌ترازیِ حرف‌ها و آواها: ``(هزینه, رشتهٔ اعراب‌گذاری‌شده)`` یا ``None``."""
    n, m = len(word), len(toks)

    @lru_cache(maxsize=None)
    def go(i: int, j: int, prev: str):
        """از حرفِ i و آوای j به بعد. prev: «c» همخوانی که هنوز نشانه نگرفته، «v» پس از مصوت، «^» آغازِ واژه."""
        best = None

        def take(cost, text, ni, nj, np):
            """یک گامِ ممکن را با بقیهٔ راه جمع و بهترین را نگه می‌دارد."""
            nonlocal best
            rest = go(ni, nj, np)
            if rest is not None and (best is None or cost + rest[0] < best[0]):
                best = (cost + rest[0], text + rest[1])

        t = toks[j] if j < m else ""
        t2 = toks[j + 1] if j + 1 < m else ""
        if i == n:
            if j == m:
                return 0, ""
            if t == "'" and j + 1 == m:           # همزهٔ پایانیِ نانوشته («انشا»)
                return 1, ""
            if prev == "c" and t in _SHORT and j + 1 == m:
                return 1, _SHORT[t]               # مصوتِ کوتاهِ پایانی بی حرف («تو» با و نوشته می‌شود؛ این‌جا نادر است)
            return None
        ch = word[i]
        # مصوتِ کوتاه روی همخوانِ پیشین
        if prev == "c" and t in _SHORT:
            nxt = ch
            silent_h = nxt == "ه" and (i + 1 == n or word[i + 1] in (ZWNJ, "ا"))
            if not (nxt == "و" and t == "o"):
                take(0, _SHORT[t], i, j + 1, "m" if not silent_h else "h")
            elif True:
                take(1, _SHORT[t], i, j + 1, "m")
        if ch == ZWNJ:
            take(0, ch, i + 1, j, "^" if prev != "c" else "c")
            return best
        if ch in _MARKS:                           # نشانه‌ای که خودِ واژه دارد نادیده گرفته و از نو ساخته می‌شود
            take(0, "", i + 1, j, prev)
            return best
        if ch in _CONS:
            c = _CONS[ch]
            if t == c:
                if t2 == c:
                    take(0, ch + SHADDA, i + 1, j + 2, "c")
                    take(3, ch, i + 1, j + 1, "c")
                else:
                    take(0, ch, i + 1, j + 1, "c")
            if ch == "ه" and prev in ("h",):       # «ه» ِ بیانِ حرکت
                take(0, ch, i + 1, j, "v")
            if ch == "ن" and t == "m" and t2 == "b":   # شنبه ⇐ Sambe
                take(0, ch, i + 1, j + 1, "c")
            if t and ch == word[i - 1: i] and prev == "c":   # «مسسول»
                take(2, ch, i + 1, j, "c")
        elif ch in _HAMZA:
            if t == "'":
                take(0, ch, i + 1, j + 1, "c")
                if t2 == "'":
                    take(0, ch + SHADDA, i + 1, j + 2, "c")
            take(1, ch, i + 1, j, "c" if t in _SHORT else "v")
            if ch == "ئ" and t == "y":
                take(0, ch, i + 1, j + 1, "c")
        elif ch == "آ":
            if t == "A":
                take(0, ch, i + 1, j + 1, "v")
            if t == "'" and t2 == "A":
                take(0, ch, i + 1, j + 2, "v")
        elif ch == "ا":
            if t == "A":
                take(0, ch, i + 1, j + 1, "v")
            if t == "'" and t2 == "A":
                take(0, ch, i + 1, j + 2, "v")
            if t == "a" and t2 == "n" and i + 1 == n:   # «تقریبا» ⇐ «تقریباً»
                take(0, ch + FATHATAN, i + 1, j + 2, "v")
            if i and t == "y" and t2 == "i" and word[i + 1: i + 2] == "ی":   # «برنامه‌ای» ⇐ barnAmeyi: الف کرسیِ «ی» ِ نکره است
                take(0, ch, i + 1, j + 1, "v")
            if prev in ("^", "v", "m", "c"):       # الفِ آغازین یا «اا»؛ کرسیِ مصوتِ کوتاه یا بلند
                k = j + 1 if t == "'" else j
                tv = toks[k] if k < m else ""
                pen = 0 if prev == "^" else 2
                if tv in _SHORT:
                    take(pen, ch + ("" if tv == "o" and word[i + 1: i + 2] == "و" else _SHORT[tv]), i + 1, k + 1, "m")
                if tv in ("i", "u", "ow"):
                    take(pen, ch, i + 1, k, "v")
        elif ch == "و":
            if t == "v":
                if t2 == "v":
                    take(0, ch + SHADDA, i + 1, j + 2, "c")
                else:
                    take(0, ch, i + 1, j + 1, "c")
            if t in ("u", "ow"):
                take(0, ch, i + 1, j + 1, "v")
                if t == "u" and t2 == "v":
                    take(1, ch, i + 1, j + 2, "c")
            if t == "o":                            # «خود»، «تو»، «نو»: پیش روی همخوان، «و» خاموش
                take(0, (DAMMA if prev == "c" else "") + ch, i + 1, j + 1, "v")
            if t == "'":                            # «موسسه»، «مسوول»: همزه روی «و» که با و نوشته شده
                take(1, ch, i + 1, j + 1, "c")
            if prev in ("m",):                      # «و» پس از پیشِ نوشته‌شده
                take(1, ch, i + 1, j, "v")
            if word[i - 1: i] == "خ" and t in ("A", "i", "e"):   # «خواب»، «خویش»
                take(0, ch, i + 1, j, "v")
        elif ch == "ی":
            if t == "y":
                if t2 == "y":
                    take(0, ch + SHADDA, i + 1, j + 2, "c")
                else:
                    take(0, ch, i + 1, j + 1, "c")
            if t == "i":
                if t2 == "y":
                    ny = toks[j + 2] if j + 2 < m else ""
                    take(0, ch + (SHADDA if ny == "y" else ""), i + 1, j + (3 if ny == "y" else 2), "c")
                take(0, ch, i + 1, j + 1, "v")
            if t == "A" and i + 1 == n:             # «حتی»، «موسی»
                take(0, ch, i + 1, j + 1, "v")
            if t == "'":                            # «تایید» با همزه
                take(2, ch, i + 1, j + 1, "c")
        if t == "'" and prev in ("^", "v", "m"):    # همزه‌ای که در املا نیست
            take(1, "", i, j + 1, prev)
        return best

    return go(0, 0, "^")


def vocalize(word: str, pn: str) -> str | None:
    """واژه با همان حرف‌ها، به‌علاوهٔ نشانه‌ها؛ ``None`` اگر آواها با حرف‌ها جور نیایند."""
    try:
        toks = tuple(t for t in P.parse(pn) if t != P.STRESS)
    except ValueError:
        return None
    got = _solve(word, toks)
    return None if got is None else got[1]


def aligns(word: str, pn: str) -> bool:
    """آیا این تلفظ اصلاً می‌تواند مالِ این املا باشد؟"""
    return vocalize(word, pn) is not None
