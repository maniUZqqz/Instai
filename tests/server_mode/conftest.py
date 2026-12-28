"""راه‌اندازیِ آزمون‌های «حالتِ سرور» (`INSTAI_LIGHT_MODE=1` + `INSTAI_INSIGHT=1`): این پوشه فقط وقتی جمع می‌شود که هر دو روشن باشند و بستهٔ `nm_insight` نصب باشد.
در اجرای عادیِ pytest نادیده گرفته می‌شود؛ `tests/test_server_mode_launcher.py` آن را در یک فرایندِ جدا با همان دو متغیر اجرا می‌کند. هر آزمون با صفِ تازهٔ nm_insight
(در حافظه، بدونِ ردیس) و بدونِ رشتهٔ پس‌زمینهٔ فلاشر شروع می‌شود تا رکوردهای آزمون را کسی برندارد.

Fixtures of the server-mode tests: a clean in-memory nm_insight queue per test, no background flusher thread."""
from __future__ import annotations

import pytest
from django.conf import settings

try:
    import nm_insight  # noqa: F401
    HAVE_INSIGHT = True
except ImportError:  # the wheel is not installed in this environment
    HAVE_INSIGHT = False

if not (HAVE_INSIGHT and getattr(settings, "INSIGHT_ENABLED", False) and getattr(settings, "LIGHT_MODE", False)):
    collect_ignore_glob = ["test_*.py"]      # normal run: these tests need the server mode

CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/120.0.0.0 Safari/537.36")


@pytest.fixture(autouse=True)
def insight_clean(db, monkeypatch, settings):
    """صفِ nm_insight و کش‌هایش را پاک می‌کند و رشتهٔ فلاشرِ پس‌زمینه را خاموش می‌کند (آزمون‌ها خودشان `flusher.flush()` را صدا می‌زنند)."""
    from django.core.cache import cache
    from nm_insight import experiments, flusher, geoip, runtime, store, views

    settings.SITE_LOGIN = False              # only test_site_login.py turns the login gate on
    monkeypatch.setattr("nm_insight.flusher.maybe_start_thread", lambda: False)
    store.reset_store()
    runtime.reset()
    experiments.reset_cache()
    views._LINK_CACHE.clear()
    geoip.reset()
    flusher.reset_caches()
    cache.clear()
    yield
    store.reset_store()


@pytest.fixture
def st():
    """صفِ فعلیِ nm_insight (برای خواندنِ رکوردهای ثبت‌شده با `pop_batch`)."""
    from nm_insight import store

    return store.get_store()


@pytest.fixture
def web():
    """کلاینتِ Django با مرورگرِ واقعی (UA ی کروم)؛ nm_insight کلاینتِ بی‌UA را ربات حساب می‌کند."""
    from django.test import Client

    return Client(HTTP_USER_AGENT=CHROME)


@pytest.fixture
def drain(st):
    """تابعی که رکوردهای ثبت‌شده در صف را (به‌صورتِ دیکشنری) برمی‌گرداند و صف را خالی می‌کند."""
    import json

    def _drain():
        """همهٔ رکوردهای صفِ فعلی را می‌خواند (و از صف برمی‌دارد)."""
        return [json.loads(x) for x in st.pop_batch(1000)]

    return _drain
