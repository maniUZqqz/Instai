"""شناسهٔ کانال، سایت و شماره‌ای که مدل روی صحنه می‌نویسد فقط می‌تواند مالِ خودِ کانال یا گفتهٔ روایت باشد. برگرفته از NMarketing (apps/common/contacts.py، ۴٫۵۶).

Why: in real NMarketing motions the model ended two ads with web addresses that do not exist («www.chaghar.com»); the end card of an episode (`social_cta`) has the same
weakness, and its sample handle «@example» invites the model to copy it. A viewer sent to a stranger's page is a lost follower, or worse.

`true_contacts(value, handle=, channel=, known=)` walks the scenes: an unknown site, e-mail or phone is removed, an unknown @handle becomes the page's own handle; an end card
that is left without a handle shows the channel's name. «Known» = the page's handle, the narration, the series text. Used by motion_plan.role.write_plan; test: tests/test_motion_contacts.py.
"""
from __future__ import annotations

import re

_TLD = r"(?:com|net|org|ir|io|shop|store|app|co|me|info|biz|site|online|tv|xyz|link|dev|ai|edu|gov|uk|de|tr|ae)"
EMAIL = re.compile(r"[\w.+\-]+@(?:[a-z0-9\-]+\.)+[a-z]{2,}", re.I)
SITE = re.compile(r"(?<![\w@.\-])(?:https?://)?((?:[a-z0-9\-]+\.)+" + _TLD + r")\b(?:/[^\s،؛)»]*)?", re.I)
PHONE = re.compile(r"(?<![\d۰-۹])(?:(?:[+＋]|00|۰۰)?98|[+＋]?۹۸|[0۰])[\s\-]?[1-9۱-۹](?:[\s\-]?[0-9۰-۹]){8,9}(?![\d۰-۹])")
HANDLE = re.compile(r"(?<![\w.])@([A-Za-z][\w.]{2,29})")
_EDGES = re.compile(r"[\s|،:؛\-–—•]+$|^[\s|،:؛\-–—•]+")
#: فیلدهایی که نوشتهٔ روی صفحه نیستند (نوع، تصویر، منبعِ راستی‌آزمایی‌شده)
_NOT_TEXT = {"type", "id", "image", "src", "logo", "icon", "source", "platform"}


def _fix(text: str, own: str, known: str) -> str:
    """یک نوشته با راه‌های تماسِ درست؛ چیزی برای درست‌کردن نبود ⇒ همان نوشته."""
    keep = lambda m: m.group(0) if m.group(0).lower() in known else ""  # noqa: E731
    out = PHONE.sub(keep, SITE.sub(keep, EMAIL.sub(keep, text)))
    out = HANDLE.sub(lambda m: m.group(0) if m.group(0).lower().rstrip(".") in known else own, out)
    return text if out == text else _EDGES.sub("", re.sub(r"\s{2,}", " ", out))


def true_contacts(value, *, handle: str = "", channel: str = "", known: str = ""):
    """صحنه‌ها (dict/list/str) با راه‌های تماسِ درست. ورودی: شناسهٔ صفحه، نامِ کانال، متن‌های دانسته؛ خروجی: همان ساختار."""
    own = "@" + handle.strip().lstrip("@") if handle.strip() else ""
    facts = f"{known} {own}".lower()

    def walk(v):
        """فقط نوشته‌ها عوض می‌شوند؛ ساختار دست نمی‌خورد."""
        if isinstance(v, str):
            return _fix(v, own, facts)
        if isinstance(v, list):
            return [walk(x) for x in v]
        if not isinstance(v, dict):
            return v
        out = {k: x if k in _NOT_TEXT else walk(x) for k, x in v.items()}
        if out.get("type") == "social_cta" and (not out.get("handle") or str(out["handle"]).lower().lstrip("@") not in facts):
            out["handle"] = own or channel or out.get("handle") or ""
            if out["handle"].startswith("@") and out["handle"].lower() not in facts:
                out["handle"] = ""
        return out

    return walk(value)
