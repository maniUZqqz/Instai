"""تنظیماتِ Django برای InstAI (برنامهٔ محلی و تک‌کاربره): خواندنِ `.env`، کلیدِ ثابتِ هر نصب، HOST/PORT (پیش‌فرض 127.0.0.1:8765)، پوشه‌های data/media/models/tools، پایگاهِ SQLite در حالتِ WAL، DRF با خطای یکسان، لاگِ JSON بی‌راز و برنامه‌های نصب‌شده (`INSTALLED_APPS`). در آزمون (`INSTAI_TESTING` یا pytest) دادهٔ موقت استفاده می‌شود. با دو کلیدِ `INSTAI_LIGHT_MODE` و `INSTAI_INSIGHT` (پیش‌فرض خاموش؛ فقط روی سرور) «حالتِ سبکِ سرور» و بخشِ «کنترل بازدید و بازخورد مارکتینگ» (مدیریتِ Django + nm_insight) هم اضافه می‌شود: `docs/SERVER-LIGHT-fa.md`.

Django settings for InstAI - a local, single-user application."""
from __future__ import annotations

import os
import secrets
import sys
import tempfile
from pathlib import Path

from .envfile import BASE_DIR, ENV_PATH, load_env, write_env_value

load_env()

from .version import VERSION  # noqa: E402  (the VERSION file at the project root is the single source)


def _env_bool(name: str, default: bool = False) -> bool:
    """متغیرِ محیطی را به True/False تبدیل می‌کند (1، true، yes، on = درست)؛ نبود ⇐ مقدار پیش‌فرض."""
    return os.environ.get(name, "1" if default else "0").strip().lower() in ("1", "true", "yes", "on")


DEBUG = _env_bool("INSTAI_DEBUG", False)

# Server ("light") mode: InstAI on a small shared server WITHOUT a graphics card (docs/SERVER-LIGHT-fa.md).
#   INSTAI_LIGHT_MODE=1 : no worker, no GPU/AI providers; every action that would generate something answers
#                         «این بخش روی کامپیوترِ گرافیکی اجرا می‌شود» (instai/core/lightmode.py).
#   INSTAI_INSIGHT=1    : Django admin + the nm_insight section «کنترل بازدید و بازخورد مارکتینگ» (instai/core/insight.py).
#                         Default: on in light mode, off on the owner's PC (his PC then gets no new tables, no admin, no tracker).
LIGHT_MODE = _env_bool("INSTAI_LIGHT_MODE", False)
INSIGHT_ENABLED = _env_bool("INSTAI_INSIGHT", LIGHT_MODE)
#   INSTAI_REMOTE_GPU=1 : «سایتِ وصل‌شده»: همان سرورِ بی‌کارتِ گرافیک، ولی یک رایانهٔ پردازش با آن جفت شده؛ کارگر اجرا می‌شود و متن، عکس، صدا و ویدئو
#                         به آن رایانه می‌رود (instai/core/lightmode.is_connected، docs/SERVER-LIGHT-fa.md بخشِ ۲ـب). ورود و آمار مثلِ حالتِ سبک است.
REMOTE_GPU = LIGHT_MODE and _env_bool("INSTAI_REMOTE_GPU", False)
#   INSTAI_SITE_LOGIN=1 : the site itself asks for a Django user (instai/core/site_login.py); needs the insight/admin apps.
SITE_LOGIN = INSIGHT_ENABLED and _env_bool("INSTAI_SITE_LOGIN", LIGHT_MODE)

# A stable secret key per installation, generated on first run and kept in .env.
SECRET_KEY = os.environ.get("INSTAI_SECRET_KEY", "").strip()
if not SECRET_KEY:
    SECRET_KEY = secrets.token_urlsafe(50)
    if not (os.environ.get("INSTAI_TESTING") or "pytest" in sys.modules):
        try:
            write_env_value("INSTAI_SECRET_KEY", SECRET_KEY, ENV_PATH)
        except OSError:
            pass

HOST = os.environ.get("INSTAI_HOST", "127.0.0.1")
PORT = int(os.environ.get("INSTAI_PORT", "8765"))
# Only local host names: protects the local API from DNS-rebinding pages.
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]", "testserver"]
if HOST not in ("127.0.0.1", "localhost", "0.0.0.0", "::1"):
    ALLOWED_HOSTS.append(HOST)
if os.environ.get("INSTAI_ALLOWED_HOSTS"):
    ALLOWED_HOSTS += [h.strip() for h in os.environ["INSTAI_ALLOWED_HOSTS"].split(",") if h.strip()]

