"""ابزارِ «افزودنِ توضیحِ فارسی به docstringِ انگلیسی» برای پایتون (فقط docstring؛ رفتارِ کد عوض نمی‌شود).

Docstring-only helper. It finds the classes / functions whose docstring has no Persian letter (English only, or no docstring at all) and, from a map file,
puts a Persian text FIRST in the docstring (an existing English text stays right below it; a def without a docstring gets a new one).
A checker that compares `ast.dump` after dropping docstrings (the project's own comment-only checker) proves that nothing else changed.

    python docs_fa_py.py scan  PATH [PATH ...]        list `path<TAB>key<TAB>line<TAB>first line` of every def without a Persian docstring (a folder = every .py inside)
    python docs_fa_py.py apply MAPFILE [--root DIR] [--dry]   add the Persian texts of a map file (paths are relative to --root, default: the current folder)

Map file (UTF-8, plain text, so Persian needs no escaping):
    @@ instai/core/example.py        starts the section of one file
    Foo: متن فارسیِ کلاس
    Foo.bar: متن فارسیِ متد
      خطِ ادامهٔ همان متن (با فاصله شروع می‌شود)
    helper#2: دومین تعریفِ هم‌نام (کلیدِ تکراری با #2، #3 ...)
    ## comment lines are ignored
A def whose docstring already has Persian is never touched; a one-line `def f(): return 1` without a docstring is reported and skipped.
"""
from __future__ import annotations

import ast
import os
import re
import sys

PERSIAN = re.compile(r"[؀-ۿ]")
NL = chr(10)
SKIP_DIRS = {".git", "node_modules", "__pycache__", "venv", ".venv", "dist", "build", "staticfiles", "static"}


def iter_defs(tree: ast.AST):
    """همهٔ class/defهای یک ماژول به‌صورتِ `(کلید، گره)`؛ کلیدِ هم‌نام‌ها `name#2`، `name#3` ... می‌شود (ترتیبِ منبع)."""
    seen: dict[str, int] = {}
    out = []

    def rec(node: ast.AST, prefix: str):
        """پیمایشِ بازگشتی؛ prefix نامِ کلاس/تابعِ دربرگیرنده است."""
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                q = prefix + ch.name
                seen[q] = seen.get(q, 0) + 1
                out.append((q if seen[q] == 1 else f"{q}#{seen[q]}", ch))
                rec(ch, q + ".")
            else:
                rec(ch, prefix)

    rec(tree, "")
    return out


def has_persian_doc(node: ast.AST) -> bool:
    """آیا docstringِ گره حرفِ فارسی دارد."""
    return bool(PERSIAN.search(ast.get_docstring(node) or ""))


def py_files(paths: list[str]) -> list[str]:
    """فایل‌های .py زیرِ مسیرها (پوشه‌های بی‌ربط کنار گذاشته می‌شوند)."""
    out: list[str] = []
    for p in paths:
        if os.path.isfile(p):
            out.append(p)
            continue
        for base, dirs, names in os.walk(p):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            out += [os.path.join(base, n) for n in sorted(names) if n.endswith(".py")]
    return out


def cmd_scan(paths: list[str]) -> int:
    """چاپِ defهایی که docstringِ فارسی ندارند؛ کدِ خروج ۱ اگر چنین چیزی هست."""
    bad = total = 0
    for f in py_files(paths):
        try:
            tree = ast.parse(open(f, encoding="utf-8").read())
        except (SyntaxError, UnicodeDecodeError):
            continue
        for key, node in iter_defs(tree):
            total += 1
            if not has_persian_doc(node):
                bad += 1
                first = (ast.get_docstring(node) or "(بدونِ docstring)").strip().split(NL)[0][:140]
                print(f"{f.replace(os.sep, '/')}\t{key}\t{node.lineno}\t{first}")
    print(f"defs: {total}; without a Persian docstring: {bad}", file=sys.stderr)
    return 1 if bad else 0


def parse_map(path: str) -> dict[str, dict[str, str]]:
    """خواندنِ فایلِ نقشه به `{مسیر: {کلید: متن}}`؛ خطِ ادامه با فاصله شروع می‌شود و با فاصله به خطِ قبل می‌چسبد."""
    out: dict[str, dict[str, str]] = {}
    cur: dict[str, str] | None = None
    last: str | None = None
    for raw in open(path, encoding="utf-8").read().split(NL):
        line = raw.rstrip(chr(13))
        if not line.strip() or line.startswith("##"):
            continue
        if line.startswith("@@ "):
            cur = out.setdefault(line[3:].strip().replace(chr(92), "/"), {})
            last = None
            continue
        if cur is None:
            raise SystemExit("map line outside a file section: " + line[:60])
        if line[0] in " \t":
            if last is None:
                raise SystemExit("continuation line without an entry: " + line[:60])
            cur[last] += " " + line.strip()
            continue
        m = re.match(r"^([A-Za-z_][\w.#]*)\s*:\s?(.*)$", line)
        if not m:
            raise SystemExit("bad map line: " + line[:60])
        last = m.group(1)
        cur[last] = m.group(2)
    return out


def _col(line: str, byte_col: int) -> int:
    """ستونِ بایتیِ ast را به ستونِ نویسه‌ای تبدیل می‌کند (خطِ حاوی فارسی)."""
    return len(line.encode("utf-8")[:byte_col].decode("utf-8", "ignore"))


