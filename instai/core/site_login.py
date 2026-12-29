"""ورودِ سایت با کاربرهای خودِ جنگو (فقط روی سرور): صفحهٔ ورود، خروج، قفلِ حدس زدنِ رمز و نگهبانی که بی ورود چیزی نشان نمی‌دهد.

چرا (۱۴۰۵/۱۰/۰۷، خواستِ مالک): رمزِ سایت در فایلِ nginx بود و از هیچ صفحه‌ای عوض نمی‌شد. حالا هر کاربر و رمز از `/admin/` ⇐ «کاربرها و رمزها» عوض می‌شود
و همان کاربر هم سایت را باز می‌کند و هم (اگر مدیر باشد) مدیریت را؛ رمزِ دومی در کار نیست.
چه کسی صدا می‌زند: `settings.MIDDLEWARE` (`SiteLoginMiddleware`)، `instai/urls.py` (`/login/`، `/logout/`، `/login/me/`)، فرمانِ `instai_site_user`.
کلید: `INSTAI_SITE_LOGIN` (پیش‌فرض: روشن در حالتِ سبکِ سرور). روی رایانهٔ مالک نه کاربری هست، نه ورودی و نه این فایل بار می‌شود.

Site login with Django's own users (server only): login page, logout, guess lock, and the gate that shows nothing without a login."""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import time

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.hashers import BasePasswordHasher
from django.core.cache import cache
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.utils.crypto import constant_time_compare
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect

from . import lightmode

#: این همه رمزِ غلط از یک نشانی ⇒ قفل برای LOCK_S ثانیه. رمزِ ساده فقط با همین قفل امن می‌ماند
TRIES, LOCK_S = 8, 600
#: بی ورود باز است: خودِ ورود، و سلامت برای اسکریپتِ نصب و پایش
#: عاملِ سیستمِ پردازش کاربر نیست: این مسیرها فقط با توکنِ خودش (یا کدِ یک‌بارمصرفِ جفت‌سازی) جواب می‌دهند: ``jobs/worker_api._auth``
WORKER_API = "/api/worker/"
OPEN = ("/login/", "/logout/", "/api/health", "/favicon.ico", "/robots.txt")
#: سرآیندِ Basic (اسکریپت‌ها) تا این‌قدر دوباره سنجیده نمی‌شود؛ سنجشِ رمز عمداً کند است
_BASIC_S = 300
_basic: dict[str, tuple[float, int, str]] = {}


def enabled() -> bool:
    """آیا ورودِ سایت روشن است؟ (`settings.SITE_LOGIN`)."""
    return bool(getattr(settings, "SITE_LOGIN", False))


# ------------------------------------------------------------------ guess lock
def _where(request) -> str:
    """نشانیِ بیننده؛ nginx آن را در X-Real-IP می‌گذارد و برنامه فقط از همان راه دیده می‌شود."""
    return request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR") or "?"


def locked(request) -> bool:
    """آیا این نشانی به‌خاطرِ رمزهای غلط قفل است؟"""
    return cache.get(f"login:{_where(request)}", 0) >= TRIES


def _missed(request) -> None:
    """یک رمزِ غلطِ دیگر از این نشانی."""
    key = f"login:{_where(request)}"
    cache.set(key, cache.get(key, 0) + 1, LOCK_S)


def check(request, username: str, password: str):
    """کاربر یا None؛ قفل و شمارشِ رمزِ غلط همین‌جاست. ورودی: درخواست، نام، رمز."""
    if locked(request):
        return None
    user = authenticate(request, username=username, password=password)
    if user is None:
        _missed(request)
    else:
        cache.delete(f"login:{_where(request)}")
    return user


# ------------------------------------------------------------------ pages
def _after(request) -> str:
    """نشانیِ بعد از ورود؛ فقط داخلِ همین سایت."""
    to = request.POST.get("next") or request.GET.get("next") or "/"
    return to if url_has_allowed_host_and_scheme(to, {request.get_host()}, require_https=request.is_secure()) and not to.startswith(("/login", "/logout")) else "/"


@never_cache
@csrf_protect
def login_view(request):
    """GET /login/ فرم را نشان می‌دهد؛ POST وارد می‌کند و به همان صفحه‌ای که خواسته شده بود برمی‌گرداند."""
    if request.user.is_authenticated and request.method != "POST":
        return HttpResponseRedirect(_after(request))
    problem, name = "", ""
    if request.method == "POST":
        name = request.POST.get("username", "").strip()
        user = check(request, name, request.POST.get("password", ""))
        if user is not None:
            login(request, user)
            return HttpResponseRedirect(_after(request))
        problem = "چند بار رمزِ غلط زده شد؛ ده دقیقهٔ دیگر دوباره امتحان کنید." if locked(request) else "نامِ کاربری یا رمز درست نیست."
    return render(request, "instai/login.html", {"problem": problem, "name": name, "next": _after(request)}, status=429 if locked(request) else 401 if problem else 200)


@never_cache
def logout_view(request):
    """/logout/ : خروج و برگشت به صفحهٔ ورود."""
    logout(request)
    return HttpResponseRedirect("/login/")


@never_cache
def me_view(request):
    """GET /login/me/ ⇐ `{username, staff}` برای دکمهٔ کاربر (`static/light/session.js`)؛ بی ورود خودِ نگهبان ۴۰۱ می‌دهد."""
    return JsonResponse({"username": request.user.get_username(), "staff": bool(request.user.is_staff)})


