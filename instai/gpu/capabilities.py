"""«این رایانه چه می‌تواند» برای کارهای GPU (مسیردهی؛ رایانهٔ دوم هم همین را گزارش می‌دهد): توان‌ها (comfy، صدا، دانلود...)، VRAM و نیازِ هر نوعِ کار.

What THIS PC can do for the GPU tasks (used for routing and reported by worker PCs).

Capability names: `gpu`; `comfy:<workflow id>` (the ComfyUI on this PC has the nodes and model files); `voice:moss`, `voice:sfx`, `voice:hear` (speech recognition with word times),
`text:ollama` (a text model in Ollama), `text:vision` (one that sees pictures), `remotion` (motion graphics), `voice:music`, `voice:piper`, `voice:pocket`, `video:guard` (whole-frame video guard, CPU), `image:depth_move` (depth camera on a still, CPU), `image:action` (anime action from drawings, CPU), `video:lipsync` (LatentSync). Detected at call time, never hard-coded.
"""
from __future__ import annotations

import time

TASK_NEEDS = {"voice.tts": lambda p: [f"voice:{p.get('engine')}"] if p.get("engine") in ("moss", "piper", "pocket") else [],
              "voice.hear": lambda p: ["voice:hear"], "voice.sfx": lambda p: ["voice:sfx"], "voice.music": lambda p: ["voice:music"],
              "comfy.graph": lambda p: [f"comfy:{p['workflow']}"] if p.get("workflow") else [], "bench.node": lambda p: [], "download.pack": lambda p: ["downloads"],
              "video.guard": lambda p: ["video:guard"], "image.move": lambda p: ["image:depth_move"], "image.action": lambda p: ["image:action"], "video.lipsync": lambda p: ["video:lipsync"], "text.chat": lambda p: ["text:ollama"],
                                                      "remotion.run": lambda p: ["remotion"]}
# free VRAM a task needs before it may start on a PC (MB); 0 = no GPU needed
VRAM_NEED = {"comfy": 10500, "moss": 9500, "hear": 2500, "sfx": 8000, "music": 7000, "lipsync": 4000, "piper": 0, "pocket": 0}


def local_capabilities(refresh: bool = False) -> dict:
    """توان‌های همین رایانه (فهرستِ caps، نامِ GPU، VRAM کل/آزاد، مدل‌های موجود) را می‌سازد."""
    from instai.core import hardware, runtime
    from instai.gpu import engines, guard
    from instai.providers.audio import services
    from instai.providers.tts import MossTTS, PiperTTS, PocketTTS
    from instai.voicetone import ear

    caps: list[str] = ["downloads"]            # every PC with the downloader can fetch models for itself (scripts/download_models.py)
    gpu = hardware.gpu_status()
    if gpu:
        caps.append("gpu")
    info = hardware.comfy_object_info(runtime.comfyui_url(), force=refresh)
    workflows: dict = {}
    startable = False
    if info is not None:
        from instai.providers.comfy.workflows import workflow_availability

        for w in workflow_availability(info):
            workflows[w["id"]] = {"available": w["available"], "missing": (w["missing_models"] + w["missing_nodes"])[:4]}
            if w["available"]:
                caps.append(f"comfy:{w['id']}")
    else:
        # ComfyUI is not running but model discovery found it with a launcher: what its files allow counts, and the task starts it
        try:
            from instai.core import model_status

            workflows = model_status.workflows_ready_on_disk()
        except Exception:  # noqa: BLE001 - detection must never break routing
            workflows = {}
        startable = bool(workflows)
        caps += [f"comfy:{wid}" for wid, w in workflows.items() if w["available"]]
    voices: dict = {}
    for key, ok in (("moss", MossTTS().available()[0]), ("piper", PiperTTS().available()[0]), ("pocket", PocketTTS().available()[0]),
                    ("sfx", services.installed("sfx") or services.health("sfx", 0.5)["status"] == "ready"),
                    ("music", services.installed("music") or services.health("music", 0.5)["status"] == "ready")):
        voices[key] = bool(ok)
        if ok:
            caps.append(f"voice:{key}")
    if gpu and ear.command():
        caps.append("voice:hear")
    try:
        if guard.find():
            caps.append(guard.CAPABILITY)
        if engines.depth():
            caps.append(engines.DEPTH)
        if engines.action():
            caps.append(engines.ACTION)
        if gpu and engines.lips():
            caps.append(engines.LIPS)
    except Exception:  # noqa: BLE001 - detection must never break routing
        pass
    text = text_models()
    if text["models"]:
        caps += ["text:ollama"] + (["text:vision"] if text["vision"] else [])
    if _remotion_ready():
        caps.append("remotion")
    return {"caps": sorted(set(caps)), "gpu_name": (gpu or {}).get("name") or "", "vram_total_mb": int((gpu or {}).get("total_mb") or 0),
            "vram_free_mb": int(((gpu or {}).get("total_mb") or 0) - ((gpu or {}).get("used_mb") or 0)) if gpu else 0,
            "models": {"comfyui": info is not None, "comfyui_startable": startable, "workflows": workflows, "voices": voices, "text": text}}


