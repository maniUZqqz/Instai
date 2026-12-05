"""آزمون‌های بخشِ مدیریت و صفحه‌های همراهِ «کنترل بازدید و بازخورد مارکتینگ» در InstAI: ورودِ مدیر، فارسی/راست‌به‌چپ بودنِ ادمین، باز شدنِ همهٔ صفحه‌های گزارش،
ردیابِ صفحهٔ React، لینکِ کمپین و QR، و اینکه API دست‌نخورده می‌ماند (بدونِ ترجمه). فقط در حالتِ سرور اجرا می‌شود.

Admin + companion pages of the nm_insight section inside InstAI."""
from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse


@pytest.fixture
def admin_client(web):
    """کلاینتی که با یک کاربرِ مدیرِ ساختگی وارد شده است."""
    user = get_user_model().objects.create_superuser("owner", "", "pw-not-a-secret-123")
    web.force_login(user)
    return web


def test_admin_login_page_is_persian_and_rtl(web):
    """صفحهٔ ورودِ مدیریت فارسی و راست‌به‌چپ است (نه انگلیسیِ چپ‌به‌راست)."""
    r = web.get("/admin/login/")
    assert r.status_code == 200
    html = r.content.decode("utf-8")
    assert 'lang="fa"' in html and 'dir="rtl"' in html


def test_admin_index_shows_the_marketing_section(admin_client):
    """بعد از ورود، صفحهٔ اولِ مدیریت بخشِ «کنترل بازدید و بازخورد مارکتینگ» را نشان می‌دهد."""
    r = admin_client.get("/admin/")
    assert r.status_code == 200
    assert "کنترل بازدید و بازخورد مارکتینگ" in r.content.decode("utf-8")


def test_every_registered_nm_insight_page_opens(admin_client):
    """همهٔ مدل‌ها و صفحه‌های گزارشِ ثبت‌شدهٔ nm_insight در ادمین بدونِ خطا باز می‌شوند (۲۰۰)."""
    from django.contrib import admin

    urls = []
    for model, _ma in admin.site._registry.items():
        if model._meta.app_label == "nm_insight":
            urls.append(reverse("admin:%s_%s_changelist" % (model._meta.app_label, model._meta.model_name)))
    assert len(urls) >= 20, urls
    for u in urls:
        r = admin_client.get(u, follow=True)       # the settings page is a single row: its list redirects to the row
        assert r.status_code == 200, (u, r.status_code)


def test_admin_login_is_not_a_visit(web, drain):
    """خودِ ادمین «بازدید» حساب نمی‌شود: کارمند در آمارِ بازدیدکننده‌ها نمی‌آید."""
    web.get("/admin/login/", HTTP_ACCEPT="text/html")
    assert drain() == []


def test_the_react_page_has_the_tracker_and_counts_one_pageview(web, drain):
    """صفحهٔ اصلیِ رابط ردیاب `/insight/t.js` را دارد و یک بازدیدِ صفحه در صف می‌گذارد؛ ردیاب از ماژولِ داخلی همان‌جا سرو می‌شود."""
    r = web.get("/", HTTP_ACCEPT="text/html")
    assert r.status_code == 200
    html = r.content.decode("utf-8")
    assert '<script src="/insight/t.js" defer></script>' in html
    assert html.lower().rfind("</body>") > html.rfind("/insight/t.js")
    pv = [x for x in drain() if x["t"] == "pageview"]
    assert len(pv) == 1 and pv[0]["p"] == "/"
    js = web.get("/insight/t.js")
    assert js.status_code == 200 and "javascript" in js["Content-Type"]


def test_an_unknown_react_route_still_gets_the_shell_and_the_tracker(web):
    """مسیرِ ناشناخته‌ٔ React هم صفحهٔ رابط را می‌گیرد (نه ۴۰۴) و ردیاب را دارد."""
    r = web.get("/series/12", HTTP_ACCEPT="text/html")
    assert r.status_code == 200 and "/insight/t.js" in r.content.decode("utf-8")


