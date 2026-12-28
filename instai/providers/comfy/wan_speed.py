#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""شتاب‌دهندهٔ درستِ Wan 2.2: گرافِ ویدیویی که سایت می‌فرستد، روی سیستمی که فایلِ تازه را دارد خودکار با آن اجرا می‌شود.

چرا (۱۴۰۵/۱۰/۰۷): گراف‌های ما Wan 2.2 را با LoRA ِ شتاب‌دهندهٔ Wan 2.1 و شدتِ ۳ و ۱٫۵ اجرا می‌کردند؛ حرکتِ آدم‌ها کُند و ساختگی می‌شد و هر ویدیو دو برابر زمان می‌برد.
LoRA ِ رسمیِ ۲٫۲ (lightx2v، نسخهٔ ۱۰۲۲، Apache-2.0) شدتِ ۱، shift ِ ۵ و ۴ گام می‌خواهد.

چرا در خودِ گره، نه در گرافِ سایت: همهٔ گره‌ها فایلِ تازه را هم‌زمان ندارند. سایت همان گرافِ همیشگی را می‌فرستد؛ گره‌ای که فایل را دارد تعویض می‌کند و بقیه
مثلِ پیش کار می‌کنند، پس هیچ ویدیویی به‌خاطرِ نبودِ فایل نمی‌ماند.

تابع‌ها:
    upgrade(graph, loras, mode="")   ⇒ (گراف، یادداشت)؛ گرافِ ورودی دست نمی‌خورد
    installed(object_info)           ⇒ فهرستِ LoRA هایی که ComfyUI می‌شناسد

فراخوان: agent.comfy_run در NM؛ providers/comfy/workflows.adapt_graph در InstAI (رونوشتِ همین فایل: instai/providers/comfy/wan_speed.py). پایتونِ خالص، بی شبکه.
"""
import copy

OLD = "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors"
HIGH = "wan2.2_i2v_A14b_high_noise_lora_rank64_lightx2v_4step_1022.safetensors"
LOW = "wan2.2_i2v_A14b_low_noise_lora_rank64_lightx2v_4step_1022.safetensors"
SHIFT = 5.0
#: fast = ۴ گام، نسخهٔ رسمی · steady = ۸ گام · best = دو گامِ اول بی شتاب‌دهنده (حرکتِ آزادتر، کندتر) · old = بی تعویض
MODES = ("fast", "steady", "best", "old")
DEFAULT = "fast"


def _base(name):
    """نامِ فایل بی پوشه (ComfyUI روی ویندوز «پوشه\\فایل» می‌دهد)."""
    return str(name or "").replace("\\", "/").rsplit("/", 1)[-1]


def installed(object_info):
    """فهرستِ LoRA های نصب‌شده از پاسخِ /object_info ِ ComfyUI؛ شکلِ ناشناخته ⇒ []."""
    try:
        spec = object_info["LoraLoaderModelOnly"]["input"]["required"]["lora_name"]
        names = spec[0] if isinstance(spec[0], (list, tuple)) else (spec[1] or {}).get("options") or []
        return [str(n) for n in names]
    except (KeyError, IndexError, TypeError):
        return []


def _source(graph, node):
    """گره‌ای که ورودیِ `model` از آن می‌آید: (شناسه، گره) یا (None, {})."""
    link = ((graph.get(node) or {}).get("inputs") or {}).get("model")
    key = str(link[0]) if isinstance(link, (list, tuple)) and link else None
    return (key, graph[key]) if key in graph else (None, {})


def _branch(graph, sampler):
    """شاخهٔ یک نمونه‌بردار: {"lora", "shift", "unet"} یا None اگر شکلش «Wan 2.2 با شتاب‌دهندهٔ قدیمی» نیست."""
    lora, node = _source(graph, sampler)
    if node.get("class_type") != "LoraLoaderModelOnly" or _base(node["inputs"].get("lora_name")) != OLD:
        return None
    shift, node = _source(graph, lora)
    if node.get("class_type") != "ModelSamplingSD3":
        return None
    _unet, node = _source(graph, shift)
    name = _base((node.get("inputs") or {}).get("unet_name")).lower()
    noise = "high" if "high_noise" in name else "low" if "low_noise" in name else ""
    return {"lora": lora, "shift": shift, "noise": noise} if noise and "wan2.2" in name else None


def upgrade(graph, loras, mode=""):
    """شتاب‌دهندهٔ ۲٫۱ را با ۲٫۲ عوض می‌کند، اگر هر دو فایلِ تازه نصب باشد و گراف همان شکلِ شناخته‌شده باشد.

    graph: گرافِ API ِ ComfyUI. loras: نام‌هایی که ComfyUI می‌شناسد. mode: یکی از MODES؛ خالی ⇒ DEFAULT.
    خروجی: (گراف، یادداشت)؛ یادداشتِ خالی یعنی دست نخورد و همان گرافِ ورودی برگشت."""
    mode = mode if mode in MODES else DEFAULT
    have = {_base(n): n for n in loras or []}
    if mode == "old" or HIGH not in have or LOW not in have or not isinstance(graph, dict):
        return graph, ""
    samplers = [k for k, n in graph.items() if isinstance(n, dict) and n.get("class_type") == "KSamplerAdvanced"]
    branch = {k: _branch(graph, k) for k in samplers}
    if len(samplers) != 2 or not all(branch.values()) or {b["noise"] for b in branch.values()} != {"high", "low"}:
        return graph, ""
    hi, lo = sorted(samplers, key=lambda k: branch[k]["noise"])
    g = copy.deepcopy(graph)
    for k, name in ((hi, HIGH), (lo, LOW)):
        g[branch[k]["lora"]]["inputs"].update(lora_name=have[name], strength_model=1.0)
        g[branch[k]["shift"]]["inputs"]["shift"] = SHIFT
    steps = 4 if mode == "fast" else 8
    g[hi]["inputs"].update(steps=steps, cfg=1.0, start_at_step=0, end_at_step=steps // 2)
    g[lo]["inputs"].update(steps=steps, cfg=1.0, start_at_step=steps // 2)
    if mode == "best":
        free = "wan_free"
        g[free] = copy.deepcopy(g[hi])
        g[free]["inputs"].update(model=[branch[hi]["shift"], 0], cfg=3.5, end_at_step=2, add_noise="enable", return_with_leftover_noise="enable")
        g[hi]["inputs"].update(start_at_step=2, add_noise="disable", latent_image=[free, 0], return_with_leftover_noise="enable")
    return g, "wan22-1022-%s" % mode
