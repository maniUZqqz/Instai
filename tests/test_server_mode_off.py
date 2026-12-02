"""آزمونِ «روی رایانهٔ مالک هیچ‌چیز عوض نشده»: بدونِ `INSTAI_LIGHT_MODE` و `INSTAI_INSIGHT` برنامه مثلِ قبل است؛ نه ادمین، نه ردیاب، نه nm_insight، نه نوارِ حالتِ سبک،
و صفِ کار و ارائه‌دهنده‌ها طبیعی کار می‌کنند. (حالتِ سرور در `tests/server_mode/` است.)

Default (owner PC) mode is untouched by the server-mode code."""
from __future__ import annotations

import pytest
from django.conf import settings

pytestmark = pytest.mark.skipif(settings.LIGHT_MODE or settings.INSIGHT_ENABLED, reason="this file checks the default (non-server) mode")


def test_default_settings_have_no_server_parts():
    """هیچ‌کدام از بخش‌های حالتِ سرور در تنظیماتِ پیش‌فرض نیست."""
    assert settings.LIGHT_MODE is False and settings.INSIGHT_ENABLED is False
    assert "nm_insight" not in settings.INSTALLED_APPS and "django.contrib.admin" not in settings.INSTALLED_APPS
    assert not any("insight" in m for m in settings.MIDDLEWARE)
    assert settings.TEMPLATES == [] and settings.USE_I18N is False and settings.TIME_ZONE == "UTC"


def test_mode_endpoint_says_normal(api):
    """`/api/system/mode` در حالتِ عادی «سبک نیست و بخشِ بازدید خاموش است» می‌گوید."""
    j = api.get("/api/system/mode").json()
    assert j["light"] is False and j["insight"] is False
    assert api.get("/api/health").json()["light_mode"] is False


def test_the_react_page_is_served_unchanged(api):
    """صفحهٔ رابط بایت‌به‌بایتِ فایلِ ساخته‌شده است (هیچ اسکریپتی افزوده نشده) و `/admin/` همان صفحهٔ React است، نه مدیریتِ Django."""
    from pathlib import Path

    built = (Path(settings.UI_DIR) / "index.html").read_bytes()
    r = api.get("/")
    assert r.status_code == 200 and r.content == built
    assert b"/insight/t.js" not in r.content and b"banner.js" not in r.content
    a = api.get("/admin/")
    assert a.status_code == 200 and a.content == built
    assert api.get("/insight/t.js").content == built      # no nm_insight routes: the shell answers


@pytest.mark.django_db
def test_jobs_and_providers_work_as_before():
    """در حالتِ عادی صف کار می‌کند و ارائه‌دهندهٔ آزمون (fake) جواب می‌دهد؛ حالتِ سبک چیزی را رد نمی‌کند."""
    from instai.core import lightmode
    from instai.jobs import queue
    from instai.providers import registry

    lightmode.refuse()      # must not raise
    job = queue.enqueue("test.noop", {}, title="t")
    assert job.pk
    assert registry.get_text_provider("fake").name == "fake"


def test_the_flow_table_is_inert_in_default_mode():
    """ماژولِ insight در حالتِ عادی بی‌اثر است: تگی نمی‌سازد و بایت‌ها را همان‌طور برمی‌گرداند."""
    from instai.core import insight

    assert insight.enabled() is False and insight.script_tags() == ""
    assert insight.inject_scripts(b"<html><body>x</body></html>") == b"<html><body>x</body></html>"