def _safe(text: str) -> str:
    """متنِ فارسی را برای قرارگرفتن در docstring امن می‌کند (بدونِ بک‌اسلش و سه‌نقل‌قول)."""
    return text.replace(chr(92), "/").replace('"""', "'''").strip()


def edit_for(lines: list[str], node: ast.AST, fa: str):
    """یک ویرایش `(ردیفِ شروع، ستونِ شروع، ردیفِ پایان، ستونِ پایان، متنِ جدید)` یا None/پیامِ دلیلِ ردشدن (رشته)."""
    body0 = node.body[0]
    is_doc = isinstance(body0, ast.Expr) and isinstance(getattr(body0, "value", None), ast.Constant) and isinstance(body0.value.value, str)
    fa = _safe(fa)
    if not is_doc:
        if body0.lineno == node.lineno or lines[body0.lineno - 1][: _col(lines[body0.lineno - 1], body0.col_offset)].strip():
            return "one-line def without a docstring"
        indent = " " * _col(lines[body0.lineno - 1], body0.col_offset)
        return (body0.lineno - 1, 0, body0.lineno - 1, 0, f'{indent}"""{fa}"""{NL}')
    ln = body0.lineno - 1
    c0 = _col(lines[ln], body0.col_offset)
    indent = " " * c0
    seg = lines[ln][c0:]
    m = re.match(r"^([rRuU]?)(\"\"\"|\'\'\'|\"|\')", seg)
    if not m:
        return "docstring with an unsupported prefix"
    prefix, quote = m.group(1), m.group(2)
    fa_lines = (NL + indent).join(fa.split(NL))
    if len(quote) == 3:
        pos = c0 + len(prefix) + 3
        if seg[len(prefix) + 3 :] == "":  # `"""` و بعد خطِ بعد: متنِ فارسی روی خطِ بازشدن می‌نشیند و یک خطِ خالی می‌ماند
            return (ln, pos, ln, pos, fa_lines + NL)
        return (ln, pos, ln, pos, fa_lines + NL + NL + indent)
    # docstring تک‌نقل‌قولیِ یک‌خطی ⇒ سه‌نقل‌قولی با متنِ فارسی در بالا
    end_ln = body0.end_lineno - 1
    if end_ln != ln:
        return "multi-line single-quoted docstring"
    end_c = _col(lines[end_ln], body0.end_col_offset)
    inner = lines[ln][c0 + len(prefix) + 1 : end_c - 1]
    if inner.endswith('"') or '"""' in inner:
        return "single-quoted docstring ending with a quote"
    return (ln, c0, ln, end_c, f'{prefix}"""{fa_lines}{NL}{NL}{indent}{inner}"""')


def apply_file(path: str, entries: dict[str, str], dry: bool):
    """اعمالِ نقشهٔ یک فایل؛ برمی‌گرداند `(تعدادِ افزوده‌شده، کلیدهای بی‌جفت، [(کلید، دلیلِ ردشدن)])` و فایل را می‌نویسد (مگر dry)."""
    text = open(path, encoding="utf-8", newline="").read()
    crlf = "\r\n" in text
    lines = text.replace("\r\n", NL).split(NL)
    tree = ast.parse(NL.join(lines))
    nodes = dict(iter_defs(tree))
    edits, missing, skipped = [], [], []
    for key, fa in entries.items():
        node = nodes.get(key)
        if node is None:
            missing.append(key)
            continue
        if has_persian_doc(node):
            continue
        e = edit_for(lines, node, fa)
        if isinstance(e, str):
            skipped.append((key, e))
        else:
            edits.append(e)
    for sl, sc, el, ec, new in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        if sl == el:
            lines[sl] = lines[sl][:sc] + new + lines[sl][ec:]
        else:
            lines[sl : el + 1] = [lines[sl][:sc] + new + lines[el][ec:]]
    out = NL.join(lines)
    if crlf:
        out = out.replace(NL, "\r\n")
    if edits and not dry:
        compile(out, path, "exec")
        open(path, "w", encoding="utf-8", newline="").write(out)
    return len(edits), missing, skipped


def cmd_apply(mapfile: str, root: str, dry: bool) -> int:
    """اعمالِ همهٔ بخش‌های فایلِ نقشه؛ کلیدِ بی‌جفت یا ردشده گزارش می‌شود (کدِ خروج ۱)."""
    total, problems = 0, 0
    for rel, entries in parse_map(mapfile).items():
        p = os.path.join(root, rel)
        if not os.path.isfile(p):
            print("no such file:", rel)
            problems += 1
            continue
        n, miss, skip = apply_file(p, entries, dry)
        total += n
        for k in miss:
            print(f"no def matches: {rel}: {k}")
        for k, why in skip:
            print(f"skipped: {rel}: {k}: {why}")
        problems += len(miss) + len(skip)
    print(("would add " if dry else "added ") + f"{total} Persian docstrings; problems: {problems}")
    return 1 if problems else 0


def main() -> int:
    """نقطهٔ ورود: `scan` یا `apply`."""
    a = sys.argv[1:]
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if a[:1] == ["scan"] and len(a) > 1:
        return cmd_scan(a[1:])
    if a[:1] == ["apply"] and len(a) > 1:
        root = os.getcwd()
        if "--root" in a:
            root = a[a.index("--root") + 1]
        return cmd_apply(a[1], root, "--dry" in a)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
