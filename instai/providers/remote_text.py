"""مدلِ متن روی سیستمِ پردازش: سایتِ بی‌کارتِ گرافیک، متن را به‌جای Ollamaِ خودش از رایانهٔ جفت‌شده می‌خواهد.

کارِ `text.chat` مثلِ عکس و صدا از `gpu.compute.run_task` می‌گذرد؛ پس اگر رایانه خاموش یا مشغول است، کار در صف می‌ماند و خودش ادامه می‌دهد.
فقط وقتی «سایتِ وصل‌شده» روشن است به کار می‌رود (`core/lightmode.is_connected`)؛ سازنده: `providers/registry.build_provider` و `agents/llm._build`.
نامش همان «ollama» است تا انتخابِ مدل در صفحه‌ها و تنظیمات عوض نشود.

Text on the paired processing PC (its Ollama), for the server that has no graphics card of its own."""
from __future__ import annotations

import base64
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

from . import glance
from .base import LLMResult, ProviderError, TextProvider

CAPABILITY, VISION = "text:ollama", "text:vision"
OFF_FA = "سیستمِ پردازش خاموش یا بی‌ارتباط است؛ کارها در صف می‌مانند و با روشن شدنش خودشان انجام می‌شوند."


def nodes(online_only: bool = False) -> list:
    """رایانه‌های جفت‌شده‌ای که مدلِ متن دارند؛ روشن‌ها اول."""
    from instai.gpu import compute
    from instai.jobs.models import WorkerNode

    live = [w for w in compute.online_workers() if CAPABILITY in (w.capabilities or [])]
    if online_only:
        return live
    seen = {w.pk for w in live}
    return live + [w for w in WorkerNode.objects.filter(enabled=True) if w.pk not in seen and CAPABILITY in (w.capabilities or [])]


def vision_model() -> str:
    """مدلِ بیناییِ رایانهٔ روشن، یا رشتهٔ خالی (وارسیِ عکس اختیاری است و منتظرِ روشن شدنِ رایانه نمی‌ماند)."""
    return next((str(_said(w)["vision"]) for w in nodes(online_only=True) if _said(w).get("vision")), "")


def chat_json(url: str, model: str, prompt: str, images: list[str]) -> dict:
    """یک پرسشِ تصویری که جوابش JSON است (`images`: عکس‌ها به base64): از Ollamaِ همین رایانه، یا در «سایتِ وصل‌شده» از سیستمِ پردازش. خطا بالا می‌رود."""
    import json

    from instai.core import lightmode

    messages = [{"role": "user", "content": prompt, "images": images}]
    if lightmode.is_connected():
        from instai.agents.runner import extract_json

        return extract_json(RemoteTextProvider(model).generate(messages, temperature=0.1).text)
    import requests

    r = requests.post(url.rstrip("/") + "/api/chat", json={"model": model, "stream": False, "format": "json", "options": {"temperature": 0.1}, "messages": messages}, timeout=300)
    r.raise_for_status()
    return json.loads(r.json()["message"]["content"])


def _pack(messages: list, folder: Path, model: str = "") -> tuple[list, dict]:
    """عکس‌های base64ِ پیام‌ها را (به اندازه‌ای که مدل می‌بیند: `glance.small`) فایل می‌کند تا با بستهٔ کار بروند، نه در ردیفِ پایگاه‌داده. خروجی: `(پیام‌ها با نامِ فایل، {نام: مسیر})`."""
    out, files = [], {}
    for m in messages:
        names = []
        for b64 in m.get("images") or []:
            name = f"image{len(files)}.bin"
            (folder / name).write_bytes(glance.small(base64.b64decode(b64), model))
            files[name] = folder / name
            names.append(name)
        out.append({**m, "images": names} if names else m)
    return out, files


def _said(node) -> dict:
    """آنچه رایانه دربارهٔ مدل‌های متنش گفته است: `{models, default, vision}`."""
    return (node.models_info or {}).get("text") or {}


class RemoteTextProvider(TextProvider):
    """Ollamaِ سیستمِ پردازش، از راهِ صفِ کارهای راه‌دور."""

    name, resource, licence = "ollama", "net", "بسته به مدل"

    def __init__(self, model: str = ""):
        """مدلِ خواسته‌شده را نگه می‌دارد؛ خالی ⇐ مدلی که خودِ آن رایانه مناسب می‌داند."""
        self._model = model or ""

    @property
    def model(self) -> str:
        """مدلِ انتخاب‌شده یا پیش‌فرضِ آن رایانه."""
        if self._model:
            return self._model
        found = nodes()
        return str(_said(found[0]).get("default") or "") if found else ""

    def effective_model(self) -> str:
        """همان `model` (برای رابط و گزارش)."""
        return self.model

    def health(self) -> dict:
        """روشن بودن و مدل‌های آن رایانه؛ هرگز خطا نمی‌دهد."""
        try:
            live, known = nodes(online_only=True), nodes()
        except Exception as e:  # noqa: BLE001 - پایگاهِ هنوز آماده نیست
            return {"ok": False, "detail": type(e).__name__, "models": []}
        models = sorted({m for w in (live or known) for m in _said(w).get("models") or []})
        return {"ok": bool(live), "detail": "روی سیستمِ پردازش: " + "، ".join(w.name for w in live) if live else OFF_FA, "models": models}

    def generate(self, messages, *, schema=None, temperature=0.4, max_tokens=4096, task=None, meta=None, model=None, timeout=600) -> LLMResult:
        """پرسش را به رایانهٔ پردازش می‌فرستد و متن را برمی‌گرداند؛ بیرون از کارِ صف (یک درخواستِ وب) هم کار می‌کند، با مهلتِ کوتاه."""
        from instai.gpu import compute
        from instai.jobs.context import current

        ctx = current()
        folder = Path(tempfile.mkdtemp(prefix="ask-"))
        try:
            packed, files = _pack(messages, folder, self.model)
            payload = {"model": model or self._model, "messages": packed, "schema": schema, "temperature": temperature, "max_tokens": max_tokens}
            res = compute.run_task(ctx or _WebRequest(), "text.chat", payload, inputs=files, needs=[VISION if files else CAPABILITY],
                                   **({} if ctx else {"timeout": 100, "wait_timeout": 30}))
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        try:
            r = res.result
            if not r.get("text"):
                raise ProviderError("the text model on the processing PC returned nothing", retryable=True, code="llm_empty", fa="مدلِ متن جوابی نداد؛ دوباره امتحان کنید.")
            return LLMResult(str(r["text"]), self.name, str(r.get("model") or self.model), float(r.get("seconds") or res.seconds),
                             r.get("prompt_tokens"), r.get("completion_tokens"), r.get("tokens_per_second"))
        finally:
            res.cleanup()


class _WebRequest:
    """جای `JobContext` برای پرسشی که مستقیم از یک صفحه می‌آید، نه از صف: لغو و گزارشِ پیشرفت ندارد."""

    job = SimpleNamespace(pk=None, priority=9)

    def check(self) -> None:
        """چیزی برای لغو نیست."""

    def _nothing(self, *a, **kw) -> None:
        """گزارشی لازم نیست."""

    waiting = progress = log = log_t = add_gpu_seconds = live = _nothing
