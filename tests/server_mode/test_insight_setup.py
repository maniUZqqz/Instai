"""آزمونِ فرمانِ آماده‌سازیِ `instai_insight_setup`: تنظیمات و قیف را می‌سازد، کاربرِ مدیر را با رمزِ داده‌شده یا تصادفی می‌سازد، و اجرای دوباره هیچ‌چیز را عوض نمی‌کند.
فقط در حالتِ سرور اجرا می‌شود.

The first-run setup command is idempotent and never overwrites an existing admin password."""
from __future__ import annotations

from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command


def _run(*args):
    """فرمان را اجرا می‌کند و خروجی‌اش را برمی‌گرداند."""
    out = StringIO()
    call_command("instai_insight_setup", *args, stdout=out)
    return out.getvalue()


def test_setup_creates_settings_and_funnel_once():
    """بار اول قیف ساخته می‌شود (۵ گام)، بار دوم «از قبل بود» و تعدادِ گام‌ها دو برابر نمی‌شود."""
    from nm_insight.models import Funnel, FunnelStep, InsightSettings

    first = _run()
    assert "funnel: created" in first and InsightSettings.objects.filter(pk=1).exists()
    second = _run()
    assert "funnel: already there" in second
    assert Funnel.objects.count() == 1 and FunnelStep.objects.count() == 5


def test_admin_user_gets_the_given_password(monkeypatch):
    """رمز از `INSTAI_ADMIN_PASSWORD` می‌آید و چاپ می‌شود؛ ورود با همان رمز ممکن است."""
    monkeypatch.setenv("INSTAI_ADMIN_PASSWORD", "given-pass-12345")
    out = _run("--admin-user", "owner")
    assert "admin: created" in out and "ADMIN_PASSWORD=given-pass-12345" in out
    u = get_user_model().objects.get(username="owner")
    assert u.is_superuser and u.is_staff and u.check_password("given-pass-12345")


def test_admin_user_without_a_password_gets_a_random_one(monkeypatch):
    """بدونِ متغیر، رمزِ تصادفیِ بلند ساخته و فقط همان یک بار چاپ می‌شود."""
    monkeypatch.delenv("INSTAI_ADMIN_PASSWORD", raising=False)
    out = _run("--admin-user", "owner2")
    line = [x for x in out.splitlines() if x.startswith("ADMIN_PASSWORD=")][0]
    pw = line.split("=", 1)[1]
    assert len(pw) >= 16 and get_user_model().objects.get(username="owner2").check_password(pw)


def test_an_existing_admin_is_left_alone(monkeypatch):
    """اگر کاربر از قبل هست، رمزش عوض نمی‌شود و رمزی چاپ نمی‌شود."""
    monkeypatch.setenv("INSTAI_ADMIN_PASSWORD", "first-pass-12345")
    _run("--admin-user", "owner")
    monkeypatch.setenv("INSTAI_ADMIN_PASSWORD", "other-pass-67890")
    out = _run("--admin-user", "owner")
    assert "already there (password untouched)" in out and "ADMIN_PASSWORD=" not in out
    assert get_user_model().objects.get(username="owner").check_password("first-pass-12345")
