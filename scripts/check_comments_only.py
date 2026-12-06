"""اثبات «فقط کامنت»: هر فایلِ تغییرکرده را با نسخهٔ پایه می‌سنجد و ثابت می‌کند رفتارش عوض نشده است.

Proves that a change is COMMENTS / DOCSTRINGS ONLY (zero behaviour change), file by file.

    python scripts/check_comments_only.py [--base REV] [--revert] [--allow-new GLOB ...] [--ignore GLOB ...] [PATH ...]

For every changed file (git diff against REV, default HEAD, plus untracked files) the tool compares the OLD and the NEW text:
  .py                  ast.dump() of both after every docstring (module / class / function first-statement string) is removed - must be identical
  .ts .tsx .js .mjs    `esbuild --minify` output of both (comments are dropped by esbuild) - must be identical   (esbuild is found via --esbuild,
                       $ESBUILD, frontend/node_modules/.bin/esbuild, a sibling worktree's node_modules or PATH)
  .bat                 the lines that are not `REM ...` / `:: ...` must be identical, and every added line must be a plain-ASCII REM line
  .ps1                 the lines that are not `# ...` comments must be identical
  .css                 text with /* */ comments removed must be identical
Other files (.md .json .txt ...) are not code: they are listed as "other" and not judged. A file that does not exist in REV is "new": it fails
unless it matches an --allow-new pattern (the docs tools and their tests are allowed that way).
A file that FAILS is reported with the reason; with --revert it is restored from REV (git checkout REV -- file). Exit code 1 when anything failed.
"""
from __future__ import annotations

import argparse
import ast
import fnmatch
import glob
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS_EXT = {".ts": "ts", ".tsx": "tsx", ".js": "js", ".mjs": "js", ".jsx": "jsx", ".mts": "ts", ".cts": "ts"}
NL = chr(10)
CR = chr(13)


def git(*args: str, check: bool = True) -> bytes:
    """یک فرمانِ git را در ریشهٔ مخزن اجرا و بایت‌های stdout را برمی‌گرداند.

    Run a git command in the repo root and return its stdout bytes."""
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.decode('utf-8', 'replace')[:300]}")
    return r.stdout


# ---------------------------------------------------------------- Python

def py_fingerprint(src: str) -> str:
    """`ast.dump` یک ماژول بعد از برداشتنِ همهٔ docstringها (بدنهٔ تابع/کلاسی که خالی شود `pass` می‌گیرد).

    ast.dump of a module after all docstrings are removed (a function / class body that becomes empty gets a `pass`; an empty module stays empty)."""
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            b = node.body
            if b and isinstance(b[0], ast.Expr) and isinstance(b[0].value, ast.Constant) and isinstance(b[0].value.value, str):
                b.pop(0)
                if not b and not isinstance(node, ast.Module):
                    b.append(ast.Pass())
    return ast.dump(tree)


def check_py(old: str, new: str) -> str | None:
    """None اگر دو منبعِ پایتون فقط در docstring/کامنت فرق دارند، وگرنه دلیلش.

    None when the two Python sources differ only in docstrings / comments, else the reason."""
    try:
        a = py_fingerprint(old)
    except SyntaxError as e:  # the old file was not valid for this Python: nothing to prove against
        return f"old file does not parse here: {e}"
    try:
        b = py_fingerprint(new)
    except SyntaxError as e:
        return f"new file does not parse: {e}"
    return None if a == b else "the code (AST) differs outside docstrings"


# ---------------------------------------------------------------- JS / TS

def find_esbuild(explicit: str | None) -> str:
    """فایلِ esbuild را پیدا می‌کند (مسیرِ صریح، `$ESBUILD`، node_modulesِ همین مخزن، worktreeِ همسایه، PATH).

    Locate an esbuild binary (explicit path, $ESBUILD, this repo's node_modules, a sibling worktree's, PATH)."""
    cands = [explicit, os.environ.get("ESBUILD"), os.path.join(ROOT, "frontend", "node_modules", ".bin", "esbuild")]
    cands += sorted(glob.glob(os.path.join(os.path.dirname(ROOT), "*", "frontend", "node_modules", ".bin", "esbuild")))
    cands.append(shutil.which("esbuild"))
    for c in cands:
        if c and os.path.isfile(c):
            return c
    raise SystemExit("esbuild not found: pass --esbuild PATH or run `npm install` in frontend/")


def esbuild_min(esbuild: str, text: str, loader: str) -> str:
    """خروجیِ minifyشدهٔ یک متنِ منبع (کامنت‌ها جزوش نیستند).

    Minified output of one source text (comments are not part of it)."""
    r = subprocess.run([esbuild, f"--loader={loader}", "--minify", "--legal-comments=none", "--charset=utf8", "--log-level=error"],
                       input=text.encode("utf-8"), capture_output=True)
    if r.returncode != 0:
        raise ValueError(r.stderr.decode("utf-8", "replace")[:300])
    return r.stdout.decode("utf-8")


def check_js(esbuild: str, loader: str, old: str, new: str) -> str | None:
    """None اگر خروجیِ minifyشدهٔ esbuild برای هر دو منبع یکی است.

    None when esbuild's minified output of both sources is identical."""
    try:
        a = esbuild_min(esbuild, old, loader)
    except ValueError as e:
        return f"old file does not build: {e}"
    try:
        b = esbuild_min(esbuild, new, loader)
    except ValueError as e:
        return f"new file does not build: {e}"
    return None if a == b else "the minified output differs"


# ---------------------------------------------------------------- .bat / .ps1 / .css

