"""آزمونِ ابزارهای مستندسازی (`scripts/docs_tool.py`، `scripts/check_comments_only.py`، `scripts/gen_files_doc.py`): با فایل‌های ساختگیِ کوچک
ثابت می‌کند که درجِ docstring رفتارِ کد را عوض نمی‌کند و بازرسِ «فقط کامنت» هر تغییرِ واقعیِ کد را می‌گیرد. بدونِ git و بدونِ شبکه.

Tests of the documentation tools on tiny synthetic files: inserting docstrings never changes the AST, and the comment-only checker catches every real change.
"""
from __future__ import annotations

import ast
import importlib
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
docs_tool = importlib.import_module("docs_tool")
checker = importlib.import_module("check_comments_only")
files_doc = importlib.import_module("gen_files_doc")

SAMPLE = '''import os


def plain(x):
    return x + 1


def one_liner(x): return x * 2


class Box:
    value = 1

    def method(self):
        # a comment first
        return self.value

    def other(self,
              a,
              b=2):
        return a + b
'''


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    """یک «ریشهٔ مخزنِ» موقت که docs_tool می‌خواند و می‌نویسد.

    A temporary 'repo root' that docs_tool reads and writes."""
    monkeypatch.setattr(docs_tool, "ROOT", str(tmp_path))
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "m.py").write_text(SAMPLE, encoding="utf-8")
    return tmp_path


def test_parse_map_joins_continuation_lines_and_ignores_comments(tmp_path):
    """متنِ فارسی به فرار نیاز ندارد؛ خطِ ادامه می‌چسبد و کامنت‌ها نادیده‌اند.

    Persian text needs no escaping; a line that starts with a space continues the previous entry."""
    m = tmp_path / "map.txt"
    m.write_text("## comment\n@@ pkg/m.py\n__module__: خط اول\n  خط دوم\nBox.method: متد\n", encoding="utf-8")
    got = docs_tool.parse_map(str(m))
    assert got == {"pkg/m.py": {"__module__": "خط اول\nخط دوم", "Box.method": "متد"}}


def test_apply_inserts_docstrings_and_keeps_the_ast(repo):
    """هر نوع تعریف (ساده، یک‌خطی، کلاس، متد، امضای چندخطی، ماژول) docstring می‌گیرد و AST عوض نمی‌شود.

    Every kind of def (plain, one-liner, class, method, multi-line signature, module) gets its docstring; the code is the same."""
    m = repo / "map.txt"
    m.write_text("@@ pkg/m.py\n__module__: ماژول نمونه\nplain: تابع ساده\none_liner: تک‌خطی\nBox: کلاس\nBox.method: متد\nBox.other: متد چندخطی\n", encoding="utf-8")
    done, unknown, skipped = docs_tool.apply_py("pkg/m.py", docs_tool.parse_map(str(m))["pkg/m.py"])
    assert done == 6 and unknown == [] and skipped == []
    new = (repo / "pkg" / "m.py").read_text(encoding="utf-8")
    tree = ast.parse(new)
    assert ast.get_docstring(tree) == "ماژول نمونه"
    docs = {k: ast.get_docstring(n) for k, n in docs_tool.iter_defs(tree)}
    assert docs == {"plain": "تابع ساده", "one_liner": "تک‌خطی", "Box": "کلاس", "Box.method": "متد", "Box.other": "متد چندخطی"}
    assert checker.check_py(SAMPLE, new) is None, "docstrings only: the proof must pass"
    assert "class Box:\n    \"\"\"کلاس\"\"\"\n\n    value = 1" in new, "a blank line separates a class docstring from its first member"


def test_apply_never_touches_an_existing_docstring_and_reports_unknown_keys(repo):
    """تعریفی که docstring دارد رد می‌شود و کلیدِ ناشناخته گزارش می‌شود.

    A def that already has a docstring is skipped; a key that matches nothing is reported, not invented."""
    (repo / "pkg" / "m.py").write_text('def f():\n    """old"""\n    return 1\n', encoding="utf-8")
    done, unknown, skipped = docs_tool.apply_py("pkg/m.py", {"f": "new", "ghost": "x"})
    assert done == 0 and unknown == ["ghost"] and skipped == ["f"]
    assert (repo / "pkg" / "m.py").read_text(encoding="utf-8") == 'def f():\n    """old"""\n    return 1\n'


def test_a_module_that_has_a_docstring_gets_the_new_text_above_the_old_one(repo):
    """اصلِ انگلیسی می‌ماند (زیرِ متنِ فارسی).

    The English original stays (below the Persian text)."""
    (repo / "pkg" / "m.py").write_text('"""English original."""\nimport os\n', encoding="utf-8")
    docs_tool.apply_py("pkg/m.py", {"__module__": "متن فارسی"})
    doc = ast.get_docstring(ast.parse((repo / "pkg" / "m.py").read_text(encoding="utf-8")))
    assert doc.startswith("متن فارسی") and doc.endswith("English original.")


