"""بستهٔ دانلودِ نگهبانِ ویدیو و دوربینِ عمق (`manifests/guard.json`): رایانه‌ای که NMarketing ندارد هم باید آن‌ها را داشته باشد.

The guard and the depth camera on a PC without NMarketing: same files as the engine asks for, an own Python environment, and found again afterwards."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

from instai.gpu import engines, guard

ROOT = Path(__file__).resolve().parents[1]
PACK = json.loads((ROOT / "manifests" / "guard.json").read_text(encoding="utf-8"))


@pytest.fixture
def dm(tmp_path, monkeypatch):
    """دانلودکننده با پوشه‌های آزمایشی، بی هیچ شبکه."""
    spec = importlib.util.spec_from_file_location("dm_guard", ROOT / "scripts" / "download_models.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "ROOT", str(tmp_path))
    monkeypatch.setattr(m, "MODELS", str(tmp_path / "models"))
    m._FOUND["value"] = {}
    return m


def fill(folder: Path, item: dict) -> None:
    """فایلی با همان اندازهٔ واقعی می‌سازد (بی آن‌که دیسک را پر کند)."""
    p = folder.joinpath(*item["dest"].replace("{MODELS}", "models").split("\\"))
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "wb") as f:
        f.truncate(item["size"])


def test_the_pack_holds_exactly_what_the_engines_look_for():
    """نام و اندازهٔ هر فایل همان است که نگهبان و دوربینِ عمق می‌خواهند."""
    have = {(it["dest"].split("\\")[1], it["dest"].split("\\")[-1], it["size"]) for it in PACK["items"] if it["kind"] == "file"}
    assert {*guard.MODEL_FILES, guard.HANDS_FILE} <= have
    assert engines.DEPTH_FILES[0][0] in {n for _, n, _ in have}
    assert all(len(it["sha256"]) == 64 and "/resolve/" in it["urls"][0] for it in PACK["items"] if it["kind"] == "file")      # one commit, one hash
    assert all(p["default"] and p["licence_verified"] for p in PACK["packages"].values())


def test_after_the_download_the_guard_finds_its_models(tmp_path, settings):
    """فایل‌هایی که InstAI خودش گرفته پیدا می‌شوند، حتی بی پوشهٔ NMarketing."""
    settings.BASE_DIR, settings.MODELS_DIR = tmp_path, tmp_path / "models"
    assert guard.find_models() is None
    for it in PACK["items"]:
        if it["kind"] == "file":
            fill(tmp_path, it)
    assert guard.find_models() == tmp_path / "models"
    assert engines._folder("multiangle", engines.DEPTH_FILES) == tmp_path / "models" / "multiangle"


def test_the_environment_is_made_once_and_the_next_mirror_is_asked_when_one_fails(dm, tmp_path, monkeypatch):
    """اگر مخزنِ اول جواب ندهد، سراغِ بعدی می‌رود؛ محیطِ کامل دوباره ساخته نمی‌شود."""
    import subprocess

    item = next(it for it in PACK["items"] if it["kind"] == "venv")
    folder, asked = tmp_path / "venvs" / "multiangle", []

    def run(cmd, **_kw):
        """جای ساختنِ واقعیِ محیط و pip."""
        if "venv" in cmd:
            py = Path(dm.venv_python(str(folder)))
            py.parent.mkdir(parents=True, exist_ok=True)
            py.write_bytes(b"")
            return 0
        asked.append(cmd[cmd.index("--index-url") + 1])
        if len(asked) == 1:
            return 1
        for name in item["modules"]:
            site = folder / "Lib" / "site-packages" / name
            site.mkdir(parents=True)
            (site / "__init__.py").write_text("")
        return 0

    monkeypatch.setattr(subprocess, "call", run)
    assert dm.is_installed(item) == (False, os.path.normpath(str(folder)))
    assert dm.install(item, None) is True
    assert asked == item["index_urls"][:2]
    assert dm.is_installed(item)[0] is True


def test_the_environment_of_nmarketing_is_used_as_it_is(dm, tmp_path):
    """اگر محیطِ NMarketing کامل باشد، همان شمرده می‌شود."""
    item = next(it for it in PACK["items"] if it["kind"] == "venv")
    home = tmp_path / "nm" / "venvs" / "multiangle"
    py = Path(dm.venv_python(str(home)))
    py.parent.mkdir(parents=True)
    py.write_bytes(b"")
    dm._FOUND["value"] = {"nm_homes": [str(tmp_path / "nm")]}
    assert dm.is_installed(item)[0] is False                       # the packages are not there yet
    for name in item["modules"]:
        site = home / "Lib" / "site-packages" / name
        site.mkdir(parents=True)
        (site / "__init__.py").write_text("")
    assert dm.is_installed(item) == (True, str(home))


@pytest.mark.parametrize("version", ["3.10", "3.11", "3.12", "3.13"])
@pytest.mark.parametrize("system", ["win32", "linux"])
def test_every_python_gets_exactly_one_onnxruntime(version, system):
    """آزمون: نسخهٔ ۱٫۲۴٫۴ برای پایتونِ ۳٫۱۰ منتشر نشده و نصبِ واقعی همان‌جا می‌ماند (۱۴۰۵/۱۰/۰۸)؛ هر پایتون دقیقاً یک نسخهٔ سازگار می‌گیرد."""
    from packaging.requirements import Requirement

    item = next(it for it in PACK["items"] if it["kind"] == "venv")
    mine = [r for r in map(Requirement, item["packages"]) if r.name.startswith("onnxruntime") and r.marker.evaluate({"python_version": version, "sys_platform": system})]
    assert len(mine) == 1 and not (version == "3.10" and "1.24.4" in str(mine[0].specifier))
