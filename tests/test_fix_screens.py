"""آزمون‌های کوچکِ پیام‌های فارسیِ انتشار، دلیل‌های تاریخچه و گزارشِ کیفیت."""
import re
from pathlib import Path

from instai.publishing import adapters

ROOT = Path(__file__).resolve().parents[1]
FA = re.compile("[؀-ۿ]")


def test_publish_targets_speak_persian():
    """هر مقصدِ انتشار نام و پیش‌نیازهای فارسی دارد."""
    for cls in (adapters.ManualExport, adapters.InstagramGraph):
        ad = cls()
        assert FA.search(ad.label_fa)
        assert all(FA.search(r["text_fa"]) for r in ad.requirements(None))


def test_every_history_reason_has_a_word():
    """دلیل‌های ثبت‌شده در تاریخچهٔ قسمت همگی برچسبِ ترجمه‌شده دارند."""
    slugs = (ROOT / "frontend/src/api/eventReason.ts").read_text(encoding="utf-8")
    core = (ROOT / "frontend/src/i18n/packs/core.ts").read_text(encoding="utf-8")
    for reason in ("edit script", "manual (stepper)", "reopened", "cancelled by owner", "script job gone"):
        assert reason in slugs
    for slug in re.findall(r":\s*'(\w+)',", slugs.split("SLUG", 1)[1].split("}", 1)[0]):
        assert core.count(f"'evr.{slug}'") == 2, slug


def test_waiting_reasons_and_engine_names_are_persian():
    """دلیل‌های انتظار و نامِ موتورِ صدا خام نشان داده نمی‌شوند."""
    from instai.jobs.progress_text import persian
    from instai.providers.tts import engine_name

    for raw in ("waiting for a free GPU (pc1 busy)", "waiting for worker pc1 to pick the task up", "GPU busy: another program uses 8.1 GB of VRAM",
                "waiting for another GPU job of InstAI", "retry scheduled"):
        assert persian(raw) != raw and FA.search(persian(raw)), raw
    assert engine_name("moss") == "MOSS" and FA.search(engine_name("unknown_x"))


def test_times_in_notifications_are_readable():
    """زمانِ انتشار با روز و ساعت گفته می‌شود، نه با قالبِ خامِ ماشینی."""
    from datetime import datetime, timezone

    from instai.production.automation import when_fa

    now = datetime(2026, 1, 3, 10, 0, tzinfo=timezone.utc)
    text = when_fa(datetime(2026, 1, 4, 16, 30, tzinfo=timezone.utc), now, 210)
    assert "یکشنبه" in text and "۲۰:۰۰" in text and "فردا" in text and "T" not in text
