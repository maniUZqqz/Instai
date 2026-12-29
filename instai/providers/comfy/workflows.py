"""گردش‌کارهای نسخه‌دارِ ComfyUI: هر گردش‌کار (`WorkflowSpec`) یک شناسه، نسخه، طرحِ ورودی، فایل‌های مدلِ لازم، نودها و تخمینِ زمان دارد و الگوی JSONِ آن در پوشهٔ قالب‌ها (`{id}@{version}.json`) است. `WORKFLOWS` فهرستِ همه و `workflow_availability` می‌گوید کدام روی این رایانه آماده است. گردش‌کارِ تازه = یک ورودی اینجا + یک الگوی JSON.

Versioned ComfyUI workflow templates.

Each workflow declares its own input schema, hardware needs, licence and expected time; inputs are validated before the
graph is built. `workflow_availability()` tells which workflows can run on the ComfyUI that is up right now (nodes AND
model files), so nothing is assumed. Graph JSON adapted from Qasem processing-server/upmarket_comfyui_flask/workflows.
"""
from __future__ import annotations

import copy
import json
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from instai.agents.jsonschema_lite import repair, validate
from instai.providers.base import ProviderError
from instai.providers.comfy import wan_speed

TEMPLATE_DIR = Path(__file__).parent / "templates"
MODEL_EXT = (".safetensors", ".gguf", ".ckpt", ".pt", ".pth", ".bin", ".sft", ".onnx")

# Other names the same weights are published under. A workflow asks for the first name; whichever of these ComfyUI lists is used.
# (The owner's NMarketing graphs call the Comfy-Org FLUX checkpoint "FLUX.1 [dev] FP8.safetensors"; the download is flux1-dev-fp8.safetensors.)
MODEL_ALIASES: dict[str, list[str]] = {
    "FLUX.1 [dev] FP8.safetensors": ["flux1-dev-fp8.safetensors"],
    "animagine-xl-4.0-opt.safetensors": ["animagine-xl-4.0.safetensors"],
}
# Loader nodes that come from a custom node pack (not ComfyUI itself): the folder name inside custom_nodes that provides them and the
# optional download that installs it.
CUSTOM_NODE_PACKS: dict[str, dict] = {
    "UnetLoaderGGUF": {"folder_hint": "gguf", "package": "comfy-gguf", "name": "ComfyUI-GGUF"},
}


def _base(name: str) -> str:
    """نامِ فایل (بدونِ مسیر، با حروفِ کوچک)."""
    return name.replace("\\", "/").rsplit("/", 1)[-1].lower()


def match_model(fname: str, options) -> str | None:
    """مدخلِ فهرستِ یک loader که همین مدل است.

    The entry of a loader's list that IS this model: the exact name, else the same file name in a sub-folder (ComfyUI lists
    "wan\\\\file.safetensors"), case-insensitive, then the known aliases. None when ComfyUI does not have it."""
    opts = list(options or [])
    if fname in opts:
        return fname
    by_base: dict[str, str] = {}
    for o in opts:
        if isinstance(o, str):
            by_base.setdefault(_base(o), o)
    for name in [fname, *MODEL_ALIASES.get(fname, [])]:
        hit = by_base.get(_base(name))
        if hit:
            return hit
    return None