BAT_REM = re.compile(r"^\s*(rem(\s.*)?|::.*)$", re.I)
BAT_ADDED_OK = re.compile(r"^REM( [A-Za-z0-9 .,/_:'\-]*)?$")


def _lines(text: str) -> list[str]:
    """خط‌ها بدونِ پایانِ خط.

    Lines without line endings."""
    return text.replace(CR + NL, NL).split(NL)


def check_bat(old: str, new: str) -> str | None:
    """برای .bat: خط‌های غیرِ کامنت باید یکی باشند و هر خطِ افزوده باید یک خطِ `REM`ِ ASCII باشد.

    .bat: the non-comment lines must be the same, and every added line must be a plain ASCII REM line."""
    o, n = _lines(old), _lines(new)
    if [l for l in o if not BAT_REM.match(l)] != [l for l in n if not BAT_REM.match(l)]:
        return "a non-comment line of the .bat file changed"
    oc = [l for l in o if BAT_REM.match(l)]
    for l in n:
        if BAT_REM.match(l) and l not in oc and not BAT_ADDED_OK.match(l):
            return f"an added comment is not plain ASCII REM text: {l[:60]!r}"
    if CR + NL in old and CR + NL not in new:
        return "line endings changed (the file must stay CRLF)"
    return None


def check_ps1(old: str, new: str) -> str | None:
    """برای .ps1: خط‌هایی که کاملاً کامنتِ `#` نیستند باید یکی باشند.

    .ps1: lines that are not whole-line # comments must be identical."""
    strip = lambda t: [l for l in _lines(t) if not l.lstrip().startswith("#")]  # noqa: E731
    return None if strip(old) == strip(new) else "a non-comment line of the .ps1 file changed"


def check_css(old: str, new: str) -> str | None:
    """برای .css: بعد از برداشتنِ کامنت‌های `/* */` یکی باشد.

    .css: identical once /* */ comments are removed."""
    strip = lambda t: re.sub(r"/\*.*?\*/", "", t, flags=re.S).replace(CR + NL, NL).strip()  # noqa: E731
    return None if strip(old) == strip(new) else "the CSS differs outside comments"


# ---------------------------------------------------------------- driver

def changed_files(base: str, paths: list[str]) -> list[str]:
    """فایل‌هایی که با `base` فرق دارند (تغییرهای ردیابی‌شده و فایل‌های ردیابی‌نشده)، در صورتِ دادنِ `paths` محدود به آن.

    Files that differ from `base` (tracked changes plus untracked files), limited to `paths` when given."""
    names = set(git("diff", "--name-only", "-z", base, "--", *paths).decode("utf-8").split(chr(0)))
    names |= set(git("ls-files", "--others", "--exclude-standard", "-z", "--", *paths).decode("utf-8").split(chr(0)))
    return sorted(n for n in names if n)


def old_text(base: str, rel: str) -> str | None:
    """محتوای `rel` در `base`، یا None اگر آنجا نبوده.

    Content of `rel` at `base`, or None when the file did not exist there."""
    r = subprocess.run(["git", "show", f"{base}:{rel}"], cwd=ROOT, capture_output=True)
    return r.stdout.decode("utf-8") if r.returncode == 0 else None


def main() -> int:
    """هر فایلِ تغییرکرده را بررسی می‌کند و نتیجه را چاپ می‌کند.

    Check every changed file; print PASS / FAIL lines and a summary; optionally revert the failures."""
    ap = argparse.ArgumentParser(description=__doc__.split(NL)[0])
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--base", default="HEAD")
    ap.add_argument("--revert", action="store_true", help="restore every failing file from --base")
    ap.add_argument("--allow-new", action="append", default=[], help="glob of files that may be new (not judged)")
    ap.add_argument("--ignore", action="append", default=[], help="glob of files that are not judged at all (the documentation tools themselves)")
    ap.add_argument("--esbuild")
    ap.add_argument("-q", "--quiet", action="store_true", help="print only failures and the summary")
    a = ap.parse_args()
    esbuild = None
    passed = failed = others = news = 0
    for rel in changed_files(a.base, a.paths):
        if any(fnmatch.fnmatch(rel, g) for g in a.ignore):
            continue
        path = os.path.join(ROOT, rel)
        ext = os.path.splitext(rel)[1].lower()
        if not os.path.isfile(path):
            print(f"GONE   {rel}  (deleted: not a comment-only change)")
            failed += 1
            continue
        old = old_text(a.base, rel)
        if old is None:
            if any(fnmatch.fnmatch(rel, g) for g in a.allow_new):
                news += 1
                print(f"NEW    {rel}")
            else:
                print(f"FAIL   {rel}  (new file)")
                failed += 1
            continue
        with open(path, encoding="utf-8", newline="") as f:
            new = f.read()
        if old == new:
            continue
        if ext == ".py":
            why = check_py(old, new)
        elif ext in JS_EXT:
            esbuild = esbuild or find_esbuild(a.esbuild)
            why = check_js(esbuild, JS_EXT[ext], old, new)
        elif ext == ".bat":
            why = check_bat(old, new)
        elif ext == ".ps1":
            why = check_ps1(old, new)
        elif ext == ".css":
            why = check_css(old, new)
        else:
            others += 1
            if not a.quiet:
                print(f"other  {rel}")
            continue
        if why is None:
            passed += 1
            if not a.quiet:
                print(f"PASS   {rel}")
        else:
            failed += 1
            print(f"FAIL   {rel}  ({why})")
            if a.revert:
                git("checkout", a.base, "--", rel)
                print(f"       reverted {rel}")
    print(f"--- comment-only check: {passed} pass, {failed} FAIL, {news} new, {others} other (not code)")
    return 1 if failed else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
