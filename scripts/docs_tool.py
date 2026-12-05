"""ابزار مستندسازی (فقط کامنت و docstring): فهرستِ بی‌مستندها، نمای فشردهٔ کد، و درج مستندات از روی یک فایلِ نقشه.

Documentation helper. It NEVER changes behaviour: it only inserts docstrings (Python) or comment lines (.bat / .ps1 / .css / .py fallback).
`scripts/check_comments_only.py` proves that afterwards.

    python scripts/docs_tool.py missing  [PATH ...]        which files/functions still have no docstring (default: every tracked .py)
    python scripts/docs_tool.py skeleton PATH ...          compact view of the undocumented functions (what an author reads before writing)
    python scripts/docs_tool.py apply MAPFILE [--dry]      insert the texts of a map file
    python scripts/docs_tool.py keys PATH ...              print the map keys of every class/function of a file

Map file (plain text, so Persian needs no escaping):
    @@ instai/core/example.py            starts the section of one file
    __module__: متن docstring ماژول          the module docstring (a module that already has one gets the new text ABOVE the old text)
    Foo: متن docstring کلاس
    Foo.bar: متن docstring متد
      خط دوم همان متن (خطِ ادامه با فاصله شروع می‌شود)
    helper#2: دومین تعریفِ هم‌نام (کلید تکراری با #2، #3 ...)
    ## comment lines are ignored
Keys come from `keys` / `skeleton`. A def that already has a docstring is never touched. For .bat the key is __file__ (REM lines, ASCII only).
"""
from __future__ import annotations

import argparse
import ast
import bisect
import io
import os
import re
import subprocess
import sys
import textwrap
import tokenize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# modules whose __doc__ is used at run time (argparse description / usage text): their docstring is frozen, the new text goes into # comments
FROZEN_DOCS = {"scripts/gen_cover_fonts.py", "instai/motion_plan/selftest.py"}
WIDTH = 150
NL = chr(10)


# ---------------------------------------------------------------- reading the map file

def parse_map(path: str) -> dict[str, dict[str, str]]:
    """فایلِ نقشه را به `{مسیرِ نسبی: {کلید: متن}}` می‌خواند.

    Read a map file into {relative path: {key: text}}; continuation lines (they start with a space) are joined with newlines."""
    out: dict[str, dict[str, str]] = {}
    cur: dict[str, str] | None = None
    last: str | None = None
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.rstrip(NL).rstrip(chr(13))
            if not line.strip() or line.startswith("##"):
                continue
            if line.startswith("@@ "):
                cur = out.setdefault(line[3:].strip().replace(chr(92), "/"), {})
                last = None
                continue
            if cur is None:
                raise SystemExit(f"map line outside a file section: {line[:60]}")
            if line[0] in " \t":
                if last is None:
                    raise SystemExit(f"continuation line without an entry: {line[:60]}")
                cur[last] += NL + line.strip()
                continue
            m = re.match(r"^([A-Za-z_][\w.#]*)\s*:\s?(.*)$", line)
            if not m:
                raise SystemExit(f"bad map line: {line[:80]}")
            last = m.group(1)
            cur[last] = m.group(2).strip()
    return out


# ---------------------------------------------------------------- Python structure

def iter_defs(tree: ast.AST):
    """برای هر کلاس/تابع (تودرتو به‌صورتِ Outer.inner) `(کلید، گره)` می‌دهد.

    Yield (key, node) for every class / function (nested ones as Outer.inner; a repeated name gets #2, #3 ...)."""
    seen: dict[str, int] = {}

    def rec(node: ast.AST, prefix: str):
        """پیمایشِ بازگشتیِ درخت: برای هر کلاس/تابع کلید و گره را می‌دهد و درونِ آن‌ها (با پیشوندِ نام) ادامه می‌دهد."""
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                q = prefix + child.name
                seen[q] = seen.get(q, 0) + 1
                key = q if seen[q] == 1 else f"{q}#{seen[q]}"
                yield key, child
                yield from rec(child, q + ".")
            else:
                yield from rec(child, prefix)

    yield from rec(tree, "")