def _refuse() -> JsonResponse:
    """پاسخِ API وقتی کسی وارد نشده است."""
    return JsonResponse({"error": {"code": "login_required", "message": "اول وارد شوید.", "message_en": "Please sign in first."}}, status=401)


# ------------------------------------------------------------------ the gate
def _from_basic(request):
    """کاربر از سرآیندِ `Authorization: Basic` (اسکریپت‌ها و پیوندهای قدیمی) یا None. عوض شدنِ رمز آن را همان لحظه باطل می‌کند."""
    head = request.META.get("HTTP_AUTHORIZATION", "")
    if head[:6].lower() != "basic ":
        return None
    key = hmac.new(settings.SECRET_KEY.encode(), head.encode(), hashlib.sha256).hexdigest()
    seen = _basic.get(key)
    if seen and seen[0] > time.monotonic():
        if not seen[1]:                      # a browser keeps sending an old password with every file: that is one miss, not fifty
            return None
        user = get_user_model().objects.filter(pk=seen[1], is_active=True).first()
        if user is not None and constant_time_compare(user.get_session_auth_hash(), seen[2]):
            return user
    try:
        name, _, password = base64.b64decode(head[6:]).decode("utf-8").partition(":")
    except (binascii.Error, UnicodeDecodeError):
        return None
    user = check(request, name, password)
    if len(_basic) > 200:
        _basic.clear()
    _basic[key] = (time.monotonic() + _BASIC_S, user.pk, user.get_session_auth_hash()) if user else (time.monotonic() + 60, 0, "")
    return user


class SiteLoginMiddleware:
    """بی ورود: صفحه ⇒ `/login/`، API و رسانه ⇒ ۴۰۱. فایل‌های `/static/` (خودِ رابط، بی داده) پیش از این لایه جواب می‌گیرند."""

    def __init__(self, get_response):
        """زنجیرهٔ middlewareِ Django را نگه می‌دارد."""
        self.get_response = get_response

    def __call__(self, request):
        """یا درخواست را ادامه می‌دهد یا به ورود می‌فرستد."""
        if not enabled() or request.path in OPEN or (lightmode.is_connected() and request.path.startswith(WORKER_API)):
            return self.get_response(request)
        if not request.user.is_authenticated:
            user = _from_basic(request)
            if user is None:
                if request.method == "GET" and "text/html" in request.META.get("HTTP_ACCEPT", "") and not request.path.startswith(("/api/", "/media/")):
                    return HttpResponseRedirect("/login/?" + urlencode({"next": request.get_full_path()}))
                return _refuse()
            request.user = user
        return self.get_response(request)


# ------------------------------------------------------------------ old nginx passwords
_B64 = "./0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def apr1(password: str, salt: str) -> str:
    """درهمِ `$apr1$` ِ Apache/nginx (بی پیشوند). فقط برای این‌که رمزِ قبلیِ سایت بعد از کوچ همان بماند."""
    pw, st = password.encode(), salt.encode()
    alt = hashlib.md5(pw + st + pw).digest()                                      # noqa: S324 - the old file format, replaced at the first login
    ctx = pw + b"$apr1$" + st + (alt * (len(pw) // 16 + 1))[:len(pw)]
    n = len(pw)
    while n:
        ctx += b"\0" if n & 1 else pw[:1]
        n >>= 1
    out = hashlib.md5(ctx).digest()                                               # noqa: S324
    for i in range(1000):
        step = (pw if i & 1 else out) + (st if i % 3 else b"") + (pw if i % 7 else b"") + (out if i & 1 else pw)
        out = hashlib.md5(step).digest()                                          # noqa: S324
    text = ""
    for a, b, c in ((0, 6, 12), (1, 7, 13), (2, 8, 14), (3, 9, 15), (4, 10, 5)):
        v = out[a] << 16 | out[b] << 8 | out[c]
        for _ in range(4):
            text += _B64[v & 63]
            v >>= 6
    return text + _B64[out[11] & 63] + _B64[out[11] >> 6]


class Apr1Hasher(BasePasswordHasher):
    """رمزِ کوچ‌کرده از htpasswd؛ جنگو در اولین ورود خودش آن را با درهمِ امنِ خود عوض می‌کند (`must_update`)."""

    algorithm = "apr1"

    def encode(self, password, salt):
        """ورودی: رمز و نمک؛ خروجی: `apr1$نمک$درهم`."""
        return f"{self.algorithm}${salt}${apr1(password, salt)}"

    def decode(self, encoded):
        """تکه‌های درهمِ ذخیره‌شده."""
        algorithm, salt, digest = encoded.split("$", 2)
        return {"algorithm": algorithm, "salt": salt, "hash": digest}

    def verify(self, password, encoded):
        """آیا رمز با درهم می‌خواند؟"""
        return constant_time_compare(encoded, self.encode(password, self.decode(encoded)["salt"]))

    def safe_summary(self, encoded):
        """آنچه ادمین دربارهٔ رمز نشان می‌دهد."""
        return {"الگوریتم": self.algorithm}

    def must_update(self, encoded):
        """همیشه: این درهم قدیمی است."""
        return True

    def harden_runtime(self, password, encoded):
        """لازم نیست."""
