#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""گوشِ گوینده: هر جمله بعد از گفتن شنیده و با متنش مقایسه می‌شود؛ اگر واژه‌ای درست گفته نشده بود جمله دوباره گفته می‌شود و بهترین برداشت می‌ماند.

چرا: تا ۱۴۰۵/۱۰/۰۷ صدا فقط از نظرِ بلندی، مکث و بریدگی سنجیده می‌شد (services/audio/qc.py ِ سایت) و واژهٔ غلط هیچ‌وقت گرفته نمی‌شد؛ مالک گفت «بعضی
کلمات رو درست در نمیاورد». نوشتنِ تشخیصِ گفتار («می‌خوام» به‌جای «می‌خواهم»، «ذ» به‌جای «ز») غلطِ گوینده نیست؛ پس مقایسه روی **آوا** است، نه املا.

بخش‌ها:
    sound(text)            متن ⇐ زنجیرهٔ آوایی (س/ص/ث یکی، ت/ط یکی، ع و همزه و نیم‌فاصله هیچ)
    compare(want, heard)   {"score": ۰ تا ۱، "wrong": [واژه‌هایی که شنیده نشدند]}
    Ear                    فرایندِ تشخیصِ گفتار که مدل را یک بار بار می‌کند و چند جمله را پشتِ هم می‌شنود؛ بی‌کار بماند خودش بسته می‌شود؛ `clock` زمانِ هر واژه را می‌دهد (زیرنویس)
    speak_checked(...)     حلقهٔ «بگو، بشنو، اگر غلط بود دوباره بگو»
    person_strength(take)  قدرتِ لایهٔ فارسیِ MOSS برای صدای یک شخص در برداشتِ چندم

