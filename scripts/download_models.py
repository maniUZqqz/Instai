#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""دانلودکنندهٔ InstAI: «یک» ابزار برای هر مدل/ابزاری که برنامه می‌تواند استفاده کند (فقط کتابخانهٔ استاندارد). مانیفست‌های `manifests/*.json` می‌گویند چه چیزی کجا برود؛ دانلودِ قابل‌ادامه با آینهٔ Hugging Face، بررسیِ sha256، «تکراری دانلود نشود» (فایلِ موجودِ ComfyUI/NMarketing با همان sha256 پیوندِ سخت می‌شود) و تأییدِ مجوز برای مدل‌های غیرتجاری. اجرا از `Download-Models.bat` یا از `ops/downloads.py`.

InstAI downloader: ONE tool for every model/tool InstAI can use. Python 3.10+ standard library only
(it must run before the virtual environment exists). Console text is English on purpose (Windows console garbles Persian).

Design adapted from Qasem processing-server/download_models.py (manifest driven, resumable, verified, mirrors, reuse of files
ComfyUI already has, nothing is ever deleted: a file that fails verification is renamed, not removed).

    Download-Models.bat                    the default set (asks once)
    Download-Models.bat --list             what would be downloaded, with sizes and what is already here
    Download-Models.bat --check            test every link without downloading
    Download-Models.bat --only wan22       one package or item id (comma separated, repeatable)
    Download-Models.bat --skip piper       leave a package out
    Download-Models.bat --all              also optional packages
    Download-Models.bat --status           JSON: installed/missing per package (no network)
    Download-Models.bat --hf-mirror https://hf-mirror.com
Manifests: manifests\*.json.  Log: data\logs\download-models.log.  Verification: a missing sha256 means "unverified" - the
computed hash is recorded in data\downloads\verified.json the first time (trust on first use) and checked afterwards.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.environ.get("INSTAI_DATA_DIR") or os.path.join(ROOT, "data")
MODELS = os.environ.get("INSTAI_MODELS_DIR") or os.path.join(ROOT, "models")
TOOLS = os.environ.get("INSTAI_TOOLS_DIR") or os.path.join(ROOT, "tools")
MANIFESTS = os.path.join(ROOT, "manifests")
LOG_DIR = os.path.join(DATA, "logs")
VERIFIED = os.path.join(DATA, "downloads", "verified.json")
HF = "https://huggingface.co"
HF_MIRROR = "https://hf-mirror.com"
UA = "InstAI-downloader/1.0"
CHUNK = 1 << 20


