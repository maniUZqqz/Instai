"""ورودِ سایت (`instai/core/site_login.py`): بی ورود هیچ داده‌ای نیست، ورود و خروج کار می‌کند، رمزِ غلط قفل می‌شود، و رمزِ قبلیِ nginx همان می‌ماند."""
from __future__ import annotations

import base64
import io
import sys

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client

from instai.core import site_login

#: `openssl passwd -apr1 -salt Ab12Cd34 'S3cret-Pass'`
OLD_LINE = "owner1:$apr1$Ab12Cd34$FEne9oH2g63ZDNAE..Fzn1"
HTML = {"HTTP_ACCEPT": "text/html,*/*"}


@pytest.fixture(autouse=True)
def gate_on(settings):
    """این پرونده با ورودِ روشن اجرا می‌شود (بقیهٔ آزمون‌های این پوشه خاموش)."""
    settings.SITE_LOGIN = True
    site_login._basic.clear()


@pytest.fixture
def user():
    """یک کاربرِ عادیِ سایت."""
    return get_user_model().objects.create_user("instai", password="1234")


def basic(name, password):
    """سرآیندِ Basic."""
    return {"HTTP_AUTHORIZATION": "Basic " + base64.b64encode(f"{name}:{password}".encode()).decode()}


def test_nothing_without_a_login(web):
    """صفحه به ورود می‌رود؛ API، رسانه و مسیرهای بازدید ۴۰۱."""
    r = web.get("/pages?tab=2", **HTML)
    assert r.status_code == 302 and r["Location"] == "/login/?next=%2Fpages%3Ftab%3D2"
    assert web.get("/api/pages").json()["error"]["code"] == "login_required"
    for url in ("/api/pages", "/media/x.png", "/insight/t.js", "/login/me/"):
        assert web.get(url, **HTML if url.startswith("/api") else {}).status_code == 401, url
    assert web.post("/api/pages", {}).status_code == 401
    assert web.get("/admin/", **HTML).status_code == 302
    assert web.get("/api/health").status_code == 200


def test_login_goes_back_and_logout_closes(web, user):
    """ورود به همان صفحه برمی‌گردد، صفحه دکمهٔ کاربر را دارد، خروج می‌بندد."""
    page = web.get("/login/?next=/pages").content.decode()
    assert 'dir="rtl"' in page and "csrfmiddlewaretoken" in page
    assert web.post("/login/", {"username": "instai", "password": "no"}).status_code == 401
    r = web.post("/login/", {"username": "instai", "password": "1234", "next": "/pages"})
    assert r.status_code == 302 and r["Location"] == "/pages"
    assert web.get("/api/pages").status_code == 200
    assert web.get("/login/me/").json() == {"username": "instai", "staff": False}
    assert b"/static/light/session.js" in web.get("/", **HTML).content
    web.get("/logout/")
    assert web.get("/api/pages").status_code == 401


def test_next_stays_on_this_site(web, user):
    """نشانیِ بیرونی پذیرفته نمی‌شود."""
    for bad in ("https://evil.example/", "//evil.example", "/logout/", "javascript:alert(1)"):
        assert web.post("/login/", {"username": "instai", "password": "1234", "next": bad})["Location"] == "/"


def test_login_needs_the_csrf_token(user):
    """فرمِ سایتِ دیگر نمی‌تواند کسی را وارد کند."""
    assert Client(enforce_csrf_checks=True).post("/login/", {"username": "instai", "password": "1234"}).status_code == 403


def test_guessing_is_locked_per_address(web, user):
    """بعد از هشت رمزِ غلط حتی رمزِ درست هم ده دقیقه پذیرفته نمی‌شود، ولی نشانیِ دیگر آزاد است."""
    for i in range(site_login.TRIES):
        web.post("/login/", {"username": "instai", "password": f"x{i}"}, HTTP_X_REAL_IP="1.1.1.1")
    r = web.post("/login/", {"username": "instai", "password": "1234"}, HTTP_X_REAL_IP="1.1.1.1")
    assert r.status_code == 429 and "ده دقیقه" in r.content.decode()
    assert web.post("/login/", {"username": "instai", "password": "1234"}, HTTP_X_REAL_IP="2.2.2.2").status_code == 302


def test_basic_header_still_works_and_dies_with_the_password(web, user):
    """اسکریپت با سرآیندِ Basic کار می‌کند؛ عوض شدنِ رمز همان لحظه آن را می‌بندد و مرورگرِ قدیمی خودش را قفل نمی‌کند."""
    old = basic("instai", "1234")
    assert web.get("/api/pages", **old).status_code == 200
    assert web.get("/api/pages", **old).status_code == 200
    user.set_password("5678")
    user.save()
    for _ in range(site_login.TRIES + 5):
        assert web.get("/api/pages", **old).status_code == 401
    assert web.post("/login/", {"username": "instai", "password": "5678"}).status_code == 302


def test_old_nginx_users_keep_their_password(web, monkeypatch):
    """کوچ از htpasswd: همان رمز، بی چاپِ راز؛ اولین ورود درهمِ امن می‌سازد و اجرای دوباره چیزی را عوض نمی‌کند."""
    out = io.StringIO()
    for _ in range(2):
        monkeypatch.setattr(sys, "stdin", io.StringIO(OLD_LINE + "\n# note\nbroken:plain\n"))
        call_command("instai_site_user", from_htpasswd=True, stdout=out)
    assert "1 created, 1 in all" in out.getvalue() and "0 created, 1 in all" in out.getvalue() and "$" not in out.getvalue()
    u = get_user_model().objects.get(username="owner1")
    assert u.password.startswith("apr1$") and not u.is_staff
    assert web.post("/login/", {"username": "owner1", "password": "S3cret-Pass"}).status_code == 302
    u.refresh_from_db()
    assert u.password.startswith("pbkdf2_") and u.check_password("S3cret-Pass")


def test_off_means_no_gate(web, settings):
    """با کلیدِ خاموش سایت مثلِ قبل است."""
    settings.SITE_LOGIN = False
    assert web.get("/api/pages").status_code == 200
    assert b"session.js" not in web.get("/", **HTML).content


def test_the_processing_pc_passes_with_its_own_token_only(web, settings):
    """عاملِ سیستمِ پردازش کاربر نیست: فقط وقتی سایت وصل است به مسیرِ خودش می‌رسد و آن‌جا هم بی توکن ۴۰۱ است؛ بقیهٔ سایت بسته می‌ماند."""
    assert web.post("/api/worker/hello", {}, content_type="application/json").json()["error"]["code"] == "login_required"
    settings.REMOTE_GPU = True
    r = web.post("/api/worker/hello", {}, content_type="application/json")
    assert r.status_code == 401 and r.json()["error"]["code"] != "login_required"
    assert web.get("/api/pages").status_code == 401 and web.get("/api/workers").status_code == 401
