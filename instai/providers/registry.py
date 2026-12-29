"""کدام ارائه‌دهندهٔ متن وجود دارد و کدام فعال است؛ در زمانِ فراخوانی تشخیص داده می‌شود نه سخت‌کد. `get_text_provider()` را برای گرفتنِ مدلِ متنِ فعال صدا بزنید. فراخوان: agents/llm.py و core/api.py.

Which providers exist and which one is active. Availability is detected at call time, never hard-coded."""
from __future__ import annotations

import contextlib
import os

from instai.core import lightmode, settings_store

from .base import TextProvider
from .fake import FakeProvider
from .ollama import OllamaProvider
from .openai_compat import OpenAICompatProvider
from .remote_text import RemoteTextProvider

_OVERRIDE: TextProvider | None = None

PROVIDER_INFO = {
    "fake": {"label": "نمونه‌ی آزمایشی (Fake)", "resource": "cpu", "licence": "—",
             "note": "خروجی ساختگی برای آزمایش و نمایش؛ برای تولید واقعی نیست."},
    "ollama": {"label": "Ollama (محلی)", "resource": "gpu", "licence": "بسته به مدل",
               "note": "مدل‌ها روی کارت گرافیک اجرا می‌شوند."},
    "openai": {"label": "API سازگار با OpenAI (مثلاً MetisAI)", "resource": "net", "licence": "شرایط سرویس‌دهنده",
               "note": "نشانی و مدل در تنظیمات؛ کلید فقط در پرونده‌ی .env ذخیره می‌شود."},
}


def build_provider(name: str) -> TextProvider:
    """ارائه‌دهندهٔ متن را از روی نام و تنظیم‌ها می‌سازد (fake، openai یا پیش‌فرضِ ollama)."""
    if name == "fake":
        return FakeProvider()
    if name == "openai":
        return OpenAICompatProvider(settings_store.effective("openai_base_url"), settings_store.effective("openai_model"),
                                    settings_store.effective("openai_json_mode"))
    if lightmode.is_connected():                             # این سرور کارت ندارد: مدلِ متن روی سیستمِ پردازش است
        return RemoteTextProvider(settings_store.effective("ollama_model"))
    return OllamaProvider(settings_store.effective("ollama_url"), settings_store.effective("ollama_model"))


def active_provider_name() -> str:
    """نامِ ارائه‌دهندهٔ فعال (تنظیمِ `llm_provider`؛ ناشناخته ⇐ ollama)."""
    if _OVERRIDE is not None:
        return _OVERRIDE.name
    name = str(settings_store.effective("llm_provider") or "ollama")
    return name if name in PROVIDER_INFO else "ollama"


def get_text_provider(name: str | None = None) -> TextProvider:
    """ارائه‌دهندهٔ متنِ فعال یا با نامِ داده‌شده؛ در آزمون می‌تواند با `set_provider_for_tests` جایگزین شود."""
    if _OVERRIDE is not None and name is None:
        return _OVERRIDE
    lightmode.refuse()      # light server mode: neither the fake nor a remote model may answer (a made-up answer would look real)
    return build_provider(name or active_provider_name())


@contextlib.contextmanager
def use_provider(provider: TextProvider):
    """آزمون‌ها: یک نمونهٔ ارائه‌دهنده را اجباری می‌کند.

    Tests: force one provider instance (e.g. FakeProvider(fail_first=2)) for everything in the block."""
    global _OVERRIDE
    prev, _OVERRIDE = _OVERRIDE, provider
    try:
        yield provider
    finally:
        _OVERRIDE = prev


def set_provider_for_tests(provider: TextProvider | None) -> None:
    """یک ارائه‌دهندهٔ ثابت را برای آزمون‌ها جایگزین می‌کند (None = برداشتن)."""
    global _OVERRIDE
    _OVERRIDE = provider


_DESCRIBE_CACHE: dict = {"at": 0.0, "key": None, "value": None}


def describe_text_providers() -> list[dict]:
    """فهرستِ ارائه‌دهنده‌ها با سلامتِ زنده (۸ ثانیه کش).

    Provider list with live health (cached 8 s: health checks of a missing local service are slow to fail).
    In the light server mode no provider is asked at all: every row says «not here» and the sentence of the mode."""
    import time

    if lightmode.is_light():
        return [{"id": name, **info, "active": False, "ok": False, "detail": lightmode.MESSAGE_FA, "models": [], "model": ""}
                for name, info in PROVIDER_INFO.items()]

    key = (active_provider_name(), settings_store.effective("ollama_url"), settings_store.effective("openai_base_url"),
           settings_store.effective("ollama_model"), settings_store.effective("openai_model"), api_key_state()["set"])
    if _DESCRIBE_CACHE["key"] == key and time.time() - _DESCRIBE_CACHE["at"] < 8 and _OVERRIDE is None:
        return _DESCRIBE_CACHE["value"]
    active = active_provider_name()
    out = []
    for name, info in PROVIDER_INFO.items():
        p = build_provider(name) if not (_OVERRIDE and _OVERRIDE.name == name) else _OVERRIDE
        h = p.health()
        out.append({"id": name, **info, "active": name == active, "ok": h["ok"], "detail": h["detail"], "models": h["models"],
                    "model": p.model})
    _DESCRIBE_CACHE.update(at=time.time(), key=key, value=out)
    return out


def api_key_state() -> dict:
    """وضعیتِ کلیدِ API را بدونِ نشان‌دادنِ آن می‌گوید: {set, hint = چهار نویسهٔ آخر}."""
    key = os.environ.get("INSTAI_OPENAI_API_KEY", "")
    return {"set": bool(key), "hint": ("…" + key[-4:]) if len(key) >= 8 else ""}
