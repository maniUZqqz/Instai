"""آزمونی که «حالتِ سرور» (سبک + کنترل بازدید) را در یک فرایندِ pytestِ جدا اجرا می‌کند: تنظیماتِ Django یک بار خوانده می‌شود، پس برای روشن کردنِ دو متغیرِ
`INSTAI_LIGHT_MODE` و `INSTAI_INSIGHT` باید فرایندِ تازه ساخت. اگر بستهٔ `nm_insight` نصب نباشد (`pip install -r requirements-server.txt`) رد می‌شود.
خودِ آزمون‌ها در `tests/server_mode/` هستند.

Runs tests/server_mode in a child pytest with the two switches on (skipped when nm_insight is not installed)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("nm_insight", reason="pip install -r requirements-server.txt")
ROOT = Path(__file__).resolve().parents[1]


def test_server_mode_suite_passes_in_its_own_process():
    """همهٔ آزمون‌های `tests/server_mode` در حالتِ سرور سبزند (خروجیِ فرایندِ فرزند در پیامِ شکست می‌آید)."""
    env = dict(os.environ, INSTAI_LIGHT_MODE="1", INSTAI_INSIGHT="1")
    env.pop("INSTAI_DATA_DIR", None)       # the child's conftest makes its own temporary data folder
    p = subprocess.run([sys.executable, "-m", "pytest", "tests/server_mode", "-q", "-p", "no:cacheprovider"],
                       cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=1500)
    tail = (p.stdout or "")[-3500:] + (p.stderr or "")[-1500:]
    assert p.returncode == 0, tail
    assert " passed" in p.stdout and " failed" not in p.stdout, tail
