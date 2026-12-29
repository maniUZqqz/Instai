"""شناساییِ سخت‌افزار و سرویس‌ها (پایتون، CPU، رم، دیسک، GPU با nvidia-smi، Ollama، ComfyUI، FFmpeg، موتورهای صدا، Rhubarb و Blender). هیچ‌چیز فرض نمی‌شود: هر بررسی در بدترین حالت «missing» با راهنمای فارسی می‌دهد. `detect_all()` همه را موازی اجرا و چند ثانیه کش می‌کند. فراخوان: صفحهٔ سیستم، checklist.py، بنچمارک و کارگر.

Hardware and service detection. Nothing is assumed: every probe degrades to "missing" with a Persian hint.

Each item: {id, label, status: ok|warn|missing|error, detail, data, hint}
"""
from __future__ import annotations

import ctypes
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import requests

from . import runtime

_CACHE: dict[str, Any] = {"at": 0.0, "value": None}
_NODES_CACHE: dict[str, Any] = {"at": 0.0, "info": None, "url": None}
CACHE_SECONDS = 8
NODES_CACHE_SECONDS = 90


def _item(id_: str, label: str, status: str, detail: str = "", data: dict | None = None, hint: str = "", action: dict | None = None, tech: str = "") -> dict:
    """One row of the System page. `action` = a button that fixes it ({"package": id} runs the installer of the Models page, {"ollama": tag} pulls
    a model, {"link": path} opens a page); `tech` = the command line / English text kept for the «اطلاعات فنی» view (never shown by default)."""
    from .fa_digits import fa_numbers

    detail, hint = fa_numbers(detail), fa_numbers(hint)           # Persian digits in Persian sentences; versions, paths and addresses stay as they are
    return {"id": id_, "label": label, "status": status, "detail": detail, "data": data or {}, "hint": hint, "action": action, "tech": tech}


def _run(cmd: list[str], timeout: float = 8) -> tuple[int, str]:
    """یک فرمانِ سیستمی را با مهلت اجرا می‌کند؛ (کدِ خروج، خروجی)؛ نبودنِ برنامه ⇐ (۱۲۷، "")."""
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=creationflags)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.SubprocessError):
        return 127, ""


def _get_json(url: str, timeout: float = 1.5) -> Any:
    """یک آدرس HTTP را می‌خواند و JSON برمی‌گرداند (خطا را بالا می‌اندازد)."""
    r = requests.get(url, timeout=timeout)
    r.raise_for_status()
    return r.json()


# ---------------------------------------------------------------- system