def _remotion_ready() -> bool:
    """آیا موتورِ موشن‌گرافیک (Node و مرورگر) روی همین رایانه آماده است؟ خطا ⇐ نه."""
    try:
        from instai.remotion import toolchain

        return bool(toolchain.status()["ready"])
    except Exception:  # noqa: BLE001 - detection must never break routing
        return False


#: آخرین جوابِ درستِ Ollama و وقتش: کارتِ شلوغ (بار شدنِ مدل، ساختِ کلیپ) گاهی جواب را چند ثانیه عقب می‌اندازد
_TEXT_SEEN: dict = {"at": 0.0, "value": None}
TEXT_KEEPS = 900


def text_models() -> dict:
    """همان `_ask_text_models`، با این فرق که «دیر جواب داد» را «مدلی نیست» نمی‌فهمد: تا یک ربع آخرین جوابِ درست می‌ماند.
    برنامه‌ای که واقعاً بسته است (پورت بسته) همان لحظه خالی می‌شود."""
    got = _ask_text_models()
    if got["models"]:
        _TEXT_SEEN.update(at=time.time(), value={k: v for k, v in got.items() if k != "late"})
    elif got.pop("late", False) and _TEXT_SEEN["value"] and time.time() - _TEXT_SEEN["at"] < TEXT_KEEPS:
        return dict(_TEXT_SEEN["value"])
    got.pop("late", None)
    return got


def _ask_text_models() -> dict:
    """مدل‌های متنِ Ollamaِ همین رایانه و آن که برای کارتش مناسب است: `{models, default}`؛ خاموش ⇐ خالی. `vision` = مدلی که عکس می‌بیند. هرگز خطا نمی‌دهد."""
    from instai.core import runtime
    from instai.providers.ollama import OllamaProvider

    try:
        p = OllamaProvider(runtime.ollama_url())
        said = p.health()
        models = said.get("models") or []
        if not models and "Timeout" in str(said.get("detail") or ""):
            return {"models": [], "default": "", "vision": "", "late": True}
        from instai.identity.check import _vision_model

        return {"models": models[:40], "default": p.effective_model() if models else "", "vision": _vision_model(runtime.ollama_url()) if models else ""}
    except Exception:  # noqa: BLE001 - detection must never break routing
        return {"models": [], "default": "", "vision": ""}


def needs_for(kind: str, payload: dict) -> list[str]:
    """توان‌های لازمِ یک کار (kind و payload) را برمی‌گرداند."""
    fn = TASK_NEEDS.get(kind)
    return fn(payload) if fn else []


def vram_for(kind: str, payload: dict) -> int:
    """حافظهٔ تقریبیِ لازمِ یک کار به مگابایت (۰ = نامشخص)."""
    if kind == "comfy.graph" or kind == "bench.node":
        return VRAM_NEED["comfy"]
    if kind == "voice.tts":
        return VRAM_NEED.get(str(payload.get("engine") or "moss"), VRAM_NEED["moss"])
    if kind == "video.lipsync":
        return VRAM_NEED["lipsync"]
    if kind == "voice.hear":
        return VRAM_NEED["hear"]
    if kind == "voice.sfx":
        return VRAM_NEED["sfx"]
    if kind == "voice.music":
        return VRAM_NEED["music"]
    return 0