def tracked_files(patterns: list[str] | None = None) -> list[str]:
    """فایل‌های ردیابی‌شدهٔ git (مسیر نسبی)، اختیاراً محدود به چند پوشه / الگو.

    Files tracked by git (relative paths), optionally limited to some folders / globs."""
    out = subprocess.check_output(["git", "ls-files", "-z"] + (patterns or []), cwd=ROOT).decode("utf-8").split(chr(0))
    return [p for p in out if p]


def py_targets(paths: list[str]) -> list[str]:
    """پوشه‌ها / فایل‌ها را به فایل‌های .pyِ ردیابی‌شدهٔ زیرشان بسط می‌دهد (پیش‌فرض: همه).

    Expand folders / files into the tracked .py files below them (default: all of them)."""
    if not paths:
        return [p for p in tracked_files() if p.endswith(".py")]
    out: list[str] = []
    for p in paths:
        p = p.replace(chr(92), "/").rstrip("/")
        if p.endswith(".py"):
            out.append(p)
        else:
            out += [f for f in tracked_files([p]) if f.endswith(".py")]
    return sorted(dict.fromkeys(out))


def read_text(rel: str) -> str:
    """یک فایلِ منبع را به‌صورتِ متن می‌خواند (UTF-8، پایانِ خط دست‌نخورده).

    Read a source file as text (UTF-8, line endings untouched)."""
    with open(os.path.join(ROOT, rel), encoding="utf-8", newline="") as f:
        return f.read()


# ---------------------------------------------------------------- missing / keys / skeleton

def cmd_missing(paths: list[str]) -> int:
    """فایل‌های بدونِ docstringِ ماژول و تابع/کلاس‌های بدونِ docstring را با جمع‌ها در هر پوشهٔ بالا چاپ می‌کند.

    Print the files without a module docstring and the functions / classes without one, then totals per top folder."""
    total = nofn = nomod = 0
    per: dict[str, list[int]] = {}
    for rel in py_targets(paths):
        tree = ast.parse(read_text(rel))
        mod_missing = ast.get_docstring(tree) is None
        miss = [k for k, n in iter_defs(tree) if ast.get_docstring(n) is None]
        n_defs = sum(1 for _ in iter_defs(tree))
        total += n_defs
        nofn += len(miss)
        nomod += mod_missing
        top = "/".join(rel.split("/")[:2])
        a = per.setdefault(top, [0, 0, 0])
        a[0] += mod_missing
        a[1] += len(miss)
        a[2] += n_defs
        if mod_missing or miss:
            print(f"{rel}: module={'NO' if mod_missing else 'ok'} missing={len(miss)}/{n_defs}")
    print(f"--- {nomod} modules without docstring; {nofn}/{total} defs without docstring")
    for k, v in sorted(per.items()):
        if v[0] or v[1]:
            print(f"    {k}: modules {v[0]}, defs {v[1]}/{v[2]}")
    return 0


def cmd_keys(paths: list[str]) -> int:
    """`key line (doc|NODOC)` هر تعریفِ فایل‌های داده‌شده را چاپ می‌کند.

    Print `key  line  (doc|NODOC)` for every def of the given files."""
    for rel in py_targets(paths):
        tree = ast.parse(read_text(rel))
        print(f"@@ {rel}")
        for k, n in iter_defs(tree):
            print(f"  {k}  L{n.lineno}  {'doc' if ast.get_docstring(n) else 'NODOC'}")
    return 0


def _clip(s: str, n: int) -> str:
    """یک خط را برای نمای فشرده کوتاه می‌کند.

    Shorten a line for the compact view."""
    s = s.rstrip()
    return s if len(s) <= n else s[: n - 1] + "…"