def ram_info() -> dict:
    """کلِ حافظه و حافظهٔ در دسترس به مگابایت (تشخیص‌داده‌شده، هرگز فرض نمی‌شود).

    Total/available RAM in MB (detected, never assumed: the owner's PC reported both 16 and 24 GB)."""
    try:
        if sys.platform.startswith("win"):
            class MEMSTAT(ctypes.Structure):
                """ساختار ctypes برای `GlobalMemoryStatusEx` ویندوز (حافظهٔ فیزیکی و مجازی)."""

                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MEMSTAT()
            m.dwLength = ctypes.sizeof(MEMSTAT)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))  # type: ignore[attr-defined]
            return {"total_mb": int(m.ullTotalPhys / 1048576), "available_mb": int(m.ullAvailPhys / 1048576)}
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, _, v = line.partition(":")
            info[k] = int(v.split()[0])
        return {"total_mb": info["MemTotal"] // 1024, "available_mb": info.get("MemAvailable", 0) // 1024}
    except Exception:
        return {"total_mb": 0, "available_mb": 0}


def cpu_name() -> str:
    """نامِ پردازنده (در ویندوز از رجیستری، وگرنه platform)."""
    if sys.platform.startswith("win"):
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                return str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    return platform.processor() or platform.machine()


def disk_info(path: Path) -> dict:
    """فضای آزاد و کلِ دیسکِ پوشهٔ داده‌شده (تا نزدیک‌ترین پوشهٔ موجود بالاتر)."""
    p = path
    while not p.exists() and p.parent != p:
        p = p.parent
    u = shutil.disk_usage(p)
    return {"path": str(path), "free_gb": round(u.free / 1e9, 1), "total_gb": round(u.total / 1e9, 1)}


def check_system() -> list[dict]:
    """موردهای پایه (پایتون، CPU، رم، دیسکِ داده) را به‌صورت فهرستِ `_item` برمی‌گرداند."""
    ram = ram_info()
    items = [
        _item("python", "Python", "ok", f"{platform.python_version()} ({platform.system()} {platform.release()})",
              {"version": platform.python_version()}),
        _item("cpu", "پردازنده", "ok", f"{cpu_name()} - {os.cpu_count()} هسته", {"name": cpu_name(), "cores": os.cpu_count()}),
    ]
    gb = ram["total_mb"] / 1024
    items.append(_item("ram", "حافظه RAM", "ok" if gb >= 15 else ("warn" if gb else "error"),
                       f"{gb:.1f} گیگابایت (آزاد: {ram['available_mb'] / 1024:.1f})" if gb else "قابل تشخیص نبود", ram,
                       "" if gb >= 15 else "برای مدل‌های بزرگ‌تر RAM بیشتری لازم است."))
    root = runtime.project_root()
    for id_, label, path in (("disk_project", "دیسکِ پروژه", root), ("disk_media", "دیسکِ رسانه‌ها", runtime.media_root()),
                             ("disk_models", "دیسکِ مدل‌ها", runtime.models_root())):
        d = disk_info(path)
        st = "ok" if d["free_gb"] >= 30 else ("warn" if d["free_gb"] >= 8 else "error")
        items.append(_item(id_, label, st, f"{d['free_gb']} از {d['total_gb']} گیگابایت آزاد", d,
                           "" if st == "ok" else "فضای آزاد کم است؛ مدل‌ها و ویدئوها فضای زیادی می‌خواهند."))
    return items


# ---------------------------------------------------------------- GPU

def _nvidia_smi() -> str | None:
    """مسیرِ nvidia-smi را از PATH یا مسیرهای معمولِ ویندوز پیدا می‌کند؛ نبود ⇐ None."""
    exe = shutil.which("nvidia-smi")
    if exe:
        return exe
    for p in (r"C:\Windows\System32\nvidia-smi.exe", r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe"):
        if os.path.isfile(p):
            return p
    return None


def gpu_status() -> dict | None:
    """اولین کارتِ NVIDIA: نام، حافظه (MB)، درایور، بهره‌وری و پردازه‌های دیگر.

    First NVIDIA GPU: name, memory (MB), driver, utilisation, other processes. None when there is no GPU/driver."""
    exe = _nvidia_smi()
    if not exe:
        return None
    rc, out = _run([exe, "--query-gpu=name,memory.total,memory.used,memory.free,driver_version,utilization.gpu,temperature.gpu",
                    "--format=csv,noheader,nounits"])
    if rc != 0 or not out.strip():
        return None
    parts = [p.strip() for p in out.strip().splitlines()[0].split(",")]
    if len(parts) < 7:
        return None

    def num(s: str) -> int | None:
        """رشته را به عددِ صحیح تبدیل می‌کند؛ نشد ⇐ None."""
        try:
            return int(float(s))
        except ValueError:
            return None

    gpu = {"name": parts[0], "total_mb": num(parts[1]), "used_mb": num(parts[2]), "free_mb": num(parts[3]),
           "driver": parts[4], "utilization": num(parts[5]), "temperature": num(parts[6]), "processes": []}
    rc, out = _run([exe, "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader,nounits"])
    if rc == 0:
        for line in out.strip().splitlines():
            f = [x.strip() for x in line.split(",")]
            if len(f) >= 3:
                gpu["processes"].append({"pid": num(f[0]), "name": f[1], "used_mb": num(f[2])})
    return gpu


def shown_gpu() -> dict | None:
    """کارتی که رابط نشان می‌دهد: کارتِ همین رایانه، یا در «سایتِ وصل‌شده» کارتِ سیستمِ پردازشِ روشن (همان شکلِ `gpu_status`). خاموش ⇐ None."""
    from . import lightmode

    if not lightmode.is_connected():
        return gpu_status()
    from instai.gpu.compute import online_workers

    w = next((w for w in online_workers() if w.vram_total_mb), None)
    if w is None:
        return None
    said = (w.info or {}).get("stats") or {}
    used = said.get("vram_used_mb") if said.get("vram_used_mb") is not None else max(0, w.vram_total_mb - w.vram_free_mb)
    return {"name": f"{w.gpu_name} ({w.name})", "total_mb": w.vram_total_mb, "used_mb": used, "free_mb": w.vram_total_mb - used, "driver": "",
            "utilization": said.get("gpu_util"), "temperature": said.get("gpu_temp"), "processes": []}


def gpu_note() -> str:
    """جملهٔ جای «کارت گرافیک پیدا نشد» در «سایتِ وصل‌شده» (زبانِ رابط فارسی است)؛ جای دیگر خالی (رابط جملهٔ خودش را می‌گوید)."""
    from . import lightmode

    if not lightmode.is_connected():
        return ""
    from instai.jobs.models import WorkerNode

    if WorkerNode.objects.filter(enabled=True).exists():
        return "سیستمِ پردازش الان خاموش یا بی‌ارتباط است؛ کارها در صف می‌مانند و با روشن شدنش خودشان انجام می‌شوند."
    return "هنوز سیستمِ پردازشی به سایت وصل نشده است؛ از «آزمایشگاه ⇐ کارگرها» کدِ اتصال بگیرید."


def node_stats() -> dict:
    """آنچه یک رایانهٔ پردازشی برای گزارش دربارهٔ خودش می‌گوید: بارِ GPU، دما، VRAM، RAM و فضای خالیِ پوشهٔ داده.

    What a processing computer reports about itself for the report: GPU load/temperature/VRAM, RAM, the free disk of the data folder.
    Missing parts are simply absent (no GPU, no nvidia-smi). Never raises."""
    from . import runtime

    out: dict = {}
    try:
        g = gpu_status()
        if g:
            out.update(gpu_util=g.get("utilization"), gpu_temp=g.get("temperature"), vram_used_mb=g.get("used_mb"), vram_total_mb=g.get("total_mb"),
                       gpu_name=g.get("name") or "")
    except Exception:  # noqa: BLE001
        pass
    try:
        r = ram_info()
        if r.get("total_mb"):
            out.update(ram_total_mb=r["total_mb"], ram_used_mb=max(0, r["total_mb"] - (r.get("available_mb") or 0)))
        d = disk_info(runtime.media_root())
        out.update(disk_free_gb=d["free_gb"], disk_total_gb=d["total_gb"])
    except Exception:  # noqa: BLE001
        pass
    return out


def check_gpu() -> dict:
    """کارت NVIDIA را بررسی می‌کند (نام، حافظه، درایور)؛ ۱۱ گیگ یا بیشتر ok، کمتر warn، نبودن missing."""
    g = gpu_status()
    if not g:
        return _item("gpu", "کارت گرافیک (NVIDIA)", "missing", "درایورِ NVIDIA پیدا نشد", {},
                     "روی این رایانه GPU یا درایور NVIDIA دیده نشد. تولید ویدئو فقط روی رایانه‌ی GPUدار ممکن است.")
    gb = (g["total_mb"] or 0) / 1024
    st = "ok" if gb >= 11 else "warn"
    return _item("gpu", "کارت گرافیک (NVIDIA)", st,
                 f"{g['name']} - {gb:.0f} گیگابایت (استفاده‌شده: {(g['used_mb'] or 0) / 1024:.1f}) - درایور {g['driver']}", g,
                 "" if st == "ok" else "VRAM کمتر از ۱۲ گیگابایت است؛ ویدئوی Wan احتمالاً کند یا ناموفق است.")


# ---------------------------------------------------------------- services

def check_ollama(url: str | None = None) -> dict:
    """به Ollama وصل می‌شود و مدل‌های نصب‌شده را می‌شمارد (ok اگر مدلی هست، warn اگر نه، missing اگر پاسخ نمی‌دهد)."""
    url = (url or runtime.ollama_url()).rstrip("/")
    try:
        tags = _get_json(url + "/api/tags", 1.5)
    except Exception:
        return _item("ollama", "Ollama (مدل زبانی)", "missing", f"{url} پاسخ نداد", {"url": url},
                     "Ollama را اجرا کنید (یا در تنظیمات از سرویس API استفاده کنید).")
    models = [{"name": m.get("name"), "size_gb": round((m.get("size") or 0) / 1e9, 1),
               "params": (m.get("details") or {}).get("parameter_size"),
               "quant": (m.get("details") or {}).get("quantization_level"),
               "family": (m.get("details") or {}).get("family")} for m in tags.get("models", [])]
    loaded: list[dict] = []
    try:
        loaded = [{"name": m.get("name"), "size_vram_gb": round((m.get("size_vram") or 0) / 1e9, 1)}
                  for m in _get_json(url + "/api/ps", 2).get("models", [])]
    except Exception:
        pass
    return _item("ollama", "Ollama (مدل زبانی)", "ok" if models else "warn", f"{len(models)} مدل نصب است",
                 {"url": url, "models": models, "loaded": loaded},
                 "" if models else "هیچ مدلی نصب نیست؛ مدلِ پیشنهادی را با دکمهٔ «دانلود» بگیرید.",
                 None if models else {"ollama": "qwen3:8b"}, "" if models else "ollama pull qwen3:8b")


def comfy_object_info(url: str | None = None, force: bool = False) -> dict | None:
    """`/object_info`ِ ComfyUIِ در حالِ اجرا (کش‌شده).

    The running ComfyUI's /object_info (cached; it is large)."""
    url = (url or runtime.comfyui_url()).rstrip("/")
    now = time.time()
    if not force and _NODES_CACHE["url"] == url and _NODES_CACHE["info"] is not None and now - _NODES_CACHE["at"] < NODES_CACHE_SECONDS:
        return _NODES_CACHE["info"]
    try:
        info = _get_json(url + "/object_info", 30)
    except Exception:
        return None
    _NODES_CACHE.update(at=now, info=info, url=url)
    return info


def comfy_nodes(url: str | None = None, force: bool = False) -> list[str] | None:
    """نامِ همهٔ نودهای ComfyUI روشن (یا None)."""
    info = comfy_object_info(url, force)
    return sorted(info.keys()) if info is not None else None


def check_comfyui(url: str | None = None) -> dict:
    """ComfyUI روشن را می‌سنجد؛ اگر روشن نیست ولی روی دیسک پیدا شده «warn» با نشانی‌اش می‌دهد."""
    url = (url or runtime.comfyui_url()).rstrip("/")
    info = comfy_object_info(url)
    if info is None:
        try:
            from . import discovery, model_status

            sel = discovery.selected_comfy(model_status.current())
        except Exception:  # noqa: BLE001
            sel = None
        if sel and sel.get("launcher"):
            return _item("comfyui", "ComfyUI (تصویر و ویدئو)", "warn", f"روشن نیست؛ پیدا شد: {sel['root']}",
                         {"url": url, "dir": sel["root"], "launcher": sel["launcher"]},
                         "هر وقت کاری به ComfyUI نیاز داشته باشد، InstAI خودش آن را روشن می‌کند (صفحهٔ «مدل‌ها»).")
        return _item("comfyui", "ComfyUI (تصویر و ویدئو)", "missing", f"{url} پاسخ نداد", {"url": url, "dir": (sel or {}).get("root")},
                     "ComfyUI را اجرا کنید تا ساخت تصویر و ویدئو فعال شود (یا پوشه‌اش را در صفحهٔ «مدل‌ها» بدهید).")
    from instai.providers.comfy.workflows import workflow_availability

    wf = workflow_availability(info)
    stats: dict = {}
    try:
        stats = _get_json(url + "/system_stats", 3)
    except Exception:
        pass
    ready = sum(1 for w in wf if w["available"])
    return _item("comfyui", "ComfyUI (تصویر و ویدئو)", "ok" if ready else "warn",
                 f"{len(info)} نود؛ نسخه {stats.get('system', {}).get('comfyui_version', '?')}؛ {ready} از {len(wf)} گردشِ کار آماده",
                 {"url": url, "node_count": len(info), "workflows": wf, "system": stats.get("system", {})},
                 "" if ready else "مدل‌های لازم برای گردش‌های کار پیدا نشد؛ از صفحهٔ «مدل‌ها» یا «دانلودها» بگیرید.",
                 None if ready else {"link": "/downloads"}, "" if ready else "Download-Models.bat")


def check_ffmpeg() -> dict:
    """FFmpeg و قابلیت‌های لازم (libx264، ass، zoompan، xfade) را می‌سنجد."""
    info = runtime.ffmpeg_info()
    if not info["ffmpeg"]:
        return _item("ffmpeg", "FFmpeg (مونتاژ ویدئو)", "missing", "پیدا نشد", {},
                     "FFmpeg را با دکمهٔ «نصب» بگیرید (هنگامِ شروعِ برنامه هم خودکار گرفته می‌شود).", {"package": "ffmpeg"})
    feats = info.get("features", {})
    missing = [k for k in ("libx264", "ass", "zoompan", "xfade") if not feats.get(k)]
    return _item("ffmpeg", "FFmpeg (مونتاژ ویدئو)", "warn" if missing else "ok",
                 # only the number: the builds for Windows carry the builder's name in their version («9.0.1-full_build-www.gyan.dev»);
                 # where the file is stands in the data of the row
                 f"نسخهٔ {re.match(r'[^-]*', str(info['version']))[0]}", info,
                 ("این نسخه امکانات لازم را ندارد: " + ", ".join(missing)) if missing else "")


def check_tts() -> list[dict]:
    """وضعیتِ هر موتورِ TTS را از `providers.tts` به قالبِ `_item` درمی‌آورد."""
    from instai.providers.tts import tts_status

    out = []
    for s in tts_status():
        out.append(_item(s["id"], s["label"], s["status"], s["detail"], s.get("data", {}), s.get("hint", ""), s.get("action"), s.get("tech", "")))
    return out


def check_models() -> dict:
    """خلاصهٔ کشفِ مدل‌ها (جزئیات در صفحهٔ «مدل‌ها»).

    Summary of model discovery (the Models page has the details)."""
    try:
        from . import model_status

        d = model_status.current()
        rows = model_status.comfy_rows(d)
        wf = model_status.workflow_status(d, rows)
    except Exception as e:  # noqa: BLE001
        return _item("models_found", "مدل‌های پیدا‌شده", "error", f"جست‌وجو انجام نشد: {type(e).__name__}", {}, "")
    found = sum(1 for r in rows if r["found"])
    voice = {k: bool(v.get("complete")) for k, v in (d.get("voice") or {}).items()}
    sel = (d.get("comfyui") or {}).get("selected")
    ready = sum(1 for w in wf if w["ready"])
    data = {"comfy_files_found": found, "comfy_files": len(rows), "workflows_ready": ready, "workflows": len(wf), "comfy_dir": sel,
            "voice": voice, "nm_homes": d.get("nm_homes", []), "seconds": d.get("seconds"), "scanned_at": d.get("scanned_at")}
    st = "ok" if found and ready else ("warn" if found or any(voice.values()) else "missing")
    return _item("models_found", "مدل‌های پیدا‌شده", st, f"{found} از {len(rows)} فایل مدل؛ {ready} از {len(wf)} گردش‌کار آماده؛ صدا: "
                 + "، ".join(k for k, v in voice.items() if v) if any(voice.values()) else f"{found} از {len(rows)} فایل مدل؛ {ready} از {len(wf)} گردش‌کار آماده",
                 data, "" if st == "ok" else "جزئیات و دکمهٔ «جست‌وجوی دوباره» در صفحهٔ «مدل‌ها» است.")


def check_tools() -> list[dict]:
    """ابزارهای اختیاری (Rhubarb برای دهان، Blender) را می‌سنجد."""
    items = []
    rh = runtime.find_tool("rhubarb")
    items.append(_item("rhubarb", "Rhubarb Lip Sync (حرکتِ دهانِ عروسک)", "ok" if rh else "missing", rh or "نصب نیست",
                       {"path": rh}, "" if rh else "برای حرکتِ دقیقِ دهانِ عروسک‌ها لازم است؛ بدونِ آن دهان از روی بلندیِ صدا حرکت می‌کند.",
                       None if rh else {"package": "rhubarb"}))
    bl = runtime.find_tool("blender")
    items.append(_item("blender", "Blender (ساختِ سه‌بعدی)", "ok" if bl else "missing", bl or "نصب نیست",
                       {"path": bl}, "" if bl else "فعلاً ضروری نیست."))
    return items


# ---------------------------------------------------------------- all

def detect_all(refresh: bool = False) -> dict:
    """همهٔ بررسی‌ها را موازی (رشته‌ها) اجرا می‌کند و نتیجه را `CACHE_SECONDS` ثانیه کش می‌کند؛ `refresh=True` کش را رد می‌کند."""
    now = time.time()
    if not refresh and _CACHE["value"] and now - _CACHE["at"] < CACHE_SECONDS:
        return _CACHE["value"]
    from concurrent.futures import ThreadPoolExecutor

    # network probes run in parallel: a closed local port can take ~2 s to be refused on Windows
    def threaded(fn):                     # settings are read from the database: close the helper thread's connection afterwards
        """تابعِ بررسی را طوری می‌پیچد که اتصالِ دیتابیسِ رشتهٔ کمکی بعد از کار بسته شود."""
        def run():
            """تابعِ پیچیده‌شده را اجرا و در پایان `connections.close_all()` را صدا می‌زند."""
            from django.db import connections

            try:
                return fn()
            finally:
                connections.close_all()
        return run

    with ThreadPoolExecutor(max_workers=5) as ex:
        f_gpu, f_ollama, f_comfy = ex.submit(check_gpu), ex.submit(threaded(check_ollama)), ex.submit(threaded(check_comfyui))
        f_tts, f_models = ex.submit(threaded(check_tts)), ex.submit(threaded(check_models))
        items: list[dict] = list(check_system())
        items += [f_gpu.result(), f_ollama.result(), f_comfy.result(), f_models.result(), check_ffmpeg()] + f_tts.result() + check_tools()
    summary = {s: sum(1 for i in items if i["status"] == s) for s in ("ok", "warn", "missing", "error")}
    value = {"checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "items": items, "summary": summary,
             "machine": machine_fingerprint(items)}
    _CACHE.update(at=now, value=value)
    return value


def machine_fingerprint(items: list[dict] | None = None) -> dict:
    """خلاصهٔ ماشین (سیستم‌عامل، CPU، رم، GPU، درایور) برای ثبت در بنچمارک و گزارش."""
    items = items or []
    by = {i["id"]: i for i in items}
    gpu = (by.get("gpu") or {}).get("data") or {}
    return {
        "os": f"{platform.system()} {platform.release()}",
        "cpu": cpu_name(),
        "ram_gb": round(ram_info()["total_mb"] / 1024, 1),
        "gpu": gpu.get("name"),
        "vram_gb": round((gpu.get("total_mb") or 0) / 1024, 1) if gpu else None,
        "driver": gpu.get("driver"),
    }