# pytest imports the settings before conftest.py runs, so tests are recognised by the module, not only by the variable
TESTING = bool(os.environ.get("INSTAI_TESTING")) or "pytest" in sys.modules
if TESTING:
    os.environ.setdefault("INSTAI_TESTING", "1")
    if not os.environ.get("INSTAI_DATA_DIR"):
        _tmp_root = tempfile.mkdtemp(prefix="instai-test-")
        os.environ["INSTAI_DATA_DIR"] = os.path.join(_tmp_root, "data")
        import atexit
        import shutil

        atexit.register(shutil.rmtree, _tmp_root, ignore_errors=True)  # rendered test videos are large: never leave them behind
DATA_DIR = Path(os.environ.get("INSTAI_DATA_DIR") or BASE_DIR / "data").resolve()
MEDIA_ROOT = DATA_DIR / "media"
LOG_DIR = DATA_DIR / "logs"
MODELS_DIR = Path(os.environ.get("INSTAI_MODELS_DIR") or BASE_DIR / "models").resolve()
TOOLS_DIR = Path(os.environ.get("INSTAI_TOOLS_DIR") or BASE_DIR / "tools").resolve()
for _d in (DATA_DIR, MEDIA_ROOT, LOG_DIR, DATA_DIR / "staticfiles"):
    _d.mkdir(parents=True, exist_ok=True)

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "rest_framework",
    "instai.core",
    "instai.pages",
    "instai.styles",
    "instai.ideabank",
    "instai.story",
    "instai.studio",
    "instai.assets",
    "instai.jobs",
    "instai.publishing",
    "instai.production",
    "instai.identity",
    "instai.chanid",
    "instai.choice",
    "instai.channel",
    "instai.covers",
    "instai.motion_plan",
    "instai.ops",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "instai.core.resume_range.ResumeRangeMiddleware",        # a download goes on from the middle behind a caching nginx
    "django.middleware.common.CommonMiddleware",
    "instai.core.fa_catalog.PersianCatalogMiddleware",       # Persian catalogue texts on the catalogue endpoints (core/fa_catalog.py)
]

ROOT_URLCONF = "instai.urls"
WSGI_APPLICATION = "instai.wsgi.application"
TEMPLATES: list = []

if INSIGHT_ENABLED:
    # The Django admin (and with it nm_insight) needs users, sessions, messages and a template engine. They are added ONLY here, so a
    # normal PC install stays exactly as it was. The order of MIDDLEWARE matters: sessions before auth, InsightMiddleware late, the
    # flow-event middleware INSIDE it (so the visitor cookie of a tracked action is sent by the outer one).
    INSTALLED_APPS = (
        INSTALLED_APPS[:1]
        + ["django.contrib.auth", "django.contrib.sessions", "django.contrib.messages", "django.contrib.admin"]
        + INSTALLED_APPS[1:]
        + ["nm_insight"]
    )
    MIDDLEWARE = MIDDLEWARE[:2] + ["django.contrib.sessions.middleware.SessionMiddleware"] + MIDDLEWARE[2:] + [
        "django.contrib.auth.middleware.AuthenticationMiddleware",
        "django.contrib.messages.middleware.MessageMiddleware",
        "instai.core.site_login.SiteLoginMiddleware",      # nothing is shown without a login (users live in /admin/)
        "instai.core.insight.AdminLanguageMiddleware",     # Persian + RTL for /admin/ only; the API keeps its English fallback texts
        "nm_insight.middleware.InsightMiddleware",         # records page views and API calls without touching the database
        "instai.core.insight.FlowEventsMiddleware",        # the main InstAI actions (page, series, episode, produce, delivery) as events
    ]
    TEMPLATES = [{
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": [
            "django.template.context_processors.request",
            "django.contrib.auth.context_processors.auth",
            "django.contrib.messages.context_processors.messages",
        ]},
    }]
    SESSION_COOKIE_AGE = 14 * 24 * 3600
    SESSION_COOKIE_NAME = "instai_session"
    # the last one only reads passwords moved from the old nginx file; Django re-hashes them at the first login
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.PBKDF2PasswordHasher", "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
                        "instai.core.site_login.Apr1Hasher"]
    LOGIN_URL = "/admin/login/"
    X_FRAME_OPTIONS = "SAMEORIGIN"   # the heat-map page shows a site inside the admin
    _https = _env_bool("INSTAI_HTTPS", False)   # nginx terminates TLS in front of waitress
    if _https:
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
        SESSION_COOKIE_SECURE = True
        CSRF_COOKIE_SECURE = True
    CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get("INSTAI_PUBLIC_ORIGINS", "").split(",") if o.strip()]
    # nm_insight (docs: /opt/nm-insight/docs/README-fa.md): ONE dict; the owner changes the rest in the admin (settings page).
    # Redis is used when INSTAI_REDIS_URL is set; without it the queue lives in this process (fine for ONE waitress process).
    NM_INSIGHT = {
        "REDIS_URL": os.environ.get("INSTAI_REDIS_URL", "").strip() or None,
        "KEY_PREFIX": "instai:insight:",
        "SITE_NAME": "InstAI",
        "API_PREFIXES": ["/api/"],
        # the screens poll these every few seconds: counting them would drown the real actions
        "EXCLUDE_PREFIXES": ["/static/", "/media/", "/favicon.ico", "/robots.txt", "/health", "/healthz", "/admin/jsi18n", "/insight/", "/go/",
                             "/api/health", "/api/jobs", "/api/worker", "/api/workers", "/api/ops", "/api/update", "/api/system",
                             "/api/gpu", "/api/models", "/api/downloads", "/api/lab", "/api/queue", "/api/notifications", "/api/dashboard", "/api/formats",
                             "/api/version", "/api/settings", "/api/monitor"],
        "FLUSH_THREAD": True,          # one waitress process: it moves the queue into SQLite itself (no extra systemd timer every 30 s)
        "DATA_DIR": str(DATA_DIR / "insight"),
        # the GeoIP file (~125 MB) is shared with the other projects on the server (one copy, one monthly timer): the shared file first, then
        # an explicit INSTAI_GEOIP_PATH, then this app's own folder (the PC install keeps using its own copy because the shared folder does not exist there)
        "GEOIP_PATH": [p for p in (os.environ.get("INSTAI_GEOIP_PATH", "").strip(),
                                   os.environ.get("INSTAI_GEOIP_SHARED", "/var/lib/nm-insight-geoip/dbip-city-lite.mmdb").strip(),
                                   str(DATA_DIR / "insight" / "geoip" / "dbip-city-lite.mmdb")) if p],
        "CART_URL": "/",
    }

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATA_DIR / "db.sqlite3",
        "OPTIONS": {
            "timeout": 30,
            "transaction_mode": "IMMEDIATE",
            "init_command": (
                "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; "
                "PRAGMA busy_timeout=30000; PRAGMA foreign_keys=ON;"
            ),
        },
    }
}
if TESTING:
    # a file database (not :memory:) so worker threads and the test thread share one WAL database
    DATABASES["default"]["TEST"] = {"NAME": str(DATA_DIR / "test_db.sqlite3")}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LANGUAGE_CODE = "fa"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True
