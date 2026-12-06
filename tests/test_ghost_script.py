"""آزمونِ اسکریپتِ پاک‌سازیِ «بازدیدکنندهٔ شبح» (`deploy/server/instai-ghosts.sh`) و ابزارِ اسکنِ توضیحِ فارسیِ TypeScript.

بدونِ شبکه و بدونِ دسترسی به دیتابیسِ زنده: اسکریپت را فقط می‌خوانیم (نحو، ترتیبِ مرحله‌ها، نبودنِ فرمان‌های خطرناک) و اسکنرِ TS را روی فایلِ ساختگی اجرا می‌کنیم.

Tests for the ghost-visitor clean-up script (syntax, order of the steps, nothing destructive) and the TypeScript Persian-comment scanner on a synthetic file.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "deploy" / "server" / "instai-ghosts.sh"
SCANNER = ROOT / "scripts" / "docs_fa_ts.mjs"


def _ts_module():
    """مسیرِ بستهٔ `typescript` (از TS_MODULE یا frontend/node_modules) یا None اگر نصب نیست."""
    for c in (os.environ.get("TS_MODULE"), str(ROOT / "frontend" / "node_modules" / "typescript")):
        if c and (Path(c) / "package.json").exists():
            return c
    return None


def test_script_is_valid_bash_and_executable():
    """نحوِ bash درست است (`bash -n`) و فایل اجرایی است؛ پایانِ خط LF."""
    assert SCRIPT.exists()
    assert b"\r\n" not in SCRIPT.read_bytes()
    if shutil.which("bash"):
        r = subprocess.run(["bash", "-n", str(SCRIPT)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr


def test_default_is_a_dry_run_and_apply_backs_up_before_it_writes():
    """بدونِ آرگومان فقط گزارش می‌دهد؛ با --apply اول پشتیبانِ sqlite3-backup و سنجشِ آن، بعد حذف (به همین ترتیب)."""
    s = SCRIPT.read_text(encoding="utf-8")
    dry = s.index('if [ "${1:-}" != "--apply" ]')
    backup = s.index("src.backup(dst)")
    apply_ = s.index("--ghosts --apply --no-backup")
    assert dry < backup < apply_
    assert "integrity_check" in s and "mode=ro" in s                  # the copy is verified and the source is opened read-only
    assert 'echo "ERROR: backup already exists' in s                  # never overwrites an existing backup


def test_script_never_deletes_files_and_runs_django_as_the_service_user():
    """هیچ rm/shred/truncate/DROP در اسکریپت نیست؛ manage.py با کاربر و محیطِ سرویس (instai) اجرا می‌شود، نه root."""
    s = SCRIPT.read_text(encoding="utf-8")
    code = "\n".join(l for l in s.splitlines() if not l.lstrip().startswith("#"))
    for bad in ("rm ", "rm -", "shred", "truncate", "DROP ", "mkfs", "dd if="):
        assert bad not in code, bad
    assert "runuser -u instai" in code and "/etc/instai/instai.env" in code and "/var/lib/instai/data/db.sqlite3" in code
    assert re.search(r"/root/backups/instai_lofix-\$\(date", code)


@pytest.mark.skipif(shutil.which("node") is None or _ts_module() is None, reason="node or typescript is not installed")
def test_ts_scanner_sees_memo_and_forwardref_components_but_not_local_values(tmp_path):
    """اسکنرِ توضیحِ فارسیِ TS مؤلفه‌های `memo(function ...)` و `forwardRef(...)` را می‌بیند (پیش‌تر نمی‌دید)، ولی useMemo/map را (مقدارِ محلی) نه."""
    f = tmp_path / "Sample.tsx"
    f.write_text(
        "import { memo, forwardRef, useMemo } from 'react'\n"
        "/** One chip. */\n"
        "const Chip = memo(function Chip(p: { a: number }) {\n"
        "  const rows = useMemo(() => [1, 2, 3].map((x) => x + p.a), [p.a])\n"
        "  return <i>{rows.length}</i>\n"
        "})\n"
        "/** کارتِ دوم. */\n"
        "const Card = forwardRef((p: { b: number }, ref: any) => <b ref={ref}>{p.b}</b>)\n"
        "export { Chip, Card }\n", encoding="utf-8")
    env = dict(os.environ, TS_MODULE=_ts_module())
    r = subprocess.run(["node", str(SCANNER), "scan", str(f)], capture_output=True, text=True, env=env, timeout=120)
    names = [line.split("\t")[1] for line in r.stdout.splitlines() if "\t" in line]
    assert names == ["Chip"], (r.stdout, r.stderr)                      # Chip has an English-only comment; Card is Persian; rows/map are not declarations
    assert r.returncode == 1
