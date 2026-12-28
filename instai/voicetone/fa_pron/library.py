"""کتابخانهٔ بزرگِ تلفظ: ده‌ها هزار واژه در یک فایلِ sqlite روی سرور. توابع: `build`، `find`، کلاس: `Library`.

واژه‌نامهٔ دست‌چینِ خودمان (lexicon_data.py، حدودِ ۱٬۳۰۰ واژه) همیشه مقدم است؛ این کتابخانه فقط جای خالیِ آن را پر می‌کند
(`Dictionary(base=…)`، پایین‌ترین لایه). واژه‌ای که در منبع بیش از یک خوانش دارد («کرم»، «مرد») **وارد نمی‌شود**: تصمیمش با جمله است و
کارِ بخشِ هم‌نویسه‌هاست، نه یک فهرست.

فایل در حافظه بار نمی‌شود (هر پرسش یک خواندنِ چندده‌میکروثانیه‌ای با کش)؛ پس روی سرورِ ۴ گیگابایتی هم سنگینی نمی‌کند.
**مجوز:** منبعِ فعلی KaamelDict (GPL) است؛ خودِ فایلِ ساخته‌شده فقط روی سرورِ خودمان می‌ماند و وارد هیچ مخزنی نمی‌شود. در مخزن فقط این کد هست.

ساخت:  python -m …fa_pron.library build --csv KaamelDict.csv --freq fa_50k.txt --out DATA/pronunciation/library.sqlite3
پایتونِ خالص، بی Django؛ نسخهٔ InstAI همین فایل است.
"""
from __future__ import annotations

import ast
import csv
import os
import re
import sqlite3
import threading
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from . import phones as P
from .dictionary import ZWNJ, canon
from .vocalize import vocalize

#: نامِ فایل در پوشهٔ دادهٔ برنامه
FILENAME = "pronunciation/library.sqlite3"
#: وضعیتِ یک واژه: «» = از منبع؛ heard = ماشین شنید و درست بود؛ bad = شنیده شد و غلط بود (دیگر به کار نمی‌رود)
BAD = "bad"


class Library:
    """نمایِ فقط‌خواندنیِ فایل که مثلِ دیکشنری رفتار می‌کند (`in`، `[]`، `len`)؛ همان چیزی که `Dictionary(base=…)` می‌خواهد."""

    def __init__(self, path):
        """path: فایلِ sqlite. اگر نباشد یا خراب باشد کتابخانه خالی است و گفتار مثلِ قبل کار می‌کند."""
        self.path = str(path)
        self._local = threading.local()
        self.count = 0
        try:
            self.count = self._db().execute("SELECT COUNT(*) FROM words WHERE state != ?", (BAD,)).fetchone()[0]
        except sqlite3.Error:
            pass
        self.get = lru_cache(maxsize=20000)(self._get)

    def _db(self):
        """اتصالِ فقط‌خواندنیِ همین رشته."""
        con = getattr(self._local, "con", None)
        if con is None:
            con = sqlite3.connect(f"file:{Path(self.path).as_posix()}?mode=ro", uri=True, timeout=2)
            self._local.con = con
        return con

    def _get(self, word: str) -> str | None:
        """تلفظِ یک واژه یا None."""
        try:
            row = self._db().execute("SELECT pn FROM words WHERE word = ? AND state != ?", (word, BAD)).fetchone()
        except sqlite3.Error:
            return None
        return row[0] if row else None

    def __contains__(self, word):
        return self.get(word) is not None

    def __getitem__(self, word):
        pn = self.get(word)
        if pn is None:
            raise KeyError(word)
        return pn

    def __len__(self):
        return self.count


_OPEN: dict = {}