def _walk_no_defs(node: ast.AST):
    """بدنهٔ یک تابع را بدونِ ورود به تابع/کلاس‌های تودرتو پیمایش می‌کند.

    Walk a function body without entering nested functions / classes."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        yield child
        yield from _walk_no_defs(child)


def cmd_skeleton(paths: list[str], body: int = 8, width: int = 118) -> int:
    """نمای فشردهٔ هر فایل را چاپ می‌کند.

    Print a compact view of each file: module header, every def with its docstring state, and the first lines of the undocumented ones."""
    for rel in py_targets(paths):
        src = read_text(rel)
        lines = src.split(NL)
        tree = ast.parse(src)
        mod = ast.get_docstring(tree)
        print(f"=== {rel} ({len(lines)} lines) module-doc: {'yes' if mod else 'NO'}")
        if mod:
            print("   > " + _clip(mod.split(NL)[0], 200))
        else:
            shown = 0
            for ln in lines[:40]:
                if ln.strip():
                    print("   | " + _clip(ln, width))
                    shown += 1
                if shown >= 14:
                    break
        consts = [ln for ln in lines if re.match(r"^[A-Z][A-Z0-9_]{2,}\s*[:=]", ln)]
        if consts:
            names = [re.match(r"^([A-Z][A-Z0-9_]*)", c).group(1) for c in consts[:24]]
            print("   consts: " + ", ".join(names) + (" …" if len(consts) > 24 else ""))
        documented = []
        routes = [re.sub(r"\s+", " ", ln.strip()) for ln in lines if re.match(r"^\s+(re_)?path\(", ln)]
        if routes:
            print("   routes: " + " ; ".join(r.replace("path(", "").rstrip(",)") for r in routes)[:1500])
        for key, n in iter_defs(tree):
            doc = ast.get_docstring(n)
            if doc:
                documented.append(key)
                continue
            first = n.body[0].lineno
            head_end = first - 1 if first > n.lineno else n.lineno
            head = _clip(" ".join(l.strip() for l in lines[n.lineno - 1: head_end]), width)
            decos = " ".join(_clip(lines[d.lineno - 1].strip(), 70) for d in n.decorator_list)
            print(f" L{n.lineno} [{key}] NODOC  " + (decos + "  " if decos else "") + head)
            child_lines = {c.lineno for c in ast.iter_child_nodes(n) if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
            start = n.body[0].lineno if n.body[0].lineno > n.lineno else n.lineno + 1
            end = n.end_lineno or n.lineno
            lim = 4 if isinstance(n, ast.ClassDef) else body
            shown = 0
            ln_no = start
            base = None
            while ln_no <= end and shown < lim:
                if ln_no in child_lines:
                    break
                t = lines[ln_no - 1]
                if t.strip():
                    ind = len(t) - len(t.lstrip())
                    base = ind if base is None else base
                    print("      " + " " * max(0, min(ind - base, 12)) + _clip(t.strip(), width))
                    shown += 1
                ln_no += 1
            if ln_no <= end and ln_no not in child_lines and not isinstance(n, ast.ClassDef):
                rest = [_clip(lines[r.lineno - 1].strip(), width) for r in _walk_no_defs(n) if isinstance(r, (ast.Return, ast.Raise)) and r.lineno >= ln_no]
                print(f"      … (+{end - ln_no + 1} lines)" + ("   later: " + " | ".join(rest[:3]) if rest else ""))
        if documented:
            print("   already documented: " + ", ".join(documented))
    return 0


# ---------------------------------------------------------------- rendering a docstring

def render_doc(text: str, indent: str) -> list[str]:
    """خط‌های docstring برای `text` در `indent` (خطِ تکیِ بلند شکسته می‌شود).

    Docstring lines for `text` at `indent` (a long single line is wrapped; backslashes switch to an r-string)."""
    text = text.strip(NL).strip()
    if '"""' in text or text.endswith('"'):
        raise ValueError("a docstring text may not contain three double quotes or end with a quote: " + text[:60])
    raw = "r" if chr(92) in text else ""
    parts = text.split(NL)
    if len(parts) == 1 and len(indent) + len(parts[0]) + 6 > WIDTH:
        parts = textwrap.wrap(parts[0], width=WIDTH - len(indent) - 3, break_long_words=False, break_on_hyphens=False) or parts
    if len(parts) == 1:
        return [f'{indent}{raw}"""{parts[0]}"""']
    out = [f'{indent}{raw}"""{parts[0]}']
    out += [(indent + p) if p else "" for p in parts[1:]]
    out.append(f'{indent}"""')
    return out


# ---------------------------------------------------------------- applying to Python

