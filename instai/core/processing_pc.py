"""«سیستمِ پردازش» از دیدِ سایتِ وصل‌شده: کدام رایانه جفت است، آخرین بار کی دیده شد و چه کارهایی از آن برمی‌آید.

What the connected website knows about the processing PC, from what the remote worker already reports (`WorkerNode`). The website has no card and no
models of its own, so the Models, Downloads, System and self-test screens show this instead of looking at the server itself."""
from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

#: کاری که از رایانه برمی‌آید ⇐ (نامِ فارسی، انگلیسی، آیا ساختِ فیلم بی آن نمی‌شود)
ABILITIES = {
    "image": ("ساختِ عکس", "Pictures", True),
    "video": ("ساختِ کلیپِ ویدیویی", "Video clips", False),
    "voice": ("صدای گوینده", "Narration voice", True),
    "text": ("نوشتنِ متن", "Writing text", True),
    "vision": ("دیدن و سنجیدنِ عکس", "Checking pictures", False),
    "motion": ("گرافیکِ متحرک", "Motion graphics", False),
    "lips": ("مجریِ حرف‌زن", "Talking presenter", False),
    "music": ("موسیقیِ زمینه", "Background music", False),
    "sfx": ("صدای افکت", "Sound effects", False),
}


def abilities(caps: list[str]) -> set[str]:
    """از فهرستِ توان‌هایی که کارگر گزارش می‌دهد، کارهایی که برای کاربر معنا دارند."""
    from instai.gpu import engines
    from instai.providers.comfy.workflows import WORKFLOWS

    out: set[str] = set()
    for cap in caps or []:
        head, _, tail = str(cap).partition(":")
        if head == "comfy" and tail in WORKFLOWS and WORKFLOWS[tail].kind in ("image", "video"):
            out.add(WORKFLOWS[tail].kind)
        elif head == "voice":
            out.add("voice" if tail in ("moss", "piper", "pocket") else tail)
        elif cap == "text:ollama":
            out.add("text")
        elif cap == "text:vision":
            out.add("vision")
        elif cap == "remotion":
            out.add("motion")
        elif cap == engines.LIPS:
            out.add("lips")
    return out & set(ABILITIES)


def snapshot() -> dict:
    """هر رایانهٔ پردازشِ فعال با وضعیت و توانش."""
    from instai.gpu.compute import ONLINE_SECONDS
    from instai.jobs.models import WorkerNode

    limit = timezone.now() - timedelta(seconds=ONLINE_SECONDS)
    pcs = []
    for w in WorkerNode.objects.filter(enabled=True).order_by("-last_seen", "name"):
        online = bool(w.last_seen and w.last_seen >= limit)
        have = abilities(w.capabilities)
        text = (w.models_info or {}).get("text") or {}
        pcs.append({"name": w.name, "online": online, "last_seen": w.last_seen, "gpu": w.gpu_name, "vram_total_mb": w.vram_total_mb,
                    "abilities": [{"key": k, "fa": fa, "en": en, "ready": k in have, "needed": need} for k, (fa, en, need) in ABILITIES.items()],
                    "text_models": [str(m.get("name") if isinstance(m, dict) else m) for m in (text.get("models") or [])][:40]})
    return {"paired": bool(pcs), "online": any(p["online"] for p in pcs), "pcs": pcs}
