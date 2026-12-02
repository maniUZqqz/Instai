"""آزمون‌های رویدادهای «کارهای اصلیِ InstAI» (`core/insight.FLOW_RULES` و `FlowEventsMiddleware`): هر ردیفِ جدول یک رویدادِ درست می‌دهد، فقط درخواستِ موفق ثبت می‌شود،
رویداد به پایگاه‌داده هم می‌رسد (با فلاشر) و هیچ خطایی به کاربر نمی‌رسد. فقط در حالتِ سرور اجرا می‌شود.

Flow events of the main InstAI actions: table rows, success-only, end to end up to the database."""
from __future__ import annotations

import json

import pytest

from instai.core import insight

PAGE = {"name": "صفحهٔ آزمون", "format": "recurring_character", "languages": ["fa"]}


@pytest.mark.parametrize("method,path,expect", [
    ("POST", "/api/ideas/abc-1/start", ("custom", "idea_started")),
    ("POST", "/api/pages", ("signup", "page_created")),
    ("POST", "/api/pages/7/series", ("custom", "series_created")),
    ("POST", "/api/series/3/episodes", ("add_to_cart", "episode_created")),
    ("POST", "/api/episodes/9/approve-script", ("custom", "script_approved")),
    ("POST", "/api/episodes/9/approve-storyboard", ("custom", "storyboard_approved")),
    ("POST", "/api/episodes/9/produce", ("checkout", "production_started")),
    ("POST", "/api/episodes/9/approve", ("custom", "episode_approved")),
    ("POST", "/api/publications/4/export", ("purchase", "delivery_exported")),
    ("POST", "/api/publications/4/delivery", ("purchase", "delivery_exported")),
    ("POST", "/api/choice-stories/2/package", ("purchase", "choice_package_exported")),
    ("POST", "/api/pages/7/choice-stories", ("custom", "choice_story_created")),
    ("POST", "/api/covers", ("custom", "cover_made")),
])
def test_every_rule_row_maps_to_its_event(method, path, expect):
    """هر ردیفِ `FLOW_RULES` با یک نمونه آدرس همان رویداد را می‌دهد."""
    assert insight.flow_event_for(method, path) == expect


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/pages"), ("PATCH", "/api/pages"), ("POST", "/api/pages/7"), ("POST", "/api/episodes/x/produce"),
    ("POST", "/api/series/3/episodes/extra"), ("POST", "/admin/login/"), ("GET", "/"),
])
def test_other_requests_are_not_flow_events(method, path):
    """خواندن، ویرایش و آدرس‌های غیرِ اصلی رویداد نیستند."""
    assert insight.flow_event_for(method, path) is None


def test_the_rules_use_event_types_nm_insight_knows():
    """نوعِ هر ردیف باید در فهرستِ نوع‌های nm_insight باشد، وگرنه به «سفارشی» تبدیل می‌شد و قیف آن را نمی‌دید."""
    from nm_insight.models import EVENT_TYPE_KEYS

    assert {etype for _m, _p, etype, _n in insight.FLOW_RULES} <= set(EVENT_TYPE_KEYS)


def test_creating_a_page_queues_a_signup_event(web, drain):
    """ساختِ صفحه (۲۰۱) یک رویدادِ `signup/page_created` در صف می‌گذارد، کنارِ ثبتِ خودِ فراخوانیِ API."""
    r = web.post("/api/pages", data=json.dumps(PAGE), content_type="application/json")
    assert r.status_code == 201
    recs = drain()
    flow = [x for x in recs if x.get("n") == "page_created"]
    assert len(flow) == 1 and flow[0]["t"] == "signup" and flow[0]["props"] == {"status": 201}
    assert any(x["t"] == "api_call" for x in recs)


def test_a_failed_request_is_not_an_event(web, drain):
    """ساختِ صفحه با ورودیِ نامعتبر (۴۰۰) هیچ رویدادِ کاری نمی‌سازد."""
    r = web.post("/api/pages", data=json.dumps({"format": "recurring_character"}), content_type="application/json")
    assert r.status_code == 400
    assert [x for x in drain() if x["t"] == "signup"] == []


def test_a_refused_generation_is_not_an_event(web, drain):
    """در حالتِ سبک «شروعِ تولید» ۵۰۳ می‌گیرد و پس قیف ریزشش را نشان می‌دهد، نه یک تولیدِ دروغین."""
    web.post("/api/system/benchmark", data=json.dumps({}), content_type="application/json")
    assert [x for x in drain() if x["t"] in ("checkout", "purchase")] == []


def test_the_event_reaches_the_database_and_the_funnel(web):
    """از درخواست تا پایگاه‌داده: بعد از `flush()` رویداد در جدولِ Event است و قیفِ InstAI (بعد از setup) گامِ «ساخت صفحه» را می‌شمارد."""
    from django.core.management import call_command
    from nm_insight import flusher
    from nm_insight.models import Event, Funnel

    call_command("instai_insight_setup")
    web.get("/", HTTP_ACCEPT="text/html")
    web.post("/api/pages", data=json.dumps(PAGE), content_type="application/json")
    res = flusher.flush()
    assert res["flushed"] >= 2
    ev = Event.objects.filter(type="signup", name="page_created")
    assert ev.count() == 1
    funnel = Funnel.objects.get(name="ساخت یک قسمت در InstAI")
    assert [s.event_type for s in funnel.steps.order_by("order")] == ["pageview", "signup", "add_to_cart", "checkout", "purchase"]


def test_a_tracking_error_never_reaches_the_user(web, monkeypatch):
    """اگر ثبتِ رویداد منفجر شود، پاسخِ کاربر همچنان ۲۰۱ است."""
    def boom(*a, **k):
        """ثبتِ رویداد را با خطا می‌ترکاند (ردیس مرده)."""
        raise RuntimeError("redis exploded")

    monkeypatch.setattr("nm_insight.tracking.track", boom)
    r = web.post("/api/pages", data=json.dumps(PAGE), content_type="application/json")
    assert r.status_code == 201


def test_the_middleware_does_nothing_when_insight_is_off(web, drain, settings):
    """با `INSIGHT_ENABLED=False` رویدادِ کاری ساخته نمی‌شود (کلیدِ خاموشِ همین ماژول)."""
    settings.INSIGHT_ENABLED = False
    web.post("/api/pages", data=json.dumps(PAGE), content_type="application/json")
    assert [x for x in drain() if x.get("n") == "page_created"] == []


def test_the_middleware_starts_the_flusher_thread_once_per_process(monkeypatch):
    """nm_insight راه‌اندازیِ رشتهٔ فلاشر را فقط بدونِ ردیس خودکار می‌کند؛ روی سرور ردیس هست و بدونِ این، رویدادها هرگز به SQLite نمی‌رسیدند
    (در اجرای واقعیِ سرور دیده شد). پس ساختنِ middleware آن را صدا می‌زند، و اگر خاموش باشد صدا نمی‌زند."""
    calls = []
    monkeypatch.setattr("nm_insight.flusher.maybe_start_thread", lambda: calls.append(1) or True)
    assert insight.ensure_flusher_thread() is True and calls == [1]
    insight.FlowEventsMiddleware(lambda request: None)
    assert calls == [1, 1]


def test_the_flusher_thread_is_not_started_when_insight_is_off(monkeypatch, settings):
    """با `INSIGHT_ENABLED=False` هیچ رشته‌ای راه نمی‌افتد."""
    calls = []
    monkeypatch.setattr("nm_insight.flusher.maybe_start_thread", lambda: calls.append(1) or True)
    settings.INSIGHT_ENABLED = False
    assert insight.ensure_flusher_thread() is False and calls == []