def _header_colon(tokens: list[tokenize.TokenInfo], starts: list[tuple[int, int]], node: ast.AST) -> int:
    """اندیسِ توکنِ `:` که سرایندِ یک def / class را می‌بندد (اولین دونقطهٔ بیرون از پرانتز).

    Index of the token `:` that ends the header of a def / class node (the first colon outside brackets)."""
    i = bisect.bisect_left(starts, (node.lineno, node.col_offset))
    depth = 0
    while i < len(tokens):
        t = tokens[i]
        if t.type == tokenize.OP:
            if t.string in "([{":
                depth += 1
            elif t.string in ")]}":
                depth -= 1
            elif t.string == ":" and depth == 0:
                return i
        i += 1
    raise ValueError("header colon not found")


def _comment_lines(text: str) -> list[str]:
    """`text` به‌صورتِ خط‌های کامنتِ `#`.

    `text` as # comment lines."""
    return ["# " + l if l else "#" for l in text.strip().split(NL)]


def apply_py(rel: str, entries: dict[str, str], dry: bool = False) -> tuple[int, list[str], list[str]]:
    """docstringِ `entries` را در یک فایلِ پایتون درج می‌کند.

    Insert the docstrings of `entries` into one Python file.

    Returns (how many were inserted, keys that match nothing, keys skipped because the def already has a docstring). Writes the file unless `dry`.
    """
    src = read_text(rel)
    crlf = chr(13) + NL in src
    if crlf:
        src = src.replace(chr(13) + NL, NL)
    tree = ast.parse(src)
    lines = src.split(NL)
    tokens = list(tokenize.generate_tokens(io.StringIO(src).readline))
    starts = [t.start for t in tokens]
    edits: list[tuple[int, int, list[str]]] = []  # lines[start:end] = new
    done = 0
    skipped: list[str] = []
    defs = dict(iter_defs(tree))
    unknown = [k for k in entries if k not in defs and k != "__module__"]

    for key, node in defs.items():
        if key not in entries:
            continue
        if ast.get_docstring(node) is not None:
            skipped.append(key)
            continue
        colon_i = _header_colon(tokens, starts, node)
        colon = tokens[colon_i]
        if tokens[colon_i + 1].type in (tokenize.NEWLINE, tokenize.COMMENT):
            body_line = lines[node.body[0].lineno - 1]
            indent = body_line[: len(body_line) - len(body_line.lstrip())]
            block = render_doc(entries[key], indent)
            if isinstance(node, ast.ClassDef) and lines[colon.start[0]].strip():
                block.append("")  # a blank line between a class docstring and its first member
            edits.append((colon.start[0], colon.start[0], block))  # right after the header's last line
        else:  # `def f(): return 1` on one line: split after the colon
            row = colon.start[0]
            text = lines[row - 1]
            def_line = lines[node.lineno - 1]
            ind = def_line[: len(def_line) - len(def_line.lstrip())] + "    "
            edits.append((row - 1, row, [text[: colon.end[1]]] + render_doc(entries[key], ind) + [ind + text[colon.end[1]:].lstrip()]))
        done += 1

    if "__module__" in entries:
        done += _module_doc(rel, tree, lines, entries["__module__"], edits)

    for start, end, new in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):  # a replacement and an insertion at the same line: replacement first
        lines[start:end] = new
    out = NL.join(lines)
    if crlf:
        out = out.replace(NL, chr(13) + NL)
    if not dry and done:
        with open(os.path.join(ROOT, rel), "w", encoding="utf-8", newline="") as f:
            f.write(out)
    return done, unknown, skipped