def test_a_frozen_module_keeps_its_docstring_and_gets_comments(repo, monkeypatch):
    """ماژولی که `__doc__`اش در زمانِ اجرا خوانده می‌شود (usageِ argparse) باید بایت‌به‌بایت بماند.

    A module whose __doc__ is used at run time (argparse usage) must keep it byte for byte: the Persian text goes into # comments."""
    monkeypatch.setattr(docs_tool, "FROZEN_DOCS", {"pkg/m.py"})
    (repo / "pkg" / "m.py").write_text('"""Usage text."""\nimport os\n', encoding="utf-8")
    docs_tool.apply_py("pkg/m.py", {"__module__": "توضیح فارسی"})
    new = (repo / "pkg" / "m.py").read_text(encoding="utf-8")
    assert new.startswith('"""Usage text."""\n# توضیح فارسی\nimport os')
    assert ast.get_docstring(ast.parse(new)) == "Usage text."


def test_render_doc_wraps_long_lines_and_rejects_triple_quotes():
    """خط‌های تکیِ بلند شکسته می‌شوند و سه‌نقل‌قول رد می‌شود.

    Long single lines are wrapped; text that would close the docstring is refused."""
    long = "کلمه " * 60
    lines = docs_tool.render_doc(long, "    ")
    assert len(lines) > 2 and lines[0].startswith('    """') and lines[-1] == '    """'
    with pytest.raises(ValueError):
        docs_tool.render_doc('bad """ text', "")


def test_checker_passes_docstring_and_comment_changes_but_catches_code_changes():
    """اثباتِ AST: docstring و کامنت می‌تواند عوض شود و هیچ چیزِ دیگری نه.

    The AST proof: docstrings and comments may change, nothing else may."""
    old = 'def f(x):\n    return x + 1\n'
    assert checker.check_py(old, '"""Mod."""\n\ndef f(x):\n    """Add one."""\n    # note\n    return x + 1\n') is None
    assert checker.check_py(old, 'def f(x):\n    return x + 2\n') is not None
    assert checker.check_py(old, 'def f(x, y=0):\n    return x + 1\n') is not None
    assert checker.check_py("", '"""Only a docstring."""\n') is None, "an empty module may gain a docstring"
    assert checker.check_py(old, "def f(x:\n") is not None, "a new file that does not parse fails"


def test_checker_bat_rules():
    """.bat: فقط خط‌های REMِ ASCIIِ ساده می‌توانند اضافه شوند.

    .bat: only plain-ASCII REM lines may be added; any other line must stay the same."""
    old = "@echo off\r\necho hi\r\n"
    assert checker.check_bat(old, "@echo off\r\nREM What this file does.\r\necho hi\r\n") is None
    assert checker.check_bat(old, "@echo off\r\necho changed\r\n") is not None
    assert checker.check_bat(old, "@echo off\r\nREM broken (parenthesis)\r\necho hi\r\n") is not None, "REM text must be plain ASCII without special characters"
    assert checker.check_bat(old, "@echo off\nREM ok\necho hi\n") is not None, "CRLF must be kept"


def test_checker_css_and_ps1_rules():
    """.css: فقط کامنت‌ها می‌توانند عوض شوند.

    .css: only comments may change; .ps1: only whole-line # comments."""
    assert checker.check_css("a { color: red }", "/* header */\na { color: red }") is None
    assert checker.check_css("a { color: red }", "a { color: blue }") is not None
    assert checker.check_ps1("$x = 1\n", "# note\n$x = 1\n") is None
    assert checker.check_ps1("$x = 1\n", "$x = 2\n") is not None


def test_header_comment_for_bat_is_ascii_only_and_goes_after_echo_off(repo):
    """`apply_header`: خط‌های REM بعد از `@echo off` و CRLF حفظ می‌شود.

    apply_header: REM lines after `@echo off`, CRLF kept; a non-ASCII text is refused (the Windows console garbles it)."""
    (repo / "t.bat").write_bytes(b"@echo off\r\necho hi\r\n")
    docs_tool.apply_header("t.bat", "Starts the thing.\nSecond line.")
    assert (repo / "t.bat").read_bytes() == b"@echo off\r\nREM Starts the thing.\r\nREM Second line.\r\necho hi\r\n"
    with pytest.raises(ValueError):
        docs_tool.apply_header("t.bat", "فارسی")


def test_files_doc_description_comes_from_the_persian_header(repo, monkeypatch):
    """gen_files_doc: بندِ اولِ فارسیِ docstringِ ماژول (بریده در پایانِ جمله) سطرِ آن فایل است.

    gen_files_doc: the first Persian paragraph of a module docstring (cut at a sentence end) is the file's line; an English-only file has none."""
    monkeypatch.setattr(files_doc, "ROOT", str(repo))
    (repo / "pkg" / "fa.py").write_text('"""این فایل کاری می‌کند. جملهٔ دوم.\n\nبند دوم."""\n', encoding="utf-8")
    (repo / "pkg" / "en.py").write_text('"""Only English."""\n', encoding="utf-8")
    assert files_doc.describe("pkg/fa.py") == "این فایل کاری می‌کند. جملهٔ دوم."
    assert files_doc.describe("pkg/en.py") == ""
    assert files_doc.first_paragraph("x " * 300).endswith("…")
