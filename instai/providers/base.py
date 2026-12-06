"""رابط‌های تایپ‌شدهٔ ارائه‌دهندگان: `TextProvider` (تولیدِ متن)، `LLMResult` و `ProviderError` (خطای ارائه‌دهنده با فیلدهای retryable، code، wait و متنِ فارسی). آداپتورهای واقعی کنارِ همین فایل‌اند.

Typed provider interfaces. Concrete adapters live next to this file."""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any


class ProviderError(Exception):
    """یک ارائه‌دهنده نتوانست کارش را بکند.

    A provider could not do its job. `retryable` tells the job queue whether trying again can help.

    `fa` is an optional plain-Persian explanation that says what to do; the job shows it first and keeps the English technical
    text below it (see `user_text`)."""

    def __init__(self, message: str, *, retryable: bool = True, code: str = "provider_unavailable", fa: str = "", wait: str = ""):
        """پیام، قابلِ‌تلاش بودن، کدِ خطا، متنِ فارسیِ کاربر و `wait` (اگر «سرویس هنوز نیست» است نه خطای واقعی) را نگه می‌دارد."""
        super().__init__(message)
        self.retryable = retryable
        self.code = code
        self.fa = fa
        # `wait` (e.g. "comfy_down") says: this is not a real failure, a computer / service is just not there yet - the job WAITS
        # for it instead of failing (jobs/queue.py WAIT_CODES). `code` stays what it was, so callers and tests that read it do not change.
        self.wait = wait

    def user_text(self) -> str:
        """اول خطِ فارسی (اگر هست) و بعد متنِ فنیِ انگلیسی.

        Persian line first (when there is one), then the English technical text: what a failed job stores."""
        return f"{self.fa}\n{self}" if self.fa else str(self)


@dataclass
class LLMResult:
    """نتیجهٔ یک فراخوانیِ مدلِ متنی: متن، نامِ ارائه‌دهنده و مدل، ثانیه، شمارِ توکن‌ها."""

    text: str
    provider: str
    model: str
    seconds: float = 0.0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    tokens_per_second: float | None = None
    raw: dict[str, Any] = field(default_factory=dict)


class TextProvider(abc.ABC):
    """تولیدِ متن؛ `resource` می‌گوید فراخوانی چه چیزی را اشغال می‌کند.

    Text generation. `resource` says what the call occupies: "gpu" (local model), "net" (remote API) or "cpu"."""

    name = "base"
    resource = "net"
    licence = ""

    @abc.abstractmethod
    def generate(self, messages: list[dict], *, schema: dict | None = None, temperature: float = 0.4,
                 max_tokens: int = 4096, task: str | None = None, meta: dict | None = None,
                 model: str | None = None, timeout: float = 600) -> LLMResult:
        """`messages` فهرستی از `{"role": "system"|"user"|"assistant", "content": ...}`؛ متنِ تولیدی را برمی‌گرداند.

        messages: [{"role": "system"|"user"|"assistant", "content": str}].

        `schema` is a JSON schema the answer should follow (used natively when the backend supports it).
        `task` / `meta` are only read by the fake provider; real providers ignore them.
        """

    @abc.abstractmethod
    def health(self) -> dict:
        """`{"ok": bool, "detail": ...}` سلامتِ ارائه‌دهنده.

        {"ok": bool, "detail": str, "models": [str]}  - never raises."""

    def list_models(self) -> list[str]:
        """فهرستِ مدل‌های در دسترس (از `health()`)."""
        return self.health().get("models", [])

    def unload(self) -> None:
        """اگر این ارائه‌دهنده حافظهٔ GPU نگه داشته آزادش می‌کند.

        Free GPU memory if this provider holds any."""

    @property
    def model(self) -> str:
        """نامِ مدلِ جاری (پیش‌فرض خالی)."""
        return ""
