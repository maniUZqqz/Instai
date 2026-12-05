"""آزمونِ ابزارِ `scripts/docs_fa_py.py` (افزودنِ docstringِ فارسی بالای docstringِ انگلیسی): با فایل‌های ساختگی ثابت می‌کند که فقط docstring عوض می‌شود
(AST بدونِ docstring یکی است)، متنِ انگلیسی می‌ماند، docstringِ فارسیِ موجود دست نمی‌خورد و موردهای غیرِ ممکن گزارش می‌شوند. بدونِ git و شبکه.

Tests of the Persian-docstring helper on tiny synthetic files.
"""
from __future__ import annotations

import ast
import importlib
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
tool = importlib.import_module("docs_fa_py")

SAMPLE = '''"""ماژول."""


def english():
    """Do a thing."""
    return 1


def multi():
    """
    Several lines.
    Second line.
    """
    return 2


def persian():
    """از قبل فارسی است."""
    return 3


def bare():
    return 4


def quoted():
    'single quoted'
    return 5


def one(): return 6


class Box:
    def method(self):  # noqa
        return 7
'''


def strip_docs(tree: ast.AST) -> str:
    """AST را بدونِ docstring‌ها به رشته برمی‌گرداند (برای سنجشِ «فقط docstring»)."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)) and node.body \
                and isinstance(node.body[0], ast.Expr) and isinstance(getattr(node.body[0], "value", None), ast.Constant) \
                and isinstance(node.body[0].value.value, str):
            node.body = node.body[1:] or [ast.Pass()]
    return ast.dump(tree)


def run(tmp_path, mapping: str):
    """نمونه و نقشه را می‌نویسد، apply را اجرا می‌کند و `(نتیجه، متنِ فایلِ جدید)` را برمی‌گرداند."""
    (tmp_path / "m.py").write_text(SAMPLE, encoding="utf-8")
    (tmp_path / "map.txt").write_text(mapping, encoding="utf-8")
    rc = tool.cmd_apply(str(tmp_path / "map.txt"), str(tmp_path), dry=False)
    return rc, (tmp_path / "m.py").read_text(encoding="utf-8")


def test_persian_goes_first_and_english_stays_and_the_ast_is_unchanged(tmp_path):
    """متنِ فارسی بالای docstringِ انگلیسی می‌نشیند، انگلیسی می‌ماند و جز docstring چیزی عوض نمی‌شود."""
    rc, new = run(tmp_path, "@@ m.py\nenglish: انجامِ یک کار.\nmulti: چند خطی\n  با ادامه.\nbare: بدونِ docstring بود.\nquoted: تک‌نقل‌قول.\nBox.method: متدِ جعبه.\n")
    assert rc == 0
    assert strip_docs(ast.parse(SAMPLE)) == strip_docs(ast.parse(new))
    tree = ast.parse(new)
    docs = {n.name: ast.get_docstring(n) for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    assert docs["english"].startswith("انجامِ یک کار.") and "Do a thing." in docs["english"]
    assert docs["multi"].startswith("چند خطی با ادامه.") and "Second line." in docs["multi"]
    assert docs["bare"] == "بدونِ docstring بود."
    assert docs["quoted"].startswith("تک‌نقل‌قول.") and "single quoted" in docs["quoted"]
    assert docs["method"] == "متدِ جعبه."


def test_an_existing_persian_docstring_is_never_touched(tmp_path):
    """docstringِ فارسیِ موجود را هرگز عوض نمی‌کند، حتی اگر در نقشه باشد."""
    rc, new = run(tmp_path, "@@ m.py\npersian: متنِ دیگر.\n")
    assert rc == 0 and new == SAMPLE


def test_problems_are_reported_and_nothing_else_breaks(tmp_path, capsys):
    """کلیدِ بی‌جفت و تابعِ یک‌خطیِ بدونِ docstring گزارش می‌شوند (کدِ خروج ۱) ولی بقیهٔ ورودی‌ها اعمال می‌شوند."""
    rc, new = run(tmp_path, "@@ m.py\nnothere: ناموجود\none: یک‌خطی\nenglish: فارسی.\n")
    out = capsys.readouterr().out
    assert rc == 1 and "no def matches" in out and "one-line def" in out
    assert "فارسی." in new and "def one(): return 6" in new


def test_scan_lists_defs_without_a_persian_docstring(tmp_path, capsys):
    """scan همهٔ defهای بدونِ docstringِ فارسی را چاپ می‌کند و با کدِ ۱ برمی‌گردد؛ بعد از apply کمتر می‌شوند."""
    (tmp_path / "m.py").write_text(SAMPLE, encoding="utf-8")
    assert tool.cmd_scan([str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "\tenglish\t" in out and "\tpersian\t" not in out and "\tBox.method\t" in out