def log(msg: str = "") -> None:
    """یک خط را در لاگ و کنسول می‌نویسد."""
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:
        print(msg.encode("ascii", "replace").decode("ascii"), flush=True)
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(os.path.join(LOG_DIR, "download-models.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def human(n) -> str:
    """اندازهٔ بایت را به متنِ خوانا (MB/GB) درمی‌آورد."""
    if n is None:
        return "?"
    n = float(n)
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return ("%.0f %s" if u in ("B", "KB") else "%.2f %s") % (n, u)
        n /= 1024


# ------------------------------------------------------------------ manifests

def load_manifests() -> tuple[dict, list]:
    """همهٔ مانیفست‌ها را می‌خواند؛ (بسته‌ها، موردها)."""
    packages: dict[str, dict] = {}
    items: list[dict] = []
    for path in sorted(glob.glob(os.path.join(MANIFESTS, "*.json"))):
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
        for pid, p in m.get("packages", {}).items():
            packages[pid] = p if isinstance(p, dict) else {"title": p}
            packages[pid].setdefault("group", m.get("group", ""))
        for it in m.get("items", []):
            it.setdefault("group", m.get("group", ""))
            items.append(it)
    return packages, items


def _setting(key: str) -> str:
    """مقداری که از صفحهٔ تنظیمات ذخیره شده (در دیتابیس است و بدونِ Django خوانده می‌شود).

    A value saved from the Settings page (it lives in the database; read without Django)."""
    try:
        import sqlite3

        db = os.path.join(DATA, "db.sqlite3")
        if os.path.exists(db):
            row = sqlite3.connect(db).execute("select value from core_appsetting where key=?", (key,)).fetchone()
            if row and row[0]:
                return str(json.loads(row[0]))
    except Exception:  # noqa: BLE001
        pass
    return ""


_FOUND: dict = {}


def found() -> dict:
    """آنچه کشفِ مدل‌ها روی این رایانه پیدا کرده (instai/core/discovery.py، فقط کتابخانهٔ استاندارد).

    What model discovery found on this PC (instai/core/discovery.py, stdlib only): the app's last scan, else a new one."""
    if "value" not in _FOUND:
        try:
            sys.path.insert(0, ROOT)
            from instai.core import discovery

            d = discovery.load_cached()
            if d is None:
                pref = os.environ.get("COMFYUI_DIR", "").strip() or _setting("comfyui_dir")
                d = discovery.scan(manual=[pref] if pref else [], preferred_comfy=pref, extra=[MODELS], save=False)
            _FOUND["value"] = d
        except Exception as e:  # noqa: BLE001 - without discovery the downloader still works with COMFYUI_DIR
            log("  (model discovery unavailable: %s)" % type(e).__name__)
            _FOUND["value"] = {}
    return _FOUND["value"]


def _selected_comfy() -> dict:
    """نصبِ ComfyUIِ انتخاب‌شدهٔ کشف‌شده ({} اگر نیست)."""
    d = found()
    sel = (d.get("comfyui") or {}).get("selected")
    return next((c for c in (d.get("comfyui") or {}).get("installs", []) if c.get("root") == sel), {})


def comfy_dir() -> str:
    """پوشهٔ ComfyUI: متغیرِ محیطی، تنظیمِ رابط یا کشف."""
    return os.environ.get("COMFYUI_DIR", "").strip() or _setting("comfyui_dir") or _selected_comfy().get("root") or ""


def comfy_python() -> str:
    """پایتونِ همراهِ ComfyUI."""
    c = _selected_comfy()
    if c.get("python") and (not comfy_dir() or os.path.normcase(c.get("root", "")) == os.path.normcase(comfy_dir())):
        return c["python"]
    cd = comfy_dir()
    for p in (os.path.join(os.path.dirname(cd), "python_embeded", "python.exe"), os.path.join(cd, "python_embeded", "python.exe"),
              os.path.join(cd, ".venv", "Scripts", "python.exe"), os.path.join(cd, "venv", "Scripts", "python.exe")):
        if cd and os.path.isfile(p):
            return p
    return ""


def expand(s: str, hf: str) -> str:
    """متغیرهای `{HF}`، `{MODELS}`، `{TOOLS}`، `{HOME}` را در یک مسیر/آدرس جایگزین می‌کند."""
    return (s.replace("{HF}", hf).replace("{MODELS}", MODELS).replace("{TOOLS}", TOOLS).replace("{HOME}", ROOT)
             .replace("{COMFYUI}", comfy_dir() or os.path.join(ROOT, "models", "comfyui")))


def dest_of(item: dict) -> str:
    """مسیرِ مقصدِ یک مورد روی دیسک."""
    return os.path.normpath(expand(item["dest"], HF).replace("\\", os.sep))      # manifests are written with Windows separators


_TREE: dict = {}


def comfy_tree(cd: str) -> dict:
    """`{نامِ فایل با حروفِ کوچک: ...}` درختِ فایل‌های مدلِ ComfyUI.

    {lower-case file name: [paths]} of everything under ComfyUI's models folder, listed ONCE per process (a status run asks about ~40 files)."""
    if cd not in _TREE:
        out: dict = {}
        for f in glob.glob(os.path.join(cd, "models", "**", "*"), recursive=True):
            out.setdefault(os.path.basename(f).lower(), []).append(f)
        _TREE[cd] = out
    return _TREE[cd]


def reuse_path(item: dict) -> str | None:
    """از قبل اینجاست، پس هرگز دوباره دانلود نمی‌شود.

    Already here, so never downloaded again: a file with the same name (any letter case, any sub-folder) and size that the
    ComfyUI InstAI uses can see (its models folder, extra_model_paths.yaml, or the running ComfyUI's list), or a voice model file
    in a folder model discovery found (e.g. NMarketing's)."""
    if item.get("kind", "file") != "file":
        return None
    dest = item.get("dest", "")
    name = os.path.basename(dest_of(item)).lower()
    size = item.get("size")
    if "{COMFYUI}" in dest:
        # the same weights under another published name (e.g. the owner's "FLUX.1 [dev] FP8.safetensors") count too, any size
        names = [(name, size)] + [(a.lower(), None) for a in item.get("aliases", [])]
        c = _selected_comfy()
        api = ((found().get("comfyui") or {}).get("api") or {}).get("names") or {}
        for n, want in names:
            hit = (c.get("files") or {}).get(n)
            if hit and os.path.isfile(hit["path"]) and want in (None, os.path.getsize(hit["path"])):
                return hit["path"]
            if api.get(n):
                return "ComfyUI lists " + api[n]
        cd = comfy_dir()
        if cd:
            tree = comfy_tree(cd)
            for n, want in names:
                for f in tree.get(n, []):
                    if os.path.isfile(f) and want in (None, os.path.getsize(f)):
                        return f
        return None
    if dest.startswith("{MODELS}"):
        rel = dest[len("{MODELS}"):].strip("\\/").replace("\\", os.sep)
        dirs = [v.get("models_dir") for v in (found().get("voice") or {}).values()] + [os.path.join(h, "models") for h in found().get("nm_homes") or []]
        for d in dict.fromkeys(x for x in dirs if x):
            p = os.path.join(d, rel)
            if os.path.isfile(p) and size in (None, os.path.getsize(p)):
                return p
        if rel.split(os.sep)[0] == "piper":                    # a Piper voice NMarketing's voice kit already has
            for d in (found().get("piper") or {}).get("voice_dirs") or []:
                p = os.path.join(d, os.path.basename(rel))
                if os.path.isfile(p):
                    return p
    return None


def load_verified() -> dict:
    """فهرستِ فایل‌هایی که sha256 آن‌ها پیش‌تر تأیید شده (`data/verified.json`)."""
    try:
        with open(VERIFIED, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_verified(d: dict) -> None:
    """آن فهرست را ذخیره می‌کند."""
    os.makedirs(os.path.dirname(VERIFIED), exist_ok=True)
    with open(VERIFIED, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)


def sha256_of(path: str) -> str:
    """SHA-256 یک فایل (تکه‌تکه)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


ALIASES = os.path.join(DATA, "downloads", "aliases.json")


def load_aliases() -> dict:
    """نگاشتِ «مورد ⇐ مسیرِ فایلِ موجودِ هم‌ارز»."""
    try:
        with open(ALIASES, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_alias(item_id: str, path: str) -> None:
    """یک نگاشتِ هم‌ارز را ذخیره می‌کند."""
    d = load_aliases()
    d[item_id] = path
    os.makedirs(os.path.dirname(ALIASES), exist_ok=True)
    with open(ALIASES, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)


def find_same_weights(item: dict, min_size: int | None = None) -> str | None:
    """حذفِ تکراری بر پایهٔ «محتوا».

    De-duplication by CONTENT: InstAI and NMarketing share this PC and its ComfyUI, so the same weights often sit under another name
    (or in another folder). A file anywhere under ComfyUI's models folder with EXACTLY the manifest's size is hashed once (the result is
    remembered) and counts only when its sha256 equals the manifest's. Needs a sha256 in the manifest; never reads small files."""
    want, size = (item.get("sha256") or "").lower(), item.get("size")
    cd = comfy_dir()
    if min_size is None:
        min_size = int(os.environ.get("INSTAI_DEDUP_MIN_BYTES") or 50 * 1024 * 1024)
    if item.get("kind", "file") != "file" or not want or not size or size < min_size or "{COMFYUI}" not in item.get("dest", "") or not cd:
        return None
    cache_path = os.path.join(DATA, "downloads", "hashes.json")
    try:
        with open(cache_path, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {}
    target = dest_of(item)
    for root, _dirs, files in os.walk(os.path.join(cd, "models")):
        for name in files:
            p = os.path.join(root, name)
            if os.path.normcase(p) == os.path.normcase(target) or name.endswith(".part") or ".bad-" in name:
                continue
            try:
                st = os.stat(p)
            except OSError:
                continue
            if st.st_size != size:
                continue
            key = "%s|%d|%d" % (os.path.normcase(p), st.st_size, int(st.st_mtime))
            if key not in cache:
                log("  same size as %s under another name: checking that it is the same file (sha256) ..." % item["id"])
                cache[key] = sha256_of(p)
                os.makedirs(os.path.dirname(cache_path), exist_ok=True)
                with open(cache_path, "w", encoding="utf-8") as f:
                    json.dump(cache, f)
            if cache[key] == want:
                return p
    return None


def adopt_existing(item: dict) -> bool:
    """فایلی را که ComfyUI از قبل با نام/پوشهٔ دیگر دارد بدونِ نسخهٔ دوم در مقصدِ این مورد در دسترس می‌کند.

    Make a file ComfyUI already has under another name / folder available at this item's destination WITHOUT a second copy
    (an NTFS hard link: same disk, no extra space). When linking is impossible the alias is remembered and the file counts as present."""
    src = find_same_weights(item)
    if not src:
        return False
    dest = dest_of(item)
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        os.link(src, dest)
        log("  %s is the same file as %s - linked, nothing downloaded" % (item["id"], src))
        return True
    except OSError:
        save_alias(item["id"], src)
        log("  %s is the same file as %s (cannot link) - remembered, nothing downloaded" % (item["id"], src))
        return True


def _site_packages(python: str) -> list[str]:
    """پوشه‌های site-packages یک پایتون (برای بررسیِ نصبِ بسته)."""
    base = os.path.dirname(python)
    return [os.path.join(base, "Lib", "site-packages"), os.path.join(os.path.dirname(base), "Lib", "site-packages")]


def venv_python(folder: str) -> str:
    """پایتونِ یک محیطِ جدا (ویندوز یا لینوکس)."""
    win = os.path.join(folder, "Scripts", "python.exe")
    return win if os.name == "nt" or os.path.isfile(win) else os.path.join(folder, "bin", "python")


def venv_ready(folder: str, modules: list[str]) -> bool:
    """آیا محیط هست و همهٔ بسته‌هایش نشسته‌اند؟ (فقط از روی فایل‌ها، بی اجرا)."""
    if not os.path.isfile(venv_python(folder)):
        return False
    sites = [os.path.join(folder, "Lib", "site-packages")] + glob.glob(os.path.join(folder, "lib", "python3*", "site-packages"))
    return all(any(os.path.isfile(os.path.join(s, m, "__init__.py")) for s in sites) for m in modules)


def install_venv(item: dict, folder: str) -> bool:
    """محیطِ جدای پایتون می‌سازد و بسته‌هایش را از اولین مخزنی که جواب بدهد می‌گیرد؛ محیطِ سالمِ موجود دوباره ساخته نمی‌شود.

    Make an own Python environment and install its packages from the first index that answers (several mirrors: PyPI is not always reachable)."""
    import subprocess

    py = venv_python(folder)
    if not os.path.isfile(py):
        log("  making the environment %s" % folder)
        if subprocess.call([sys.executable, "-m", "venv", folder]) != 0 or not os.path.isfile(py):
            return False
    for index in item.get("index_urls") or ["https://pypi.org/simple"]:
        log("  installing %d packages from %s" % (len(item["packages"]), index))
        rc = subprocess.call([py, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--prefer-binary", "--timeout", "40", "--index-url", index, *item["packages"]])
        if rc == 0 and venv_ready(folder, item["modules"]):
            return True
    return False


def is_installed(item: dict) -> tuple[bool, str]:
    """آیا مورد نصب است؟ (فایل، پوشه، بستهٔ pip، نودِ ComfyUI)؛ (بله/خیر، توضیح)."""
    kind = item.get("kind", "file")
    d = dest_of(item)
    if kind == "pypi_member":
        return os.path.isfile(d), d
    if kind == "comfy_pip":                     # a Python package inside ComfyUI's own Python (python_embeded or its venv)
        py = comfy_python()
        if not py:
            return False, "ComfyUI's Python was not found"
        for sp in _site_packages(py):
            if os.path.isfile(os.path.join(sp, item["module"], "__init__.py")):
                return True, os.path.join(sp, item["module"])
        return False, py
    if kind == "zip":
        marker = os.path.join(d, item.get("marker", ""))
        if item.get("marker") and os.path.isfile(marker):
            return True, d
        exe = (found().get("piper") or {}).get("exe") if item.get("reuse_found") == "piper_exe" else None
        if exe and os.path.isfile(exe):                       # the Piper engine NMarketing's voice kit already has
            return True, exe
        return (False, d) if item.get("marker") else (os.path.isdir(d) and bool(os.listdir(d)), d)
    if kind == "python":
        return (os.path.isfile(os.path.join(d, "python.exe")), d)
    if kind == "venv":
        # an own small Python environment; NMarketing's environment of the same name counts too (never installed twice)
        homes = [os.path.join(h, "venvs", os.path.basename(d)) for h in found().get("nm_homes") or []]
        return next(((True, v) for v in [d, *homes] if venv_ready(v, item["modules"])), (False, d))
    if os.path.isfile(d):
        size = item.get("size")
        return (size is None or os.path.getsize(d) == size), d
    r = reuse_path(item)
    if r:
        return True, r
    a = load_aliases().get(item["id"])
    if a and os.path.isfile(a) and item.get("size") in (None, os.path.getsize(a)):
        return True, a
    return False, d


# ------------------------------------------------------------------ transfer

def open_url(url: str, start: int = 0, timeout: int = 60):
    """یک آدرس را با پشتیبانی از Range (ادامه) باز می‌کند."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, **({"Range": f"bytes={start}-"} if start else {})})
    return urllib.request.urlopen(req, timeout=timeout)


def urls_for(item: dict, mirror: str | None) -> list[str]:
    """آدرس‌های ممکنِ یک مورد را به ترتیب (آینه اگر داده شده) برمی‌گرداند."""
    urls = [expand(u, HF) for u in item.get("urls", [])]
    mirrors = [expand(u, mirror or HF_MIRROR) for u in item.get("urls", []) if "{HF}" in u]
    return urls + [m for m in mirrors if m not in urls]


def head(url: str) -> tuple[bool, int | None, str]:
    """اندازه و وجودِ یک آدرس را (HEAD) می‌سنجد."""
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            n = r.headers.get("Content-Length")
            return True, int(n) if n else None, str(r.status)
    except urllib.error.HTTPError as e:
        return (e.code in (301, 302, 307, 308, 405), None, f"HTTP {e.code}")
    except Exception as e:  # noqa: BLE001
        return False, None, type(e).__name__


def download_file(urls: list[str], dest: str, size: int | None, retries: int = 12) -> bool:
    """دانلودِ قابلِ ازسرگیری؛ پیوندها به ترتیب (اصل اول، بعد آینه).

    Resumable download. The links (the original first, then the mirror, e.g. hf-mirror.com) are used in ROTATION: after a failed
    attempt the next link is tried at once, so a blocked or slow host costs seconds, not minutes. A link that answers 401/403/404 leaves
    the rotation. The .part file is shared by all links (they serve the same pinned file), the final size / sha256 check decides."""
    part = dest + ".part"
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if size and os.path.exists(part) and os.path.getsize(part) == size:  # finished earlier, only the rename was missing
        os.replace(part, dest)
        return True
    live = list(urls)
    for attempt in range(1, max(1, retries) * max(1, len(urls)) + 1):
        if not live:
            break
        url = live[(attempt - 1) % len(live)]
        start = os.path.getsize(part) if os.path.exists(part) else 0
        try:
            with open_url(url, start) as r:
                code = getattr(r, "status", 200)
                if start and code != 206:  # server ignored Range: start over
                    start = 0
                total = size or (int(r.headers.get("Content-Length", 0)) + start) or None
                t0, last, done = time.time(), 0.0, start
                with open(part, "ab" if start else "wb") as f:
                    while True:
                        buf = r.read(CHUNK)
                        if not buf:
                            break
                        f.write(buf)
                        done += len(buf)
                        if time.time() - last > 5:
                            last = time.time()
                            sp = (done - start) / max(0.1, time.time() - t0)
                            pct = " %5.1f%%" % (100.0 * done / total) if total else ""
                            log("  %s%s  %s/s" % (human(done), pct, human(sp)))
            if size and os.path.getsize(part) != size:
                raise OSError("size mismatch %d != %d" % (os.path.getsize(part), size))
            os.replace(part, dest)
            return True
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code == 416 and os.path.exists(part):  # bad range: start over
                os.remove(part)
                continue
            if isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 404):
                log("  %s -> HTTP %d (this link is skipped)" % (url.split("//")[-1][:60], e.code))
                live.remove(url)
                continue
            # another link to try: go on at once; only after a full round of failures wait (2, 4, 8 ... 30 s)
            round_done = len(live) <= 1 or attempt % len(live) == 0
            wait = min(30, 2 ** min((attempt - 1) // max(1, len(live)) + 1, 5)) if round_done else 0
            log("  attempt %d failed on %s (%s); %s" % (attempt, url.split("//")[-1][:40], type(e).__name__, "retry in %ds" % wait if wait else "trying the next link"))
            time.sleep(0 if os.environ.get("INSTAI_DL_FAST") else wait)
    return False


def verify(item: dict, path: str) -> bool:
    """فایل را با sha256/اندازهٔ مانیفست می‌سنجد."""
    want = (item.get("sha256") or "").lower()
    got = sha256_of(path)
    if want:
        if got != want:
            os.replace(path, path + ".bad-" + time.strftime("%Y%m%d%H%M%S"))
            log("  sha256 mismatch - file moved aside (%s...)" % got[:12])
            return False
        return True
    ver = load_verified()
    prev = ver.get(item["id"])
    if prev and prev != got:
        log("  WARNING: sha256 differs from the one recorded on the first download (%s...)" % prev[:12])
        return False
    ver[item["id"]] = got
    save_verified(ver)
    log("  unverified in manifest; recorded sha256 %s... (trust on first use)" % got[:12])
    return True


def install_pypi_member(item: dict, dest: str) -> bool:
    """یک فایل را از یک wheelِ PyPI بیرون می‌کشد (PyPI از ایران بسیار بهتر از فایل‌های release گیت‌هاب در دسترس است).

    Take one file out of a wheel on PyPI (PyPI is far more reachable from Iran than GitHub release assets).
    The wheel's sha256 comes from PyPI's own JSON API, so the download is verified without a hash in the manifest."""
    spec = item["pypi"]
    try:
        with urllib.request.urlopen(urllib.request.Request("https://pypi.org/pypi/%s/%s/json" % (spec["name"], spec["version"]),
                                                           headers={"User-Agent": UA}), timeout=60) as r:
            info = json.load(r)
    except Exception as e:  # noqa: BLE001
        log("  PyPI metadata not reachable (%s)" % type(e).__name__)
        return False
    files = [u for u in info["urls"] if spec["wheel_contains"] in u["filename"]]
    if not files:
        log("  no matching wheel on PyPI")
        return False
    wheel = files[0]
    cache = os.path.join(DATA, "downloads", "cache")
    arch = os.path.join(cache, wheel["filename"])
    if not (os.path.isfile(arch) and os.path.getsize(arch) == wheel["size"]):
        if not download_file([wheel["url"]], arch, wheel["size"]):
            return False
    if sha256_of(arch) != wheel["digests"]["sha256"]:
        os.replace(arch, arch + ".bad-" + time.strftime("%Y%m%d%H%M%S"))
        log("  wheel sha256 mismatch - moved aside")
        return False
    with zipfile.ZipFile(arch) as z:
        member = next((m for m in z.namelist() if m.endswith(spec["member_suffix"])), None)
        if not member:
            log("  file not found inside the wheel")
            return False
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        tmp = dest + ".part"
        with z.open(member) as src, open(tmp, "wb") as dst:
            shutil.copyfileobj(src, dst)
        os.replace(tmp, dest)
    try:
        os.remove(arch)
    except OSError:
        pass
    return True


def install(item: dict, mirror: str | None) -> bool:
    """یک مورد را دانلود/نصب می‌کند (فایل، zip، pip، نود)؛ True اگر موفق."""
    kind = item.get("kind", "file")
    dest = dest_of(item)
    if kind == "pypi_member":
        return install_pypi_member(item, dest)
    if kind == "venv":
        return install_venv(item, dest)
    urls = urls_for(item, mirror)
    if kind == "file":
        if adopt_existing(item):
            return is_installed(item)[0]
        if not download_file(urls, dest, item.get("size")):
            return False
        return verify(item, dest)
    cache = os.path.join(DATA, "downloads", "cache")
    arch = os.path.join(cache, os.path.basename(urls[0].split("?")[0]))
    if not (os.path.isfile(arch) and (not item.get("size") or os.path.getsize(arch) == item["size"])):
        if not download_file(urls, arch, item.get("size")):
            return False
    if not verify(item, arch):
        return False
    if kind == "python":
        import subprocess

        log("  installing Python per-user into %s" % dest)
        rc = subprocess.call([arch, "/quiet", "InstallAllUsers=0", "PrependPath=0", "Include_launcher=0", "Include_test=0",
                              "Include_doc=0", "Shortcuts=0", "TargetDir=" + dest])
        return rc == 0
    if kind == "comfy_pip":
        import subprocess

        py = comfy_python()
        if not py:
            log("  ComfyUI's own Python (python_embeded) was not found; cannot install %s" % item["module"])
            return False
        wheel = os.path.join(os.path.dirname(arch), item["wheel"])
        if os.path.abspath(arch) != os.path.abspath(wheel):
            os.replace(arch, wheel)                 # pip needs the real wheel file name
        log("  installing %s into ComfyUI's Python (%s)" % (item["wheel"], py))
        rc = subprocess.call([py, "-m", "pip", "install", "--no-deps", "--disable-pip-version-check", wheel])
        try:
            os.remove(wheel)
        except OSError:
            pass
        return rc == 0 and is_installed(item)[0]
    if kind == "zip":
        pick = item.get("pick")  # {"inner/path.exe": "outname.exe"}; keeps the disk footprint small
        os.makedirs(dest, exist_ok=True)
        with zipfile.ZipFile(arch) as z:
            if pick:
                for member in z.namelist():
                    for suffix, out in pick.items():
                        if member.endswith(suffix) and not member.endswith("/"):
                            with z.open(member) as src, open(os.path.join(dest, out), "wb") as dst:
                                shutil.copyfileobj(src, dst)
            elif item.get("strip"):              # GitHub archives wrap everything in one "<repo>-<commit>/" folder
                for member in z.namelist():
                    parts = member.split("/", 1)
                    if len(parts) < 2 or not parts[1] or ".." in parts[1].split("/"):
                        continue
                    target = os.path.join(dest, *parts[1].split("/"))
                    if member.endswith("/"):
                        os.makedirs(target, exist_ok=True)
                        continue
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    with z.open(member) as src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst)
            else:
                z.extractall(dest)
        if not item.get("keep_archive"):
            try:
                os.remove(arch)
            except OSError:
                pass
        return is_installed(item)[0]
    log("  unknown kind %s" % kind)
    return False


# ------------------------------------------------------------------ main

def select(packages: dict, items: list, args) -> list[dict]:
    """مورد‌های انتخاب‌شده را بر پایهٔ `--only`، `--skip` و گروه‌ها فیلتر می‌کند."""
    only = {x.strip() for v in (args.only or []) for x in v.split(",") if x.strip()}
    skip = {x.strip() for v in (args.skip or []) for x in v.split(",") if x.strip()}
    chosen = []
    for it in items:
        pkg = it.get("package", "")
        if it.get("fallback_for"):
            continue  # only tried when the primary item failed (see fallbacks_for)
        if only:
            if not (pkg in only or it["id"] in only or it.get("group") in only):
                continue
        else:
            if not packages.get(pkg, {}).get("default", False) and not args.all:
                continue
            if it.get("optional") and not args.all:
                continue
        if pkg in skip or it["id"] in skip:
            continue
        chosen.append(it)
    return chosen


def fallbacks_for(items: list, failed: list[str], skip_ids: set) -> list[dict]:
    """مورد‌های جایگزینِ موردهای شکست‌خورده."""
    return [i for i in items if i.get("fallback_for") in failed and i["id"] not in skip_ids]


def status_json(packages: dict, items: list, detail: bool = False) -> dict:
    """برای هر بسته: چقدر نصب شده.

    Per package: how much is installed. With `detail`, every item too: {id, installed, where, reused}. `reused` = the file is not at
    the package's own destination but ComfyUI (or NMarketing) already has the same weights, so nothing will be downloaded for it."""
    out: dict = {}
    for pid, p in packages.items():
        its = [i for i in items if i.get("package") == pid and not i.get("fallback_for")]
        states = {i["id"]: is_installed(i) for i in its}
        have = [i for i in its if states[i["id"]][0]]
        out[pid] = {"title": p.get("title", pid), "default": bool(p.get("default")), "licence": p.get("licence", ""),
                    "licence_verified": bool(p.get("licence_verified")), "size": sum(i.get("size") or 0 for i in its),
                    "missing_size": sum(i.get("size") or 0 for i in its if i not in have),
                    "missing_ids": [i["id"] for i in its if i not in have],
                    "items": len(its), "installed": len(have), "complete": bool(its) and len(have) == len(its),
                    "note": p.get("note", "")}
        if detail:
            out[pid]["details"] = [{"id": i["id"], "installed": states[i["id"]][0], "where": states[i["id"]][1],
                                    "reused": bool(states[i["id"]][0] and os.path.normcase(states[i["id"]][1]) != os.path.normcase(dest_of(i)))} for i in its]
    return out


def main(argv=None) -> int:
    """خط فرمان (از جمله `--only` و `--status`) و حلقهٔ نصب با گزارشِ پیشرفت."""
    ap = argparse.ArgumentParser(description="InstAI model downloader")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--detail", action="store_true", help="with --status: also every item (installed, where, reused)")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--only", action="append")
    ap.add_argument("--skip", action="append")
    ap.add_argument("--hf-mirror", default=os.environ.get("HF_ENDPOINT"))
    args = ap.parse_args(argv)
    packages, items = load_manifests()
    if args.status:
        print(json.dumps(status_json(packages, items, detail=args.detail)))
        return 0
    chosen = select(packages, items, args)
    todo = []
    total = 0
    for it in chosen:
        ok, where = is_installed(it)
        if ok:
            log("[have] %-44s %s" % (it["id"], where if where != dest_of(it) else ""))
        else:
            todo.append(it)
            total += it.get("size") or 0
            log("[need] %-44s %s" % (it["id"], human(it.get("size"))))
    log("%d item(s) missing, about %s" % (len(todo), human(total)))
    if args.list:
        return 0
    if args.check:
        bad = 0
        for it in todo:
            for u in urls_for(it, args.hf_mirror)[:1]:
                ok, n, info = head(u)
                log("  %s %-40s %s %s" % ("OK " if ok else "BAD", it["id"], human(n), info))
                bad += 0 if ok else 1
        return 1 if bad else 0
    if not todo:
        log("Nothing to download.")
        return 0
    need: dict[str, int] = {}                        # per drive: models may go to ComfyUI's drive, tools to InstAI's
    probe: dict[str, str] = {}
    for it in todo:
        d = dest_of(it)
        while d and not os.path.exists(d) and os.path.dirname(d) != d:
            d = os.path.dirname(d)
        d = d if d and os.path.exists(d) else ROOT
        drive = os.path.splitdrive(os.path.abspath(d))[0] or "/"
        need[drive] = need.get(drive, 0) + (it.get("size") or 0)
        probe.setdefault(drive, d)
    for drive, n in need.items():
        free = shutil.disk_usage(probe[drive]).free
        if n and free < n + 2 * 1024 ** 3:
            log("Not enough free disk space on %s: need %s + 2 GB safety, have %s." % (drive, human(n), human(free)))
            return 2
    if not args.yes and sys.stdin.isatty():
        if input("Download %s now? [Y/n] " % human(total)).strip().lower() in ("n", "no"):
            return 1
    failed = []
    for it in todo:
        log("== %s" % it["id"])
        try:
            if not install(it, args.hf_mirror):
                failed.append(it["id"])
        except Exception as e:  # noqa: BLE001
            log("  error: %s: %s" % (type(e).__name__, e))
            failed.append(it["id"])
    for it in fallbacks_for(items, failed, set()):
        log("== %s (fallback)" % it["id"])
        try:
            if install(it, args.hf_mirror):
                failed = [f for f in failed if f != it["fallback_for"]]
        except Exception as e:  # noqa: BLE001
            log("  error: %s: %s" % (type(e).__name__, e))
    log("Done." if not failed else "Failed: " + ", ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