def test_the_consent_privacy_and_forget_pages_are_gone(web):
    """نوارِ رضایت و صفحه‌های وابسته‌اش (رضایت، سیاستِ حریم خصوصی، «حذفِ اطلاعاتِ من») حذف شده‌اند: آدرس‌هایشان دیگر به nm_insight نمی‌رسد
    (در InstAI هر آدرسِ ناشناسی صفحهٔ React را می‌گیرد، پس ۴۰۴ نیست؛ مهم این است که متنِ سیاست و پاسخِ JSON نیست)."""
    from django.urls import resolve

    for path in ("/insight/privacy/", "/insight/consent", "/insight/forget"):
        assert not resolve(path).func.__module__.startswith("nm_insight"), path
    page = web.get("/insight/privacy/", HTTP_ACCEPT="text/html")
    assert "چه چیزی ثبت می‌شود" not in page.content.decode("utf-8")        # the old policy text
    for path in ("/insight/consent", "/insight/forget"):
        r = web.post(path, data="{}", content_type="application/json")
        # the React catch-all answers with the HTML shell (or an error); never with the package's JSON answer
        assert "json" not in r["Content-Type"] and not r.content.lstrip().startswith(b"{"), path


def test_the_first_beacon_is_recorded_whatever_old_cookies_say(web, drain):
    """بازدیدِ اول بی‌هیچ اقدامی ثبت می‌شود؛ کوکیِ «رد»ِ قدیمی (`nmi_c=0`) و هدرهای DNT/GPC جلوی ثبت را نمی‌گیرند."""
    import json

    web.cookies["nmi_c"] = "0"
    body = {"p": "/", "hb": 1, "ev": [{"t": "pageview", "p": "/series/1"}]}
    r = web.post("/insight/b", data=json.dumps(body), content_type="text/plain;charset=UTF-8", HTTP_ACCEPT="text/html", HTTP_DNT="1", HTTP_SEC_GPC="1")
    assert r.status_code == 204
    assert [x["p"] for x in drain() if x["k"] == "ev" and x["t"] == "pageview"] == ["/series/1"]


def test_neither_the_tracker_nor_the_light_bar_knows_a_consent_bar(web):
    """ردیاب نوار نمی‌سازد و نوارِ «حالتِ سبک» دیگر دنبالِ نوارِ رضایت نمی‌گردد (هر دو فایل از هر اشاره‌ای به آن پاک‌اند)."""
    from pathlib import Path

    from django.conf import settings

    tracker = web.get("/insight/t.js").content.decode("utf-8")
    light = (Path(settings.BASE_DIR) / "instai" / "static" / "light" / "banner.js").read_text(encoding="utf-8")
    for text in (tracker, light):
        assert "nmi-banner" not in text and "consent" not in text.lower()
    assert "innerHTML" not in tracker
    html = web.get("/", HTTP_ACCEPT="text/html").content.decode("utf-8")
    assert "data-banner" not in html


def test_campaign_link_and_qr_work(admin_client, web, drain):
    """لینکِ کمپین `/go/<نام>/` به مقصد (با UTM) می‌رود، کلیک ثبت می‌شود و QR همان لینک ساخته می‌شود."""
    from nm_insight.models import CampaignLink

    CampaignLink.objects.create(name="کمپین الف", slug="camp-a", target_url="/", channel="instagram")
    r = web.get("/go/camp-a/")
    assert r.status_code == 302 and "utm_" in r["Location"]
    assert any(x["t"] == "link_click" for x in drain())
    q = web.get("/insight/qr/camp-a.svg")
    assert q.status_code == 200 and b"<svg" in q.content