فراخوان: agent.h_moss_tts (وقتی payload کلیدِ `check` دارد) و همتایش در InstAI (instai/voicetone/hear.py همین فایل است).
پایتونِ خالص؛ نبودِ مدلِ شنیدن یا هر خطایی ⇒ برداشتِ اول همان‌طور فرستاده می‌شود (گفتار هرگز به‌خاطرِ شنیدن نمی‌ماند).
"""
import json
import os
import re
import subprocess
import threading
import time

#: از این نمره به بالا جمله پذیرفته است و دوباره گفته نمی‌شود
GOOD = 0.93
#: واژه‌ای که شباهتِ آوایی‌اش با شنیده‌شده کمتر از این باشد «غلط» شمرده می‌شود
WORD_OK = 0.62
#: سهمِ همخوان‌هایی که باید شنیده شوند
FIRM_OK = 0.67
#: برداشتِ تازه فقط وقتی جای قبلی را می‌گیرد که دست‌کم این‌قدر بهتر باشد (نوسانِ خودِ تشخیصِ گفتار)
BETTER = 0.02
MAX_TAKES = 4
#: قدرتِ لایهٔ فارسیِ MOSS در برداشتِ اول، دوم و سوم وقتی صدا مالِ کسی جز «مانا» است (کلونِ مشتری یا صدای آمادهٔ دیگر)؛ آخری: وقتی گوشی در کار نیست.
#: سنجشِ ۱۴۰۵/۱۰/۰۸ (شش گویندهٔ واقعی، ۳۰۰ جمله): لایه با صدای مانا آموزش دیده و با قدرتِ کامل، کلونِ هر کسی بیشتر شبیهِ مانا می‌شد (۰٫۸۱) تا خودش (۰٫۶۸).
#: با شروع از ۰٫۵ و بالا بردن فقط وقتی واژه‌ای غلط شنیده شد، شباهت به خودِ شخص ۰٫۷۸ شد و شمارِ واژه‌های غلط همان ماند. زیرِ ۰٫۵ گاهی گفتار از هم می‌پاشد.
PERSON_TAKES, PERSON_ONCE = (0.5, 0.65, 0.8), 0.65

_FOLD = {ord(a): b for a, b in {
    "ص": "س", "ث": "س", "ط": "ت", "ذ": "ز", "ض": "ز", "ظ": "ز", "ح": "ه", "غ": "ق", "آ": "ا", "أ": "ا", "إ": "ا", "ٱ": "ا", "ة": "ه", "ۀ": "ه", "ي": "ی",
    "ى": "ی", "ئ": "ی", "ؤ": "و", "ك": "ک", "ع": "", "ء": "", "ٔ": ""}.items()}
_DROP = re.compile("[\u064b-\u065f\u0670\u0640\u200c\u200e\u200f]")
#: نشانه‌های فارسی (، ؛ ؟ ٪ ۔) واژه نیستند
_WORD = re.compile("[\u0620-\u0669\u066e-\u06d3\u06d5\u06ee-\u06ffA-Za-z0-9\u200d]+")
#: «ه»ِ بی‌صدا پیش از پسوند («ایده‌آل»، «سه‌گانه»، «حرفه‌ای»): شنیده شدنش لازم نیست؛ بعد از ا/و/ی واقعاً گفته می‌شود («راه‌آهن»)
_SOFT = "\u200d"
_SILENT_H = re.compile("(?<=[^\\s\u200cاوی])ه\u200c")
#: حرفی که در گفتارِ طبیعیِ فارسی گم می‌شود، پس نشنیدنش غلط نیست: «آبپاش» ⇐ آپاش، «بدتر» ⇐ بتر، «شنبه» ⇐ شمبه
_FADES = re.compile("ب(?=پ)|د(?=ت)|ن(?=ب)")
_DIGITS = {ord(a): str(i % 10) for i, a in enumerate("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩")}
_ONES = "صفر یک دو سه چهار پنج شش هفت هشت نه ده یازده دوازده سیزده چهارده پانزده شانزده هفده هجده نوزده".split()
_TENS = "- - بیست سی چهل پنجاه شصت هفتاد هشتاد نود".split()
_HUNDREDS = "- صد دویست سیصد چهارصد پانصد ششصد هفتصد هشتصد نهصد".split()
#: شکلِ گفتاری ⇐ نوشتاری؛ هر دو طرف یکی می‌شوند
_SAME = {"یه": "یک", "هست": "است", "هستش": "است", "اون": "ان", "میشه": "میشود", "میکنه": "میکند", "اگه": "اگر", "دیگه": "دیگر", "رو": "را", "میشن": "میشوند"}


def number_words(n):
    """عدد به واژه («22» ⇐ «بیست و دو»): تشخیصِ گفتار عددِ گفته‌شده را گاهی با رقم می‌نویسد. ورودی: int تا زیرِ یک میلیارد؛ خروجی: str."""
    if n < 20:
        return _ONES[n]
    for size, name in ((1000000, "میلیون"), (1000, "هزار")):
        if n >= size:
            head = "" if n // size == 1 and size == 1000 else number_words(n // size) + " "
            return head + name + (" و " + number_words(n % size) if n % size else "")
    table, size = (_HUNDREDS, 100) if n >= 100 else (_TENS, 10)
    return table[n // size] + (" و " + number_words(n % size) if n % size else "")


def _spell(text):
    """رقم‌های متن را به واژه تبدیل می‌کند (جداکنندهٔ هزارگان برداشته می‌شود)."""
    text = re.sub("(?<=[0-9])[,،٬](?=[0-9]{3})", "", str(text or "").translate(_DIGITS))
    return re.sub("[0-9]{1,9}", lambda m: " " + number_words(int(m.group(0))) + " ", text)


def _words(text):
    """واژه‌های متن بی نشانه و نیم‌فاصله، به همان ترتیب. خروجی: [(واژهٔ نوشته‌شده، کلیدِ آوایی)]؛ «ه»ِ بی‌صدا در کلید با _SOFT می‌آید."""
    out = []
    for m in _WORD.finditer(_DROP.sub("", _SILENT_H.sub(_SOFT, _spell(text).replace("می\u200c", "می").replace("نمی\u200c", "نمی")))):
        w = m.group(0).lower().replace(_SOFT, "ه")
        key = _SAME.get(w) or m.group(0).lower()
        key = key.translate(_FOLD)
        key = re.sub("خوا", "خا", key)                 # «خواب» = خاب
        key = re.sub("(.)\\1+", r"\1", key)
        if key:
            out.append((w, key))
    return out


def sound(text):
    """زنجیرهٔ آواییِ متن، بی فاصله. ورودی/خروجی: str."""
    return "".join(k for _w, k in _words(text)).replace(_SOFT, "ه")


def _align(a, b):
    """هم‌ترازیِ دو رشته با کمترین ویرایش. خروجی: (فاصله، برای هر نویسهٔ a شمارهٔ نویسهٔ جفتش در b یا None)."""
    n, m = len(a), len(b)
    dp = [list(range(m + 1))] + [[i] + [0] * m for i in range(1, n + 1)]
    for i in range(1, n + 1):
        row, up = dp[i], dp[i - 1]
        for j in range(1, m + 1):
            row[j] = min(up[j] + 1, row[j - 1] + 1, up[j - 1] + (a[i - 1] != b[j - 1]))
    pair, i, j = [None] * n, n, m
    while i and j:
        if dp[i][j] == dp[i - 1][j - 1] + (a[i - 1] != b[j - 1]):
            if a[i - 1] == b[j - 1]:
                pair[i - 1] = j - 1
            i, j = i - 1, j - 1
        elif dp[i][j] == dp[i - 1][j] + 1:
            i -= 1
        else:
            j -= 1
    return dp[n][m], pair


def compare(want, heard):
    """چیزی که باید گفته می‌شد در برابرِ چیزی که شنیده شد. خروجی: {"score": ۰..۱، "wrong": [واژه]}؛ متنِ خالی ⇒ نمرهٔ ۱."""
    words = _words(want)
    keys = "".join(k for _w, k in words)
    a, b = keys.replace(_SOFT, "ه"), sound(heard)
    if not a:
        return {"score": 1.0, "wrong": []}
    dist, pair = _align(a, b)
    soft = {i for i, c in enumerate(keys) if c == _SOFT} | {m.start() for m in _FADES.finditer(a)}
    hit, at = [x is not None for x in pair], 0
    for _w, key in words[:-1]:
        at += len(key)
        if a[at - 1] == a[at] != "ه":                 # «خودت تحویل»: دو «ت»ِ کنارِ هم در گفتار یکی است
            hit[at - 1] = hit[at] = hit[at - 1] or hit[at]
    wrong, at = [], 0
    for w, key in words:
        got = [(hit[k], a[k]) for k in range(at, at + len(key)) if hit[k] or k not in soft]
        at += len(key)
        # مصوتِ بلند را تشخیصِ گفتار گاهی جا می‌اندازد؛ همخوانِ عوض‌شده («کاشی» به‌جای «کافی») واژهٔ دیگری است
        firm = [g for g, c in got if c not in "اوی"]
        if len(got) >= 3 and (sum(g for g, _c in got) / len(got) < WORD_OK or (firm and sum(firm) / len(firm) < FIRM_OK)):
            wrong.append(w)
    return {"score": round(max(0.0, 1.0 - dist / max(len(a), len(b), 1)), 3), "wrong": wrong}


class Ear:
    """تشخیصِ گفتارِ ماندگار: `hear(path)` متنِ شنیده‌شده را می‌دهد. مدل با اولین جمله بار می‌شود و پس از `idle_s` ثانیه بی‌کاری فرایند بسته می‌شود."""

    def __init__(self, command, env=None, cwd=None, idle_s=75, start_s=180, hear_s=90):
        """command: تابعی که فهرستِ فرمانِ کارگر را می‌دهد (یا None اگر نصب نیست). بقیه: محیط، پوشه، زمان‌ها به ثانیه."""
        self.command, self.env, self.cwd = command, env, cwd
        self.idle_s, self.start_s, self.hear_s = idle_s, start_s, hear_s
        self.proc, self.used, self.lock, self.lines = None, 0.0, threading.Lock(), []
        self.fresh = threading.Condition()

    def available(self):
        """آیا موتورِ شنیدن روی این سیستم نصب است؟"""
        try:
            return bool(self.command())
        except Exception:  # noqa: BLE001
            return False

    def _pump(self, proc):
        """خط‌های خروجیِ کارگر را می‌خواند."""
        for line in proc.stdout:
            if line.startswith(("READY", "HEARD ")):
                with self.fresh:
                    self.lines.append(line.rstrip("\n"))
                    self.fresh.notify_all()
        with self.fresh:
            self.fresh.notify_all()

    def _wait(self, seconds):
        """خطِ بعدی یا None (مهلت/مرگِ فرایند)."""
        end = time.time() + seconds
        with self.fresh:
            while not self.lines:
                left = end - time.time()
                if left <= 0 or self.proc is None or (self.proc.poll() is not None and not self.lines):
                    return None
                self.fresh.wait(min(1.0, left))
            return self.lines.pop(0)

    def _start(self):
        """کارگر را بالا می‌آورد و منتظرِ آماده شدنِ مدل می‌ماند. خروجی: bool."""
        cmd = self.command()
        if not cmd:
            return False
        env = self.env() if callable(self.env) else self.env
        self.lines = []
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, cwd=self.cwd,
                                     universal_newlines=True, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        threading.Thread(target=self._pump, args=(self.proc,), daemon=True, name="ear").start()
        if (self._wait(self.start_s) or "").startswith("READY"):
            threading.Thread(target=self._reap, args=(self.proc,), daemon=True, name="ear-idle").start()
            return True
        self.stop()
        return False

    def _reap(self, proc):
        """بی‌کاری ⇒ بستن، تا حافظهٔ کارت برای کارِ بعدی آزاد شود."""
        while proc.poll() is None:
            time.sleep(2)
            if time.time() - self.used > self.idle_s and self.lock.acquire(blocking=False):
                try:
                    if self.proc is proc and time.time() - self.used > self.idle_s:
                        self.stop()
                finally:
                    self.lock.release()

    def stop(self):
        """کارگر را می‌بندد (اگر روشن است)."""
        proc, self.proc = self.proc, None
        if proc is None:
            return
        if proc.poll() is None:
            proc.kill()
        try:
            proc.wait(10)
            proc.stdin.close()
        except (OSError, subprocess.SubprocessError):
            pass

    def _ask(self, question):
        """یک پرسش از کارگر (dict) و جوابش (dict)، یا None (نصب نیست، خراب شد، دیر کرد)."""
        with self.lock:
            self.used = time.time()
            try:
                if (self.proc is None or self.proc.poll() is not None) and not self._start():
                    return None
                self.lines = []
                self.proc.stdin.write(json.dumps(question, ensure_ascii=True) + "\n")
                self.proc.stdin.flush()
                line = self._wait(self.hear_s)
                if line is None:
                    self.stop()
                    return None
                row = json.loads(line[len("HEARD "):])
                return None if row.get("error") else row
            except (OSError, ValueError):
                self.stop()
                return None
            finally:
                self.used = time.time()

    def hear(self, path, language="fa"):
        """متنی که از فایلِ صدا شنیده می‌شود، یا None (نصب نیست، خراب شد، دیر کرد)."""
        row = self._ask({"file": str(path), "language": language})
        return None if row is None else str(row.get("text") or "")

    def clock(self, path, language="fa"):
        """زمانِ هر واژهٔ یک ضبط برای زیرنویس: [{"w": واژه، "s": شروع، "e": پایان}] به ثانیه؛ نشد ⇒ [] (زیرنویس مثلِ پیش زمان را برآورد می‌کند)."""
        row = self._ask({"file": str(path), "language": language, "words": True}) or {}
        return [w for w in row.get("words") or [] if isinstance(w, dict) and w.get("w")]


def word_error(heard, want):
    """سهمِ واژه‌هایی که درست شنیده نشد (۰ = همه درست، ۱ = هیچ‌کدام)؛ None یعنی شنیدن ممکن نبود."""
    if not heard or heard.get("score") is None:
        return None
    return round(min(1.0, len(heard.get("wrong") or []) / max(1, len(_words(want)))), 3)


def person_strength(take=None):
    """قدرتِ لایهٔ فارسی برای صدای یک شخص. take: برداشتِ چندم (از ۰)؛ None یعنی کسی گوش نمی‌دهد و همان یک برداشت می‌ماند."""
    return PERSON_ONCE if take is None else PERSON_TAKES[min(max(0, int(take)), len(PERSON_TAKES) - 1)]


def speak_checked(say, hear, want, out, *, texts, seed=None, takes=3, good=GOOD, progress=None, clock=None):
    """بگو، بشنو، و اگر واژه‌ای غلط بود دوباره بگو؛ بهترین برداشت در `out` می‌ماند.

    say(text, seed, path): صدا را در path می‌سازد. hear(path): متنِ شنیده‌شده یا None. want: متنی که باید شنیده شود (بی اعراب).
    texts: نوشته‌های ممکنِ همین جمله برای موتور، به ترتیبِ ترجیح (با اعراب، بی اعراب)؛ هر برداشت یکی را می‌آزماید.
    clock(path): زمانِ واژه‌های برداشتی که ماند (`Ear.clock`)؛ جدا از شنیدن پرسیده می‌شود، چون شنیدنِ با زمان کمی کم‌دقت‌تر است. نتیجه در کلیدِ `words` می‌آید.
    خروجی: {"takes", "score", "wrong", "heard", "text"}؛ `score` = None یعنی شنیدن ممکن نبود و همان برداشتِ اول ماند."""
    texts = [t for i, t in enumerate(texts) if t and t not in texts[:i]] or [want]
    takes = max(1, min(MAX_TAKES, int(takes or 1)))
    best = None
    base, ext = os.path.splitext(out)
    for n in range(takes):
        path = out if n == 0 else "%s-take%d%s" % (base, n + 1, ext)
        text = texts[n % len(texts)]
        try:
            say(text, seed if n == 0 or seed is None else int(seed) + 101 * n, path)
        except Exception:
            if best is None:
                raise
            break                                     # برداشتِ سالمی داریم
        heard = hear(path)
        if heard is None:
            if best is None:
                return {"takes": 1, "score": None, "wrong": [], "heard": "", "text": text}
            break
        res = compare(want, heard)
        row = dict(res, heard=heard, text=text, path=path)
        if best is None or row["score"] > best["score"] + (BETTER if len(row["wrong"]) >= len(best["wrong"]) else 0.0):
            best = row
        if progress:
            progress(n + 1, res["score"])
        if best["score"] >= good and not best["wrong"]:
            break
    if best["path"] != out:
        os.replace(best["path"], out)
    for k in range(2, takes + 1):
        extra = "%s-take%d%s" % (base, k, ext)
        if os.path.isfile(extra):
            os.remove(extra)
    words = clock(out) if clock else []
    return {"takes": n + 1, "score": best["score"], "wrong": best["wrong"], "heard": best["heard"], "text": best["text"], **({"words": words} if words else {})}