def _module_doc(rel: str, tree: ast.Module, lines: list[str], text: str, edits: list) -> int:
    """ویرایشِ docstringِ ماژول را در صف می‌گذارد.

    Queue the edit for the module docstring: a new docstring, the new text ABOVE an existing one, or # comments for a frozen module."""
    first = tree.body[0] if tree.body else None
    has_doc = bool(first and isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str))
    if not has_doc:
        at = 0
        while at < min(2, len(lines)) and (lines[at].startswith("#!") or re.match(r"^#.*coding[:=]", lines[at])):
            at += 1
        edits.append((at, at, render_doc(text, "")))
        return 1
    end = first.end_lineno or first.lineno
    old = first.value.value
    whole = first.col_offset == 0 and lines[end - 1][first.end_col_offset:].strip() == "" and lines[end - 1].rstrip().endswith(('"""', "'''", '"', "'"))
    if rel in FROZEN_DOCS or not whole or '"""' in old or old.endswith('"') or chr(13) in old:
        edits.append((end, end, _comment_lines(text)))
        return 1
    body = text.strip() + NL + NL + old
    parts = body.split(NL)
    new = [("r" if chr(92) in body else "") + '"""' + parts[0]] + parts[1:]
    new[-1] += '"""'
    edits.append((first.lineno - 1, end, new))
    return 1


# ---------------------------------------------------------------- .bat / .ps1 / .css files (header comment only)

def apply_header(rel: str, text: str, dry: bool = False) -> int:
    """یک کامنتِ سرفایل را در .bat (خط‌های REM بعد از `@echo off`)، .ps1 (خط‌های `#`) یا .css (بلوکِ `/* */`) درج می‌کند.

    Insert a header comment into a .bat (REM lines after @echo off), .ps1 (# lines) or .css (/* */ block) file."""
    path = os.path.join(ROOT, rel)
    with open(path, encoding="utf-8", newline="") as f:
        src = f.read()
    nl = chr(13) + NL if chr(13) + NL in src else NL
    body = src.replace(chr(13) + NL, NL).split(NL)
    text_lines = text.strip().split(NL)
    if rel.endswith(".bat"):
        for l in text_lines:
            if not re.fullmatch(r"[A-Za-z0-9 .,/_:'\-]*", l):
                raise ValueError(f"{rel}: a .bat comment must be plain ASCII (letters, digits, space . , / _ : ' -): {l!r}")
        block = ["REM " + l if l else "REM" for l in text_lines]
        at = 1 if body and body[0].strip().lower() == "@echo off" else 0
        body[at:at] = block
    elif rel.endswith(".ps1"):
        body[0:0] = ["# " + l if l else "#" for l in text_lines]
    elif rel.endswith(".css"):
        body[0:0] = ["/*"] + [" * " + l if l else " *" for l in text_lines] + [" */"]
    else:
        raise ValueError("unsupported header target: " + rel)
    if not dry:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(nl.join(body))
    return 1


def cmd_apply(mapfile: str, dry: bool) -> int:
    """هر بخشِ فایلِ یک فایلِ نقشه را اعمال می‌کند.

    Apply every file section of a map file; prints one line per file and returns 1 if a key was unknown."""
    bad = 0
    for rel, entries in parse_map(mapfile).items():
        if rel.endswith(".py"):
            done, unknown, skipped = apply_py(rel, entries, dry)
            msg = f"{rel}: inserted {done}"
            if unknown:
                msg += f"  UNKNOWN KEYS: {unknown}"
                bad = 1
            if skipped:
                msg += f"  (already documented: {skipped})"
            print(msg)
        elif rel.endswith((".bat", ".ps1", ".css")):
            print(f"{rel}: header {apply_header(rel, entries.get('__file__', ''), dry)}")
        else:
            print(f"{rel}: unsupported here (TypeScript/JS use scripts/docs_ts.mjs)")
            bad = 1
    return bad


def main() -> int:
    """نقطهٔ ورودِ خط‌فرمان.

    Command line entry point."""
    ap = argparse.ArgumentParser(description=__doc__.split(NL)[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("missing", "skeleton", "keys"):
        p = sub.add_parser(name)
        p.add_argument("paths", nargs="*")
        if name == "skeleton":
            p.add_argument("--body", type=int, default=8)
    p = sub.add_parser("apply")
    p.add_argument("mapfile")
    p.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if a.cmd == "missing":
        return cmd_missing(a.paths)
    if a.cmd == "keys":
        return cmd_keys(a.paths)
    if a.cmd == "skeleton":
        return cmd_skeleton(a.paths, a.body)
    return cmd_apply(a.mapfile, a.dry)


if __name__ == "__main__":
    sys.exit(main())
