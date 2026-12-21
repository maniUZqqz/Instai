"""آزمون‌های «اسکنرهای آسیب‌پذیری ربات‌اند» در InstAI (nm_insight ≥ ۱٫۲٫۴، insightup ۱۴۰۵/۰۹/۲۹): درخواستِ ‎/.env‎ یا ‎/wp-login.php‎ با UA ِ مرورگرِ
جعلی پس از فلاش ربات شمرده می‌شود و در «پربازدیدترین صفحه‌ها» ِ حالتِ بی‌ربات نمی‌آید؛ بازدیدِ عادیِ InstAI انسان می‌ماند؛ دستورِ
`nm_insight_reclassify_scanners` تاریخچه را (فقط با ‎--apply‎) بازطبقه‌بندی می‌کند. فقط در حالتِ سرور و با nm_insight ≥ ۱٫۲٫۴ اجرا می‌شود.

Vulnerability scanners with a browser UA are bots in InstAI (nm_insight >= 1.2.4); normal visits stay human; history reclassification."""
from __future__ import annotations

from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.utils import timezone

scanners = pytest.importorskip("nm_insight.scanners", reason="nm_insight < 1.2.4 (no scanner rule)")

HTML = {"HTTP_ACCEPT": "text/html,application/xhtml+xml"}


def _human_top_pages():
    """فارسی: مسیرهای «پربازدیدترین صفحه‌ها» ِ داشبوردِ بی‌ربات در ۳۰ روزِ اخیر (همان reports.dashboard ِ پنل). خروجی: list[str]."""
    from nm_insight import reports

    now = timezone.now()
    return [p["label"] for p in reports.dashboard(now - timedelta(days=30), now, include_bots=False)["pages"]]


def test_a_scanner_with_a_browser_ua_is_a_bot_and_leaves_the_human_top_pages(web):
    """‎/.env‎ و ‎/.git/config‎ با UA ِ کروم ⇒ بازدیدکننده و نشست ربات (scanner:dotfile) و این مسیرها در صفحه‌های پربازدیدِ انسانی نیستند."""
    from nm_insight import flusher
    from nm_insight.models import Event, Session, Visitor

    web.get("/.env", **HTML)
    web.get("/.git/config", **HTML)
    flusher.flush()
    probes = Event.objects.filter(path__in=["/.env", "/.git/config"])
    if not probes.exists():
        pytest.skip("InstAI did not record these paths at all (nothing can reach the human pages)")
    v = Visitor.objects.get(pk=probes.first().visitor_id)
    assert v.is_bot and v.bot_reason == "scanner:dotfile"
    assert Session.objects.filter(visitor=v, is_bot=False).count() == 0
    assert not [p for p in _human_top_pages() if scanners.is_probe(p)]


def test_a_normal_instai_visit_stays_human(web):
    """بازدیدِ عادیِ صفحهٔ اول با همان UA ربات نمی‌شود (قاعده فقط به مسیرِ کاوش نگاه می‌کند)."""
    from nm_insight import flusher
    from nm_insight.models import Visitor

    web.get("/", **HTML)
    flusher.flush()
    assert Visitor.objects.exists()
    assert not Visitor.objects.filter(is_bot=True).exists()


def test_reclassify_history_dry_run_then_apply():
    """ردیف‌های قدیمیِ «انسان» با بازدیدِ ‎/wp-login.php‎: بی ‎--apply‎ هیچ نوشتنی نیست؛ با ‎--apply‎ ربات می‌شوند؛ بازدیدکنندهٔ عادی دست نمی‌خورد."""
    import uuid

    from nm_insight.models import Event, Session, Visitor

    def visit(path):
        """فارسی: بازدیدکننده + نشست + یک pageview ِ ساختگی روی path (داده‌ای ساختگی، بی اطلاعاتِ شخصی). خروجی: Visitor."""
        v = Visitor.objects.create(vid=uuid.uuid4().hex)
        s = Session.objects.create(visitor=v, sid=uuid.uuid4().hex, started_at=timezone.now())
        Event.objects.create(visitor=v, session=s, type="pageview", path=path)
        return v

    scanner, person = visit("/wp-login.php"), visit("/")
    out = StringIO()
    call_command("nm_insight_reclassify_scanners", stdout=out)
    assert not Visitor.objects.filter(is_bot=True).exists()
    call_command("nm_insight_reclassify_scanners", "--apply", stdout=out)
    scanner.refresh_from_db(); person.refresh_from_db()
    assert scanner.is_bot and scanner.bot_reason == "scanner:wordpress"
    assert not person.is_bot