if INSIGHT_ENABLED:
    USE_I18N = True            # the admin shell is translated; AdminLanguageMiddleware keeps every other URL untranslated
if LIGHT_MODE:
    # The server clock for reports and day buckets. Only in light mode: the download scheduler of a GPU PC reads "local time" from this
    # setting (the full suite with INSTAI_INSIGHT=1 caught it), so a PC that only turns the insight section on keeps UTC and the admin shows
    # Tehran time through AdminLanguageMiddleware instead. The database keeps UTC either way (USE_TZ).
    TIME_ZONE = "Asia/Tehran"

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "instai" / "static"]  # the built UI lives in instai/static/app
STATIC_ROOT = DATA_DIR / "staticfiles"
WHITENOISE_USE_FINDERS = True
WHITENOISE_AUTOREFRESH = True  # the UI is rebuilt while the server may be running
APPEND_SLASH = False
DATA_UPLOAD_MAX_MEMORY_SIZE = 16 * 1024 * 1024  # reference images arrive as base64 JSON

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "UNAUTHENTICATED_USER": None,
    "EXCEPTION_HANDLER": "instai.core.errors.api_exception_handler",
    # ISO with the real offset. A fixed "Z" was wrong on the web site: there TIME_ZONE is Asia/Tehran, the serializers write local time, and
    # the browser took it for UTC (every time was 3.5 hours ahead and a running job showed 0 seconds).
    "DATETIME_FORMAT": "iso-8601",
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"redact": {"()": "instai.core.logs.RedactFilter"}},
    "formatters": {
        "json": {"()": "instai.core.logs.JsonFormatter"},
        "plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "plain", "filters": ["redact"]},
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(LOG_DIR / "instai.log"),
            "maxBytes": 5_000_000,
            "backupCount": 3,
            "encoding": "utf-8",
            "formatter": "json",
            "filters": ["redact"],
        },
    },
    "loggers": {
        "instai": {"handlers": ["console", "file"], "level": "INFO", "propagate": False},
        "django.request": {"handlers": ["file"], "level": "WARNING", "propagate": False},
    },
}

# Folder with the built React UI (committed to git so the GPU PC does not need Node).
UI_DIR = BASE_DIR / "instai" / "static" / "app"