def test_api_answers_stay_untranslated(web):
    """زبانِ ادمین فارسی است ولی پاسخ‌های API مثلِ حالتِ بدونِ ادمین می‌مانند (بدونِ ترجمه): زبانِ فعالِ درخواستِ API «هیچ» است."""
    from django.utils import translation

    from instai.core.insight import AdminLanguageMiddleware

    seen = {}

    def get_response(request):
        """زبانِ فعالِ لحظهٔ اجرا را یادداشت می‌کند."""
        seen["lang"] = translation.get_language()
        return None

    mw = AdminLanguageMiddleware(get_response)

    class R:
        """درخواستِ ساختگی با یک مسیر."""

        def __init__(self, path):
            """مسیر را نگه می‌دارد."""
            self.path = path

    from django.utils import timezone

    def get_response(request):
        """زبان و ساعتِ فعالِ لحظهٔ اجرا را یادداشت می‌کند."""
        seen["lang"] = translation.get_language()
        seen["tz"] = timezone.get_current_timezone_name()
        return None

    mw = AdminLanguageMiddleware(get_response)
    mw(R("/admin/"))
    assert seen["lang"] == "fa" and seen["tz"] == "Asia/Tehran"
    mw(R("/api/pages"))
    assert seen["lang"] is None and seen["tz"] == timezone.get_default_timezone_name()
    mw(R("/"))
    assert seen["lang"] is None


def test_the_tracker_offers_session_recording_only_after_the_owner_enables_it(web, monkeypatch):
    """ضبط نشست پیش‌فرض خاموش است: تگِ ردیاب `data-replay` ندارد. وقتی مالک در تنظیماتِ ادمین روشنش کند، تگ آن را می‌گیرد (و ضبط بی‌پرسش شروع می‌شود)."""
    assert 'data-replay' not in web.get("/", HTTP_ACCEPT="text/html").content.decode("utf-8")
    from nm_insight import runtime as rt

    real = rt.runtime
    monkeypatch.setattr(rt, "runtime", lambda allow_db=True: dict(real(allow_db=False), replay_enabled=True))
    html = web.get("/", HTTP_ACCEPT="text/html").content.decode("utf-8")
    assert '<script src="/insight/t.js" data-replay="1" defer></script>' in html


def test_polling_endpoints_are_not_counted_as_api_calls(web, drain):
    """سلامت، صف، اعلان‌ها، تنظیمات و مانندشان (که صفحه مدام می‌پرسد) در آمارِ فراخوانیِ API نمی‌آیند؛ ولی فهرستِ صفحه‌ها می‌آید."""
    for p in ("/api/health", "/api/queue/summary", "/api/notifications", "/api/dashboard", "/api/settings", "/api/version", "/api/monitor"):
        web.get(p)
    web.get("/api/pages")
    names = [x.get("n", "") for x in drain() if x["t"] == "api_call"]
    assert names == ["GET api/pages"], names


def test_the_keepalive_shim_is_gone_and_the_package_tracker_handles_big_bodies(web):
    """nm_insight ≥ 1.1.1 خودش بدنهٔ بزرگ‌تر از ۶۴ کیلوبایت را بدونِ keepalive می‌فرستد؛ فایلِ رفعِ قدیمی (`keepalive-fix.js`) برداشته شده و در صفحه نیست.
    اگر بستهٔ نصب‌شده هنوز ۱٫۱٫۰ باشد (محیطِ آزمونِ قدیمی) بخشِ دوم رد می‌شود."""
    import nm_insight

    html = web.get("/", HTTP_ACCEPT="text/html").content.decode("utf-8")
    assert "keepalive-fix.js" not in html and "/insight/t.js" in html
    assert web.get("/static/insight/keepalive-fix.js").status_code == 404
    if tuple(int(x) for x in nm_insight.__version__.split(".")[:3]) < (1, 1, 1):
        return
    js = web.get("/insight/t.js")
    body = b"".join(js.streaming_content) if getattr(js, "streaming", False) else js.content
    assert js.status_code == 200 and b"KEEPALIVE_MAX" in body