def find(path) -> Library | None:
    """کتابخانهٔ این فایل (یک بار باز و تا عوض نشدنِ فایل نگه داشته می‌شود)؛ None اگر فایل نیست."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    key, stamp = str(path), (st.st_mtime_ns, st.st_size)
    hit = _OPEN.get(key)
    if hit is None or hit[0] != stamp:
        hit = (stamp, Library(path))
        _OPEN[key] = hit
    return hit[1] if hit[1].count else None


def _same(pn: str) -> str:
    """کلیدِ «همان خوانش»: بی تشدید، بی همزهٔ آغازین؛ دو شکلِ نوشتاریِ یک تلفظ یکی حساب می‌شوند."""
    out: list[str] = []
    for x in P.parse(pn):
        if x == P.STRESS or (out and out[-1] == x and x in P.CONSONANTS):
            continue
        out += ["o", "v"] if x == "ow" else [x]
    return "".join(out[1:] if out[:1] == ["'"] else out).replace("'", "")


def read_kaamel(path) -> dict[str, list[str]]:
    """فایلِ KaamelDict ⇐ {واژه: [تلفظ‌های معتبر]} با نشانه‌های خودمان («?» آن‌جا همان ' ِ ماست)."""
    out: dict[str, list[str]] = defaultdict(list)
    with open(path, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            word = re.sub(ZWNJ + "+", ZWNJ, canon(row["grapheme"])).strip(ZWNJ)
            try:
                forms = ast.literal_eval(row["phoneme"])
            except (ValueError, SyntaxError):
                continue
            for form in forms:
                pn = "".join(form).replace("?", "'")
                if P.is_valid(pn) and pn not in out[word]:
                    out[word].append(pn)
    return out


def choose(word: str, forms: list[str]) -> str | None:
    """یک خوانشِ بی‌ابهام و هم‌تراز با املا، یا None (چندخوانشی، چندواژه‌ای، تک‌حرفی یا ناهمخوان با حرف‌ها)."""
    if len(word) < 2 or " " in word or not forms or len({_same(f) for f in forms}) != 1:
        return None
    good = [f for f in forms if vocalize(word, f) is not None]
    # شکلی که تشدید/همزه را نوشته کامل‌تر است
    return max(good, key=len) if good else None


def build(csv_path, out_path, freq_path=None) -> dict:
    """فایلِ کتابخانه را از نو می‌سازد (اتمی). وضعیتِ شنیده‌شدهٔ واژه‌هایی که تلفظشان عوض نشده می‌ماند. برمی‌گرداند: شمارش‌ها."""
    freq: dict[str, int] = {}
    if freq_path:
        with open(freq_path, encoding="utf-8") as fh:
            for line in fh:
                w, _, n = line.strip().rpartition(" ")
                if w and n.isdigit():
                    freq[canon(w)] = max(freq.get(canon(w), 0), int(n))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    old: dict[str, tuple] = {}
    if out_path.is_file():
        con = sqlite3.connect(out_path)
        old = {w: (pn, st) for w, pn, st in con.execute("SELECT word, pn, state FROM words WHERE state != ''")}
        con.close()
    src = read_kaamel(csv_path)
    rows, skipped = [], 0
    for word, forms in src.items():
        pn = choose(word, forms)
        if pn is None:
            skipped += 1
            continue
        keep = old.get(word)
        rows.append((word, pn, freq.get(word, 0), "kaamel", keep[1] if keep and keep[0] == pn else ""))
    tmp = out_path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.execute("CREATE TABLE words (word TEXT PRIMARY KEY, pn TEXT NOT NULL, freq INTEGER NOT NULL DEFAULT 0, src TEXT NOT NULL DEFAULT '', "
                "state TEXT NOT NULL DEFAULT '') WITHOUT ROWID")
    con.executemany("INSERT INTO words VALUES (?,?,?,?,?)", rows)
    con.execute("CREATE INDEX words_freq ON words (freq DESC)")
    con.commit()
    con.close()
    os.replace(tmp, out_path)
    common = sum(1 for r in rows if r[2])
    return {"words": len(rows), "common": common, "ambiguous_or_bad": skipped, "source": len(src)}


def mark(path, word: str, state: str) -> bool:
    """نتیجهٔ شنیدن را برای یک واژه می‌نویسد (heard / bad / «»)."""
    con = sqlite3.connect(path, timeout=10)
    try:
        n = con.execute("UPDATE words SET state = ? WHERE word = ?", (state, canon(word))).rowcount
        con.commit()
        return bool(n)
    finally:
        con.close()


def main(argv=None) -> int:
    """خطِ فرمان: build یا get."""
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--csv", required=True)
    b.add_argument("--freq")
    b.add_argument("--out", required=True)
    g = sub.add_parser("get")
    g.add_argument("--file", required=True)
    g.add_argument("word", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        print(build(a.csv, a.out, a.freq))
    else:
        lib = Library(a.file)
        for w in a.word:
            print(w, lib.get(canon(w)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
