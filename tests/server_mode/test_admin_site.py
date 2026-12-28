"""مدیریتِ کامل (`instai/core/admin.py`): هر مدل ثبت است و نامِ فارسی دارد، هر صفحه باز می‌شود، راز دیده نمی‌شود، و رمز (ساده هم) از همان‌جا عوض می‌شود."""
from __future__ import annotations

import io

import pytest
from django.apps import apps
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.management import call_command

from instai.core import admin_names

MODELS = [m for c in apps.get_app_configs() if c.name.startswith("instai.") for m in c.get_models()]


@pytest.fixture
def boss(web):
    """کلاینتی که با مدیرِ کل وارد شده است."""
    web.force_login(get_user_model().objects.create_superuser("boss"))
    return web


def test_every_model_is_there_with_persian_names():
    """مدل یا فیلدِ بی نامِ فارسی این‌جا نام برده می‌شود."""
    assert len(MODELS) > 60
    assert [m._meta.label for m in MODELS if not admin.site.is_registered(m)] == []
    assert [m._meta.label for m in MODELS if m._meta.label not in admin_names.MODELS] == []
    assert sorted({f.name for m in MODELS for f in m._meta.concrete_fields} - set(admin_names.FIELDS)) == []
    assert {m._meta.app_label for m in MODELS} <= set(admin_names.APPS)


def test_names_need_no_migration():
    """نام‌ها فقط نمایشی‌اند؛ پایگاه‌داده کاری ندارد."""
    call_command("makemigrations", check=True, dry_run=True, stdout=io.StringIO())


@pytest.mark.parametrize("model", MODELS, ids=lambda m: m._meta.label)
def test_pages_open(boss, model):
    """فهرست، جست‌وجو و فرمِ هر مدل باز می‌شود؛ جدولِ گزارش فرمِ افزودن ندارد."""
    base = f"/admin/{model._meta.app_label}/{model._meta.model_name}/"
    assert boss.get(base).status_code == 200
    assert boss.get(base + "?q=abc").status_code == 200
    r = boss.get(base + "add/")
    assert r.status_code == (403 if admin.site._registry[model].log_only else 200)
    if r.status_code == 200:
        assert "token_hash" not in r.content.decode() and "code_hash" not in r.content.decode()


def test_first_page_starts_with_users(boss):
    """بخشِ اول «کاربرها و رمزها» است."""
    html = boss.get("/admin/").content.decode()
    assert html.index("کاربرها و رمزها") < html.index("سریال‌ها و قسمت‌ها") < html.index("کنترل بازدید")


def test_a_row_can_be_edited(boss):
    """یک صفحه و سریالِ واقعی: نام در فهرست، JSON خوانا، ذخیره."""
    from instai.pages.models import ContentPage
    from instai.story.models import Series

    page = ContentPage.objects.create(name="آشپزیِ مادر")
    s = Series.objects.create(page=page, title="ده غذای زمستان", content_rules={"a": "ب"})
    assert "ده غذای زمستان" in boss.get("/admin/story/series/").content.decode()
    html = boss.get(f"/admin/story/series/{s.pk}/change/").content.decode()
    assert "آشپزیِ مادر" in html and "&quot;a&quot;: &quot;ب&quot;" in html
    r = boss.post(f"/admin/pages/contentpage/{page.pk}/change/", {**{k: v for k, v in _form(boss, f"/admin/pages/contentpage/{page.pk}/change/").items()}, "name": "نامِ تازه"})
    assert r.status_code == 302, r.context["adminform"].form.errors
    page.refresh_from_db()
    assert page.name == "نامِ تازه"
    url = f"/admin/story/series/{s.pk}/change/"
    assert boss.post(url, {**_form(boss, url), "content_rules": ""}).status_code == 302      # emptied JSON goes back to its start value
    s.refresh_from_db()
    assert s.content_rules == Series(page=page).content_rules and s.languages == Series(page=page).languages


def _form(client, url) -> dict:
    """مقدارهای فعلیِ فرم، همان‌طور که مرورگر می‌فرستد."""
    form = client.get(url).context["adminform"].form
    out = {}
    for bound in form:
        value = bound.value()
        if value is True:
            out[bound.html_name] = "on"
        elif value not in (None, False):
            out[bound.html_name] = value
    return out


def test_simple_password_from_the_admin(boss):
    """مالک رمزِ ساده می‌خواهد: ۱۲۳۴ پذیرفته می‌شود و کاربر با آن وارد می‌شود."""
    u = get_user_model().objects.create_user("instai", password="old-long-password")
    r = boss.post(f"/admin/auth/user/{u.pk}/password/", {"password1": "1234", "password2": "1234"})
    assert r.status_code == 302
    u.refresh_from_db()
    assert u.check_password("1234")
    html = boss.get(f"/admin/auth/user/{u.pk}/change/").content.decode()
    assert "عوض کردنِ رمز" in html and "Reset password" not in html and "pbkdf2" not in html
    html = boss.get(f"/admin/auth/user/{u.pk}/password/").content.decode()
    assert "Password-based" not in html and ".unset-password{display:none}" in html
    r = boss.post("/admin/auth/user/add/", {"username": "ali", "password1": "1", "password2": "1", "is_staff": "on"})
    assert r.status_code == 302 and get_user_model().objects.get(username="ali").check_password("1")


def test_stored_words_are_shown_in_persian(boss):
    """`draft` در فهرست، صافی و فرم «پیش‌نویس» است و ذخیره همان `draft` می‌ماند؛ هر گزینه نامِ فارسی دارد."""
    from instai.pages.models import ContentPage
    from instai.story.models import Episode, Series

    s = Series.objects.create(page=ContentPage.objects.create(name="p"), title="t")
    e = Episode.objects.create(series=s, number=1, title="یک")
    html = boss.get("/admin/story/episode/?state__exact=draft").content.decode()
    assert "یک" in html and html.count("پیش‌نویس") >= 2 and ">draft<" not in html
    url = f"/admin/story/episode/{e.pk}/change/"
    assert "پیش‌نویس" in boss.get(url).content.decode()
    assert boss.post(url, {**_form(boss, url), "title": "دو"}).status_code == 302
    e.refresh_from_db()
    assert (e.state, e.title) == ("draft", "دو")
    words = {str(v) for m in MODELS for f in m._meta.concrete_fields for v, _ in (f.flatchoices or [])}
    assert sorted(words - set(admin_names.VALUES)) == []