@dataclass
class WorkflowSpec:
    """مشخصاتِ یک گردش‌کار (شناسه، نسخه، نوع image/video، عنوان، VRAM، مجوز، مدل‌های لازم ...)."""

    id: str
    version: int
    kind: str                       # image | video
    title: str
    input_schema: dict
    bindings: dict[str, list[tuple[str, str]]]          # input name -> [(node id, input key)]
    required_nodes: list[str]
    required_models: list[tuple[str, str, str]]         # (loader node class, input key, file name)
    vram_gb: float
    licence: str
    licence_status: str             # verified | unverified
    expected_seconds: float         # planning estimate; replaced by measured values (see BENCHMARKS.md)
    estimate_source: str = "brief"
    notes: str = ""
    output_kind: str = "images"
    defaults: dict[str, Any] = field(default_factory=dict)
    prompt_suffix: str = ""         # appended to every prompt (quality tags a model was trained with)
    negative_base: str = ""         # always part of the negative prompt (a caller's negative is added to it, never replaces it)
    post_build: Any = None          # optional function(graph, data) -> graph: prune/adjust the built graph (e.g. unused reference images)

    @property
    def template_file(self) -> Path:
        """مسیرِ فایلِ الگوی JSON."""
        return TEMPLATE_DIR / f"{self.id}@{self.version}.json"

    def describe(self) -> dict:
        """خلاصهٔ گردش‌کار برای API و رابط."""
        return {"id": self.id, "version": self.version, "kind": self.kind, "title": self.title, "vram_gb": self.vram_gb,
                "licence": self.licence, "licence_status": self.licence_status, "expected_seconds": self.expected_seconds,
                "estimate_source": self.estimate_source, "required_nodes": self.required_nodes, "notes": self.notes,
                "input_schema": self.input_schema}

    def validate_inputs(self, inputs: dict) -> dict:
        """ورودی‌ها را با پیش‌فرض‌ها ترکیب، تعمیر و با طرح اعتبارسنجی می‌کند؛ خطا ⇐ ProviderError غیرِ قابلِ تلاش."""
        data = repair({**self.defaults, **inputs}, self.input_schema)
        errs = validate(data, self.input_schema)
        if errs:
            raise ProviderError("Invalid workflow input: " + "; ".join(errs), retryable=False, code="validation_error")
        return data

    def build(self, inputs: dict) -> dict:
        """ورودی‌های اعتبارسنجی‌شده ⇐ گرافِ API آمادهٔ صف (رونوشتِ عمیقِ قالب با بستن‌ها).

        Validated inputs -> a ready-to-queue API graph (deep copy of the template with bindings applied)."""
        data = self.validate_inputs(inputs)
        if self.prompt_suffix and data.get("prompt"):
            data["prompt"] = f"{data['prompt']}, {self.prompt_suffix}"
        if self.negative_base:
            data["negative_prompt"] = ", ".join(x for x in (data.get("negative_prompt") or "", self.negative_base) if x)
        graph = copy.deepcopy(json.loads(self.template_file.read_text(encoding="utf-8")))
        if data.get("seed") in (None, -1):
            data["seed"] = random.randint(1, 2**31 - 1)
        for name, targets in self.bindings.items():
            if name in data and data[name] is not None:
                for node_id, key in targets:
                    graph[node_id]["inputs"][key] = data[name]
        if self.post_build is not None:
            graph = self.post_build(graph, data)
        self._check_graph(graph)
        return graph

    @staticmethod
    def _check_graph(graph: dict) -> None:
        """گرافِ ساخته‌شده را وارسی می‌کند (هر نود class_type دارد و پیوندها به نودِ موجود می‌روند)."""
        for nid, node in graph.items():
            if "class_type" not in node:
                raise ProviderError(f"node {nid} has no class_type", retryable=False)
            for v in node.get("inputs", {}).values():
                if isinstance(v, list) and len(v) == 2 and str(v[0]) not in graph:
                    raise ProviderError(f"node {nid} links to missing node {v[0]}", retryable=False)

    def provenance(self, inputs: dict) -> dict:
        """اطلاعاتِ منشأ (گردش‌کار، نسخه، seed، پرامپت، اندازه، مدل) برای ثبت کنارِ دارایی."""
        d = self.validate_inputs(inputs)
        return {"workflow": self.id, "workflow_version": self.version, "seed": d.get("seed"), "prompt": d.get("prompt"),
                "width": d.get("width"), "height": d.get("height"), "model": [m[2] for m in self.required_models][:2]}


_IMG_SCHEMA = {
    "type": "object", "required": ["prompt"],
    "properties": {
        "prompt": {"type": "string", "minLength": 1},
        "negative_prompt": {"type": "string"},
        "width": {"type": "integer", "minimum": 256, "maximum": 2048},
        "height": {"type": "integer", "minimum": 256, "maximum": 2048},
        "seed": {"type": ["integer", "null"]},
        "steps": {"type": "integer", "minimum": 1, "maximum": 60},
        "checkpoint": {"type": "string", "minLength": 1},
        "filename_prefix": {"type": "string"},
    },
}

_VID_SCHEMA = {
    "type": "object", "required": ["prompt", "image"],
    "properties": {
        "prompt": {"type": "string", "minLength": 1},
        "negative_prompt": {"type": "string"},
        "image": {"type": "string", "minLength": 1},
        "width": {"type": "integer", "minimum": 256, "maximum": 1280},
        "height": {"type": "integer", "minimum": 256, "maximum": 1280},
        "length": {"type": "integer", "minimum": 5, "maximum": 121},
        "fps": {"type": "number", "minimum": 8, "maximum": 30},
        "seed": {"type": ["integer", "null"]},
        "filename_prefix": {"type": "string"},
    },
}

