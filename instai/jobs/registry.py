"""جدولِ handlerها: نوعِ کار (مثل `story.script`) ⇐ تابعِ `fn(ctx)` که دیکشنریِ نتیجه برمی‌گرداند. handler را با دکوراتورِ `@handler(kind, resource=..., timeout=...)` در `jobs/handlers/*.py` ثبت کنید؛ کارگر فقط زمان‌بندی می‌کند.

Handler registry: job kind -> function(ctx) -> result dict. Handlers are plain functions; the worker owns scheduling."""
from __future__ import annotations

from typing import Callable

HANDLERS: dict[str, Callable] = {}
_RESOURCE: dict[str, Callable | str] = {}
_TIMEOUT: dict[str, int] = {}


def handler(kind: str, *, resource: str | Callable[[dict], str] = "cpu", timeout: int = 3600):
    """یک handler را ثبت می‌کند؛ `resource` یکی از «cpu» | «gpu» | «net» یا تابعی از payload است.

    Register a handler. `resource` is "cpu" | "gpu" | "net" or a function of the payload (e.g. depends on the provider)."""
    def deco(fn: Callable) -> Callable:
        """تابع را در جدولِ handlerها (و منبع و مهلتِ پیش‌فرضِ آن نوع کار) ثبت می‌کند و همان تابع را برمی‌گرداند."""
        HANDLERS[kind] = fn
        _RESOURCE[kind] = resource
        _TIMEOUT[kind] = timeout
        return fn
    return deco


def default_resource(kind: str, payload: dict) -> str:
    """منبعِ پیش‌فرضِ یک نوعِ کار (cpu/gpu/net)؛ می‌تواند تابعی از payload باشد."""
    r = _RESOURCE.get(kind, "cpu")
    return r(payload) if callable(r) else r


def default_timeout(kind: str) -> int:
    """مهلتِ پیش‌فرضِ یک نوعِ کار به ثانیه (۳۶۰۰ اگر ثبت نشده)."""
    return _TIMEOUT.get(kind, 3600)


def load_handlers() -> None:
    """همهٔ ماژول‌های handler را import می‌کند تا دکوراتورها اجرا شوند.

    Import every handler module so the decorators run."""
    from . import handlers  # noqa: F401