WORKFLOWS: dict[str, WorkflowSpec] = {
    "flux_dev_fp8_t2i": WorkflowSpec(
        id="flux_dev_fp8_t2i", version=1, kind="image", title="FLUX.1 [dev] FP8 - text to image (9:16)",
        input_schema=_IMG_SCHEMA,
        defaults={"width": 832, "height": 1472, "steps": 24, "seed": None, "negative_prompt": "", "checkpoint": "FLUX.1 [dev] FP8.safetensors"},
        bindings={"prompt": [("4", "text")], "negative_prompt": [("3", "text")], "width": [("5", "width")], "height": [("5", "height")],
                  "seed": [("2", "seed")], "steps": [("2", "steps")], "checkpoint": [("1", "ckpt_name")],
                  "filename_prefix": [("7", "filename_prefix")]},
        required_nodes=["CheckpointLoaderSimple", "KSampler", "CLIPTextEncode", "EmptyLatentImage", "VAEDecode", "SaveImage", "FluxGuidance"],
        required_models=[("CheckpointLoaderSimple", "ckpt_name", "FLUX.1 [dev] FP8.safetensors")],
        vram_gb=12, licence="FLUX.1 [dev] Non-Commercial License (weights); output use: see docs/MODELS.md", licence_status="unverified",
        expected_seconds=60, notes="Graph from the owner's NMarketing node. If the licence is not acceptable, test Qwen-Image / Z-Image (Apache-2.0) "
                                   "- add a template here and compare with the same seed."),
    "wan22_i2v_a14b_fp8": WorkflowSpec(
        id="wan22_i2v_a14b_fp8", version=1, kind="video", title="Wan 2.2 I2V A14B fp8 + lightx2v 8-step (480p, <=81 frames)",
        input_schema=_VID_SCHEMA, output_kind="video",
        defaults={"width": 480, "height": 832, "length": 81, "fps": 16.0, "seed": None, "negative_prompt": ""},
        bindings={"prompt": [("10", "text")], "negative_prompt": [("11", "text")], "image": [("1", "image")],
                  "width": [("12", "width")], "height": [("12", "height")], "length": [("12", "length")],
                  "fps": [("16", "fps")], "seed": [("13", "noise_seed")], "filename_prefix": [("17", "filename_prefix")]},
        required_nodes=["UNETLoader", "ModelSamplingSD3", "CLIPLoader", "VAELoader", "LoraLoaderModelOnly", "WanImageToVideo",
                        "KSamplerAdvanced", "VAEDecode", "CreateVideo", "SaveVideo", "LoadImage"],
        required_models=[("UNETLoader", "unet_name", "wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors"),
                         ("UNETLoader", "unet_name", "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors"),
                         ("CLIPLoader", "clip_name", "umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
                         ("VAELoader", "vae_name", "wan_2.1_vae.safetensors"),
                         ("LoraLoaderModelOnly", "lora_name", "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors")],
        vram_gb=12, licence="Apache-2.0 (Wan 2.2, umT5, VAE, lightx2v) - per Qasem manifest notes; re-verify", licence_status="unverified",
        expected_seconds=540, notes="Planning estimate from the brief: 8-10 min per 5 s shot on RTX 3060 12 GB. Measure with the benchmark."),
}


# ------------------------------------------------------------------ Phase 3: hero shots, references, anime candidates, LoRA

_VID_FLF_SCHEMA = {**_VID_SCHEMA, "required": ["prompt", "image", "image_end"],
                   "properties": {**_VID_SCHEMA["properties"], "image_end": {"type": "string", "minLength": 1}}}
_REF_SCHEMA = {
    "type": "object", "required": ["prompt", "image"],
    "properties": {
        "prompt": {"type": "string", "minLength": 1}, "negative_prompt": {"type": "string"}, "image": {"type": "string", "minLength": 1},
        "width": {"type": "integer", "minimum": 256, "maximum": 2048}, "height": {"type": "integer", "minimum": 256, "maximum": 2048},
        "seed": {"type": ["integer", "null"]}, "steps": {"type": "integer", "minimum": 1, "maximum": 60},
        "denoise": {"type": "number", "minimum": 0.2, "maximum": 1.0}, "checkpoint": {"type": "string", "minLength": 1},
        "filename_prefix": {"type": "string"},
    },
}
_WAN_BINDINGS = {"prompt": [("10", "text")], "negative_prompt": [("11", "text")], "image": [("1", "image")], "width": [("12", "width")],
                 "height": [("12", "height")], "length": [("12", "length")], "fps": [("16", "fps")], "seed": [("13", "noise_seed")],
                 "filename_prefix": [("17", "filename_prefix")]}
_WAN_COMMON_MODELS = [("CLIPLoader", "clip_name", "umt5_xxl_fp8_e4m3fn_scaled.safetensors"), ("VAELoader", "vae_name", "wan_2.1_vae.safetensors"),
                      ("LoraLoaderModelOnly", "lora_name", "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors")]
_WAN_NODES = ["ModelSamplingSD3", "CLIPLoader", "VAELoader", "LoraLoaderModelOnly", "KSamplerAdvanced", "VAEDecode", "CreateVideo", "SaveVideo", "LoadImage"]
_WAN_DEFAULTS = {"width": 480, "height": 832, "length": 81, "fps": 16.0, "seed": None, "negative_prompt": ""}

WORKFLOWS.update({
    "wan22_flf_a14b_fp8": WorkflowSpec(
        id="wan22_flf_a14b_fp8", version=1, kind="video", title="Wan 2.2 first/last frame (A14B fp8 + lightx2v 8-step): transitions and retakes",
        input_schema=_VID_FLF_SCHEMA, output_kind="video", defaults=_WAN_DEFAULTS,
        bindings={**_WAN_BINDINGS, "image_end": [("18", "image")]},
        required_nodes=["UNETLoader", "WanFirstLastFrameToVideo", *_WAN_NODES],
        required_models=[("UNETLoader", "unet_name", "wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors"),
                         ("UNETLoader", "unet_name", "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors"), *_WAN_COMMON_MODELS],
        vram_gb=12, licence="Apache-2.0 (Wan 2.2) - per Qasem manifest notes; re-verify", licence_status="unverified", expected_seconds=480,
        notes="Same models as the I2V workflow, with ComfyUI's WanFirstLastFrameToVideo node (as the NMarketing regen tool). Estimate only."),
    "anisora_v32_i2v_gguf": WorkflowSpec(
        id="anisora_v32_i2v_gguf", version=1, kind="video", title="Index-AniSora V3.2 (GGUF Q4_0 high/low) - anime I2V candidate",
        input_schema=_VID_SCHEMA, output_kind="video", defaults=_WAN_DEFAULTS, bindings=_WAN_BINDINGS,
        required_nodes=["UnetLoaderGGUF", *_WAN_NODES],
        required_models=[("UnetLoaderGGUF", "unet_name", "Index-Anisora-V3.2-High-Q4_0.gguf"),
                         ("UnetLoaderGGUF", "unet_name", "Index-Anisora-V3.2-Low-Q4_0.gguf"), *_WAN_COMMON_MODELS],
        vram_gb=12, licence="Apache-2.0 + extra restrictions for retraining/derivatives (bilibili/Index-anisora LICENSE); community GGUF conversion",
        licence_status="unverified", expected_seconds=540,
        notes="Needs the ComfyUI-GGUF custom node. Same sampler and lightx2v LoRA as plain Wan so the comparison is like for like. UNVERIFIED graph: never run on a real ComfyUI."),
    "animegen_i2v_gguf": WorkflowSpec(
        id="animegen_i2v_gguf", version=1, kind="video", title="AnimeGen I2V (AIdeaLab, GGUF Q4_K_M high/low) - anime I2V candidate",
        input_schema=_VID_SCHEMA, output_kind="video", defaults=_WAN_DEFAULTS, bindings=_WAN_BINDINGS,
        required_nodes=["UnetLoaderGGUF", *_WAN_NODES],
        required_models=[("UnetLoaderGGUF", "unet_name", "I2V_high_noise_Q4_K_M.gguf"), ("UnetLoaderGGUF", "unet_name", "I2V_low_noise_Q4_K_M.gguf"),
                         *_WAN_COMMON_MODELS],
        vram_gb=12, licence="Apache-2.0 (AIdeaLab; card tag commercial-use; Wan 2.2 base); community GGUF conversion", licence_status="unverified",
        expected_seconds=540, notes="Needs the ComfyUI-GGUF custom node. The model card recommends an RTX 4090 for the original weights; Q4_K_M is ~9.7 GB per expert. UNVERIFIED graph."),
    "flux_dev_fp8_img2img": WorkflowSpec(
        id="flux_dev_fp8_img2img", version=1, kind="image", title="FLUX.1 [dev] FP8 - keyframe from the character sheet (img2img, reference conditioning)",
        input_schema=_REF_SCHEMA,
        defaults={"width": 832, "height": 1472, "steps": 24, "seed": None, "negative_prompt": "", "denoise": 0.62, "checkpoint": "FLUX.1 [dev] FP8.safetensors"},
        bindings={"prompt": [("4", "text")], "negative_prompt": [("3", "text")], "image": [("9", "image")], "width": [("10", "width")], "height": [("10", "height")],
                  "seed": [("2", "seed")], "steps": [("2", "steps")], "denoise": [("2", "denoise")], "checkpoint": [("1", "ckpt_name")],
                  "filename_prefix": [("7", "filename_prefix")]},
        required_nodes=["CheckpointLoaderSimple", "KSampler", "CLIPTextEncode", "FluxGuidance", "LoadImage", "ImageScale", "VAEEncode", "VAEDecode", "SaveImage"],
        required_models=[("CheckpointLoaderSimple", "ckpt_name", "FLUX.1 [dev] FP8.safetensors")], vram_gb=12,
        licence="FLUX.1 [dev] Non-Commercial License (weights); output use: see docs/MODELS.md", licence_status="unverified", expected_seconds=70,
        notes="Core nodes only. The sheet is encoded and partly re-noised (denoise ~0.6) so the new keyframe keeps the character's look. Mid-confidence graph (standard img2img)."),
    "flux_dev_fp8_beside": WorkflowSpec(
        id="flux_dev_fp8_beside", version=1, kind="image", title="FLUX.1 [dev] FP8 - the same person beside a finished keyframe (half of a double picture)",
        input_schema={**_REF_SCHEMA, "required": ["prompt", "image", "mask"], "properties": {**_REF_SCHEMA["properties"], "mask": {"type": "string", "minLength": 1}}},
        defaults={"width": 896, "height": 800, "steps": 24, "seed": None, "negative_prompt": "", "denoise": 0.66, "checkpoint": "FLUX.1 [dev] FP8.safetensors"},
        bindings={"prompt": [("4", "text")], "negative_prompt": [("3", "text")], "image": [("9", "image")], "mask": [("12", "image")], "width": [("10", "width")],
                  "height": [("10", "height")], "seed": [("2", "seed")], "steps": [("2", "steps")], "denoise": [("2", "denoise")], "checkpoint": [("1", "ckpt_name")],
                  "filename_prefix": [("7", "filename_prefix")]},
        required_nodes=["CheckpointLoaderSimple", "KSampler", "CLIPTextEncode", "FluxGuidance", "LoadImage", "LoadImageMask", "SetLatentNoiseMask", "ImageScale", "VAEEncode",
                        "VAEDecode", "SaveImage"],
        required_models=[("CheckpointLoaderSimple", "ckpt_name", "FLUX.1 [dev] FP8.safetensors")], vram_gb=12,
        licence="FLUX.1 [dev] Non-Commercial License (weights); output use: see docs/MODELS.md", licence_status="unverified", expected_seconds=90,
        notes="Core nodes only. The mask keeps the finished half; the model paints the other half next to it, so both show the same person. Used by instai/production/same_person.py; "
              "the same graph runs in NMarketing (flux_beside)."),
    "qwen_image_edit_ref": WorkflowSpec(
        id="qwen_image_edit_ref", version=1, kind="image", title="Qwen-Image-Edit 2509 (4-step Lightning) - keyframe edited from the character sheet",
        input_schema={**_REF_SCHEMA, "required": ["prompt", "image"]},
        defaults={"seed": None, "steps": 4, "denoise": 1.0},
        bindings={"prompt": [("9", "prompt")], "image": [("7", "image")], "seed": [("12", "seed")], "steps": [("12", "steps")], "filename_prefix": [("14", "filename_prefix")]},
        required_nodes=["UNETLoader", "CLIPLoader", "VAELoader", "LoraLoaderModelOnly", "ModelSamplingAuraFlow", "CFGNorm", "TextEncodeQwenImageEditPlus",
                        "ImageScaleToTotalPixels", "VAEEncode", "KSampler", "VAEDecode", "SaveImage", "LoadImage"],
        required_models=[("UNETLoader", "unet_name", "qwen_image_edit_2509_fp8_e4m3fn.safetensors"), ("CLIPLoader", "clip_name", "qwen_2.5_vl_7b_fp8_scaled.safetensors"),
                         ("VAELoader", "vae_name", "qwen_image_vae.safetensors"), ("LoraLoaderModelOnly", "lora_name", "Qwen-Image-Edit-2509-Lightning-4steps-V1.0-bf16.safetensors")],
        vram_gb=12, licence="Apache-2.0 (Qwen-Image-Edit)", licence_status="unverified", expected_seconds=60,
        notes="UNVERIFIED graph written from ComfyUI's template documentation; the owner's ComfyUI has the Qwen-Image-Edit nodes but the model files must be downloaded."),
    "flux_dev_fp8_t2i_lora": WorkflowSpec(
        id="flux_dev_fp8_t2i_lora", version=1, kind="image", title="FLUX.1 [dev] FP8 + a character LoRA (text to image)",
        input_schema={**_IMG_SCHEMA, "properties": {**_IMG_SCHEMA["properties"], "lora_name": {"type": "string", "minLength": 1},
                                                    "lora_strength": {"type": "number", "minimum": 0.0, "maximum": 2.0}}},
        defaults={"width": 832, "height": 1472, "steps": 24, "seed": None, "negative_prompt": "", "checkpoint": "FLUX.1 [dev] FP8.safetensors", "lora_strength": 0.9},
        bindings={"prompt": [("4", "text")], "negative_prompt": [("3", "text")], "width": [("5", "width")], "height": [("5", "height")], "seed": [("2", "seed")],
                  "steps": [("2", "steps")], "checkpoint": [("1", "ckpt_name")], "filename_prefix": [("7", "filename_prefix")],
                  "lora_name": [("9", "lora_name")], "lora_strength": [("9", "strength_model"), ("9", "strength_clip")]},
        required_nodes=["CheckpointLoaderSimple", "LoraLoader", "KSampler", "CLIPTextEncode", "EmptyLatentImage", "VAEDecode", "SaveImage", "FluxGuidance"],
        required_models=[("CheckpointLoaderSimple", "ckpt_name", "FLUX.1 [dev] FP8.safetensors")], vram_gb=12,
        licence="FLUX.1 [dev] Non-Commercial License (weights)", licence_status="unverified", expected_seconds=65,
        notes="The LoRA file name is chosen at run time (a trained character LoRA); it is not part of availability."),
    "train_lora_flux": WorkflowSpec(
        id="train_lora_flux", version=1, kind="train", title="Train a character LoRA with ComfyUI's TrainLoraNode (UNVERIFIED, may not fit 12 GB)",
        input_schema={"type": "object", "required": ["folder"], "properties": {
            "folder": {"type": "string", "minLength": 1}, "steps": {"type": "integer", "minimum": 10, "maximum": 4000}, "rank": {"type": "integer", "minimum": 1, "maximum": 128},
            "learning_rate": {"type": "number", "minimum": 0.00001, "maximum": 0.01}, "seed": {"type": ["integer", "null"]}, "width": {"type": "integer", "minimum": 256, "maximum": 1536},
            "height": {"type": "integer", "minimum": 256, "maximum": 1536}, "checkpoint": {"type": "string", "minLength": 1}, "filename_prefix": {"type": "string"}}},
        defaults={"steps": 300, "rank": 16, "learning_rate": 0.0005, "seed": None, "width": 512, "height": 512, "checkpoint": "FLUX.1 [dev] FP8.safetensors"},
        bindings={"folder": [("2", "folder")], "steps": [("4", "steps")], "rank": [("4", "rank")], "learning_rate": [("4", "learning_rate")], "seed": [("4", "seed")],
                  "width": [("2", "width")], "height": [("2", "height")], "checkpoint": [("1", "ckpt_name")], "filename_prefix": [("5", "prefix")]},
        required_nodes=["CheckpointLoaderSimple", "LoadImageTextSetFromFolderNode", "VAEEncode", "TrainLoraNode", "SaveLoRANode"],
        required_models=[("CheckpointLoaderSimple", "ckpt_name", "FLUX.1 [dev] FP8.safetensors")], vram_gb=12,
        licence="FLUX.1 [dev] Non-Commercial License (weights)", licence_status="unverified", expected_seconds=1800,
        notes="UNVERIFIED: written from ComfyUI's training-node documentation and never run. Training a 12B model on a 12 GB card may run out of memory; the job reports that "
              "plainly and the before/after numbers decide whether a LoRA helps at all."),
    "sdxl_anime_t2i": WorkflowSpec(
        id="sdxl_anime_t2i", version=1, kind="image", title="Animagine XL 4.0 Opt (SDXL anime) - text to image (9:16 close: 768x1344)",
        input_schema=_IMG_SCHEMA,
        defaults={"width": 768, "height": 1344, "steps": 28, "seed": None, "negative_prompt": "", "checkpoint": "animagine-xl-4.0-opt.safetensors"},
        bindings={"prompt": [("4", "text")], "negative_prompt": [("3", "text")], "width": [("5", "width")], "height": [("5", "height")],
                  "seed": [("2", "seed")], "steps": [("2", "steps")], "checkpoint": [("1", "ckpt_name")], "filename_prefix": [("7", "filename_prefix")]},
        required_nodes=["CheckpointLoaderSimple", "KSampler", "CLIPTextEncode", "EmptyLatentImage", "VAEDecode", "SaveImage"],
        required_models=[("CheckpointLoaderSimple", "ckpt_name", "animagine-xl-4.0-opt.safetensors")], vram_gb=8,
        licence="CreativeML Open RAIL++-M (model card: commercial use allowed, use-based restrictions)", licence_status="unverified", expected_seconds=40,
        prompt_suffix="masterpiece, high score, great score, absurdres",
        negative_base="lowres, bad anatomy, bad hands, text, error, missing finger, extra digits, fewer digits, cropped, worst quality, low quality, "
                      "low score, bad score, average score, signature, watermark, username, blurry",
        notes="Optional download (asks first). Core ComfyUI nodes only; sampler and quality tags as the model card recommends (Euler a, CFG 5, 28 steps). "
              "Anime keyframes; NOT measured on the RTX 3060 yet."),
})


def get_workflow(id_: str) -> WorkflowSpec:
    """گردش‌کار را با شناسه برمی‌گرداند؛ ناشناخته ⇐ ProviderError."""
    try:
        return WORKFLOWS[id_]
    except KeyError:
        raise ProviderError(f"unknown workflow {id_}", retryable=False) from None


def _loader_options(object_info: dict, node: str, key: str) -> list[str] | None:
    """نامِ فایل‌های مدلی که یک گرهٔ loader پیشنهاد می‌کند.

    Model file names a loader node offers. Handles both /object_info shapes: [[names...], {...}] (classic) and
    ["COMBO", {"options": [names...]}] (newer nodes)."""
    try:
        spec = object_info[node]["input"]["required"][key]
        first = spec[0]
        if isinstance(first, list):
            return list(first)
        if first == "COMBO" and isinstance(spec[1], dict) and isinstance(spec[1].get("options"), list):
            return list(spec[1]["options"])
    except (KeyError, IndexError, TypeError):
        pass
    return None


def workflow_availability(nodes_or_info, ) -> list[dict]:
    """برای هر workflow: آیا روی این ComfyUI اجرا می‌شود؟ `nodes_or_info` همان `/object_info` (دیکشنری) یا فقط فهرستِ نامِ گره‌هاست.

    For each workflow: can it run on this ComfyUI? `nodes_or_info` is /object_info (dict) or just the node-name list.
    A model counts when ComfyUI lists it under any sub-folder, in any letter case, or under a known alias (`resolved` says which)."""
    info = nodes_or_info if isinstance(nodes_or_info, dict) else None
    names = set(info.keys()) if info is not None else set(nodes_or_info or [])
    out = []
    for w in WORKFLOWS.values():
        missing_nodes = [n for n in w.required_nodes if n not in names]
        missing_models: list[str] = []
        resolved: dict[str, str] = {}
        models_checked = False
        if info is not None:
            for node, key, fname in w.required_models:
                opts = _loader_options(info, node, key)
                if opts is not None:
                    models_checked = True
                    hit = match_model(fname, opts)
                    if hit is None:
                        missing_models.append(fname)
                    elif hit != fname:
                        resolved[fname] = hit
        out.append({"id": w.id, "title": w.title, "kind": w.kind, "available": not missing_nodes and not missing_models,
                    "missing_nodes": missing_nodes, "missing_models": missing_models, "models_checked": models_checked, "resolved": resolved,
                    "vram_gb": w.vram_gb, "licence": w.licence, "licence_status": w.licence_status})
    return out


def adapt_graph(graph: dict, info: dict | None) -> dict:
    """هر فایلِ مدلِ یک گراف را به نامی که همین ComfyUI فهرست می‌کند می‌رساند (زیرپوشه، حروف، نامِ دیگر).

    Point every model file of a graph at the name THIS ComfyUI lists (sub-folder, letter case, alias). Done right before a graph is
    queued, on the PC that runs it, so a worker PC with another folder layout works too. Unknown files are left as they are."""
    if not info:
        return graph
    for node in graph.values():
        cls = node.get("class_type")
        for key, value in list((node.get("inputs") or {}).items()):
            if isinstance(value, str) and value.lower().endswith(MODEL_EXT):
                opts = _loader_options(info, cls, key)
                if opts:
                    hit = match_model(value, opts)
                    if hit and hit != value:
                        node["inputs"][key] = hit
    # Wan 2.2 with its own accelerator on a PC that has the files (the same rule as NMarketing's node: wan_speed.py)
    return wan_speed.upgrade(graph, wan_speed.installed(info))[0]


# ------------------------------------------------------------------ character identity: up to three reference sheets in one picture (instai/identity)

def _multiref_prune(graph: dict, data: dict) -> dict:
    """گره‌های تصویرِ مرجع (و پیوندهایشان) را که این فراخوانی به کار نمی‌برد حذف می‌کند.

    Drop the reference-image nodes (and their links) that this call does not use: image2 / image3 are optional."""
    for n, (load, scale) in {"2": ("7b", "8b"), "3": ("7c", "8c")}.items():
        if data.get(f"image{n}"):
            continue
        for nid in (load, scale):
            graph.pop(nid, None)
        for node in graph.values():
            node.get("inputs", {}).pop(f"image{n}", None)
    return graph


WORKFLOWS["qwen_image_edit_multiref"] = WorkflowSpec(
    id="qwen_image_edit_multiref", version=1, kind="image", title="Qwen-Image-Edit 2509 (4-step Lightning) - a new picture from up to three character model sheets",
    input_schema={"type": "object", "required": ["prompt", "image"], "properties": {
        "prompt": {"type": "string", "minLength": 1}, "negative_prompt": {"type": "string"}, "image": {"type": "string", "minLength": 1}, "image2": {"type": "string"},
        "image3": {"type": "string"}, "width": {"type": "integer", "minimum": 256, "maximum": 2048}, "height": {"type": "integer", "minimum": 256, "maximum": 2048},
        "seed": {"type": ["integer", "null"]}, "steps": {"type": "integer", "minimum": 1, "maximum": 60}, "filename_prefix": {"type": "string"}}},
    defaults={"seed": None, "steps": 4, "width": 832, "height": 1472},
    bindings={"prompt": [("9", "prompt")], "image": [("7", "image")], "image2": [("7b", "image")], "image3": [("7c", "image")], "seed": [("12", "seed")], "steps": [("12", "steps")],
              "width": [("11", "width")], "height": [("11", "height")], "filename_prefix": [("14", "filename_prefix")]},
    required_nodes=["UNETLoader", "CLIPLoader", "VAELoader", "LoraLoaderModelOnly", "ModelSamplingAuraFlow", "CFGNorm", "TextEncodeQwenImageEditPlus", "ImageScaleToTotalPixels",
                    "EmptySD3LatentImage", "KSampler", "VAEDecode", "SaveImage", "LoadImage"],
    required_models=[("UNETLoader", "unet_name", "qwen_image_edit_2509_fp8_e4m3fn.safetensors"), ("CLIPLoader", "clip_name", "qwen_2.5_vl_7b_fp8_scaled.safetensors"),
                     ("VAELoader", "vae_name", "qwen_image_vae.safetensors"), ("LoraLoaderModelOnly", "lora_name", "Qwen-Image-Edit-2509-Lightning-4steps-V1.0-bf16.safetensors")],
    vram_gb=12, licence="Apache-2.0 (Qwen-Image-Edit)", licence_status="unverified", expected_seconds=75, post_build=_multiref_prune,
    notes="Same models as qwen_image_edit_ref. UNVERIFIED graph (never run on a real ComfyUI): written from ComfyUI's Qwen-Image-Edit-2509 template; the text-encode node takes up to three "
          "reference images, the latent is an empty 9:16 canvas so the picture is a NEW scene with the characters of the sheets. This is the open (Apache-2.0) counterpart of IP-Adapter / PuLID-style conditioning.")


# ------------------------------------------------------------------ FLUX.2 klein: a new picture that SEES up to three finished pictures (the same character in every shot)

_KLEIN_REFS = {"image": ("20", "21", "22", "23", "24"), "image2": ("30", "31", "32", "33", "34"), "image3": ("40", "41", "42", "43", "44")}


def _klein_prune(graph: dict, data: dict) -> dict:
    """عکس‌های مرجعِ بی‌استفاده را با گره‌هایشان برمی‌دارد و زنجیرهٔ مرجع‌ها را دوباره به راهنما می‌بندد؛ اندازه مضربِ ۱۶ می‌شود (خواستِ مدل).

    Drop the unused reference pictures and tie the chain of the used ones to the guider again."""
    pos, neg = ["4", 0], ["5", 0]
    for name, (load, scale, code, to_pos, to_neg) in _KLEIN_REFS.items():
        if not data.get(name):
            for nid in (load, scale, code, to_pos, to_neg):
                graph.pop(nid, None)
            continue
        graph[to_pos]["inputs"]["conditioning"], graph[to_neg]["inputs"]["conditioning"] = pos, neg
        pos, neg = [to_pos, 0], [to_neg, 0]
    graph["6"]["inputs"]["positive"], graph["6"]["inputs"]["negative"] = pos, neg
    for nid in ("7", "10"):
        for side in ("width", "height"):
            graph[nid]["inputs"][side] = max(256, round(int(graph[nid]["inputs"][side]) / 16) * 16)
    return graph


WORKFLOWS["flux2_klein_refs"] = WorkflowSpec(
    id="flux2_klein_refs", version=1, kind="image", title="FLUX.2 klein 4B FP8 - the same characters in a new scene, from up to three finished pictures (4 steps)",
    input_schema={**WORKFLOWS["qwen_image_edit_multiref"].input_schema, "required": ["prompt"]},      # بی عکس هم کار می‌کند: عکسِ اولِ شخصیت با همین مدل
    defaults={"seed": None, "steps": 4, "width": 832, "height": 1472},
    bindings={"prompt": [("4", "text")], "image": [("20", "image")], "image2": [("30", "image")], "image3": [("40", "image")], "seed": [("8", "noise_seed")], "steps": [("7", "steps")],
              "width": [("7", "width"), ("10", "width")], "height": [("7", "height"), ("10", "height")], "filename_prefix": [("13", "filename_prefix")]},
    required_nodes=["UNETLoader", "CLIPLoader", "VAELoader", "CLIPTextEncode", "ConditioningZeroOut", "LoadImage", "ImageScaleToTotalPixels", "VAEEncode", "ReferenceLatent", "CFGGuider",
                    "Flux2Scheduler", "RandomNoise", "KSamplerSelect", "EmptyFlux2LatentImage", "SamplerCustomAdvanced", "VAEDecode", "SaveImage"],
    required_models=[("UNETLoader", "unet_name", "flux-2-klein-4b-fp8.safetensors"), ("CLIPLoader", "clip_name", "qwen_3_4b_fp8_mixed.safetensors"), ("VAELoader", "vae_name", "flux2-vae.safetensors")],
    vram_gb=10, licence="Apache-2.0 (FLUX.2 klein 4B, Qwen3 4B text encoder, FLUX.2 VAE)", licence_status="verified", expected_seconds=45, estimate_source="measured", post_build=_klein_prune,
    notes="Core nodes only. Measured on the RTX 3060 (2026-12-28): 28-50 s a picture at 768x1344 when the model is loaded; a cartoon character kept its face, hair and clothes in 5 of 5 new scenes. "
          "Without a picture it draws from the text alone (the first picture of a character, so the whole film has one hand). Used by instai/production/same_person.py and by locked identities (identity/service.py). NOT for drawing a checked body movement from its guide: it drew a third arm or leg in both squats; there it only changes the head of the finished picture.")
