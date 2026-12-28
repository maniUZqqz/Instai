"""اتصالِ InstAI به بستهٔ «کنترل بازدید و بازخورد مارکتینگ» (`nm_insight`)؛ فقط وقتی کار می‌کند که `INSTAI_INSIGHT=1` باشد (روی سرور پیش‌فرض روشن است، روی رایانهٔ مالک خاموش).

این فایل سه چیزِ کوچک می‌دهد:
- `ensure_flusher_thread()`: رشتهٔ فلاشرِ nm_insight را در همین فرایند راه می‌اندازد (با ردیس هم؛ بسته خودش فقط بدونِ ردیس این کار را می‌کند).
- `FlowEventsMiddleware`: بعد از هر درخواستِ موفقِ API، اگر آدرسش یکی از «کارهای اصلیِ InstAI» بود (ساختِ صفحه، سریال، قسمت، شروعِ تولید، تحویلِ بسته ...)
  یک رویداد به nm_insight می‌فرستد (`FLOW_RULES`: یک ردیف = یک رویداد). فقط صفِ ردیس/حافظه را پر می‌کند و هرگز خطا نمی‌دهد.
- `AdminLanguageMiddleware`: مدیریتِ Django را فارسی و راست‌به‌چپ می‌کند و بقیهٔ آدرس‌ها (API) را دقیقاً مثلِ قبل (بدونِ ترجمه) نگه می‌دارد.
- `inject_scripts()`: ردیابِ جاوااسکریپت (`/insight/t.js`) و نوارِ «حالتِ سبک» را به صفحهٔ HTMLِ رابطِ React اضافه می‌کند (بدونِ دست زدن به منبعِ React و ساختِ دوباره).

فراخوان: `instai/settings.py` (MIDDLEWARE)، `instai/core/views.spa`، فرمانِ `instai_insight_setup`. راهنمای کامل: `docs/SERVER-LIGHT-fa.md` (بخشِ «کنترل بازدید»).
برای افزودنِ رویدادِ تازه فقط یک ردیف به `FLOW_RULES` اضافه کنید و آزمونِ `tests/server_mode/test_insight_flow.py` را بزنید.

Wiring of InstAI to nm_insight: flow-event middleware, Persian admin, tracker injection. Everything is a no-op unless INSTAI_INSIGHT=1."""
from __future__ import annotations

import re
import zoneinfo

from django.conf import settings
from django.utils import timezone, translation

from . import lightmode

# ردیف = (روشِ HTTP، الگوی آدرس، نوعِ رویدادِ nm_insight، نامِ رویداد). نوع‌ها از فهرستِ nm_insight می‌آیند تا قیف و امتیازِ سرنخ بفهمدشان:
#   signup = ساختِ صفحهٔ محتوایی؛ add_to_cart = ساختِ قسمت؛ checkout = شروعِ تولید؛ purchase = تحویلِ بسته (هدفِ نهاییِ یک قسمت).
FLOW_RULES: list[tuple[str, str, str, str]] = [
    ("POST", r"^/api/ideas/[^/]+/start$", "custom", "idea_started"),
    ("POST", r"^/api/pages$", "signup", "page_created"),
    ("POST", r"^/api/pages/\d+/series$", "custom", "series_created"),
    ("POST", r"^/api/series/\d+/episodes$", "add_to_cart", "episode_created"),
    ("POST", r"^/api/episodes/\d+/approve-script$", "custom", "script_approved"),
    ("POST", r"^/api/episodes/\d+/approve-storyboard$", "custom", "storyboard_approved"),
    ("POST", r"^/api/episodes/\d+/produce$", "checkout", "production_started"),
    ("POST", r"^/api/episodes/\d+/approve$", "custom", "episode_approved"),
    ("POST", r"^/api/publications/\d+/(export|delivery)$", "purchase", "delivery_exported"),
    ("POST", r"^/api/choice-stories/\d+/package$", "purchase", "choice_package_exported"),
    ("POST", r"^/api/pages/\d+/choice-stories$", "custom", "choice_story_created"),
    ("POST", r"^/api/covers$", "custom", "cover_made"),
]
_COMPILED = [(method, re.compile(pattern), etype, name) for method, pattern, etype, name in FLOW_RULES]


def _tehran():
    """منطقهٔ زمانیِ تهران برای صفحه‌های `/admin/`؛ فقط وقتی لازم است ساخته می‌شود (روی ویندوزِ بدونِ `tzdata` نبودنش نباید رابطِ مالک را بشکند) و اگر ساخته نشد None."""
    try:
        return zoneinfo.ZoneInfo("Asia/Tehran")
    except Exception:  # noqa: BLE001
        return None


def enabled() -> bool:
    """آیا بخشِ «کنترل بازدید» برای این پردازه روشن است (`INSIGHT_ENABLED` از `INSTAI_INSIGHT=1`).

    True when the insight section is switched on for this process (`INSIGHT_ENABLED`, from `INSTAI_INSIGHT=1` or the light mode)."""
    return bool(getattr(settings, "INSIGHT_ENABLED", False))


def flow_event_for(method: str, path: str) -> tuple[str, str] | None:
    """(نوعِ رویداد، نام) برای یک درخواست، یا None اگر از «کارهای اصلی» نیست. بدونِ هیچ اثرِ جانبی؛ آزمون مستقیم همین را می‌سنجد."""
    for m, rx, etype, name in _COMPILED:
        if m == method and rx.match(path):
            return etype, name
    return None


def ensure_flusher_thread() -> bool:
    """رشتهٔ پس‌زمینهٔ nm_insight را (که صفِ ردیس/حافظه را هر ۲۰ ثانیه در SQLite می‌نویسد) در همین فرایند راه می‌اندازد. بستهٔ nm_insight آن را فقط وقتی
    خودش راه می‌اندازد که ردیس نباشد؛ روی سرور ردیس هست ولی فرایندِ وب یکی است، پس همین‌جا صدایش می‌زنیم (تایمرِ جدا هر ۳۰ ثانیه گران‌تر است).
    برمی‌گرداند آیا رشته در حال کار است؛ هرگز خطا نمی‌دهد."""
    try:
        if not enabled():
            return False
        from nm_insight import flusher

        return bool(flusher.maybe_start_thread())
    except Exception:  # noqa: BLE001 - analytics must never stop the server from starting
        return False


class FlowEventsMiddleware:
    """بعد از پاسخ، اگر درخواست یکی از `FLOW_RULES` بود و موفق شد (کدِ HTTP کمتر از ۴۰۰)، رویدادش را با `nm_insight.tracking.track` می‌فرستد.
    در حالتِ سبک، کارِ ساختن ۵۰۳ می‌گیرد و پس رویدادی ثبت نمی‌شود (قیف همان‌جا «ریزش» را نشان می‌دهد)."""

    def __init__(self, get_response):
        """زنجیرهٔ middlewareِ Django را نگه می‌دارد و (یک بار برای هر فرایند) رشتهٔ فلاشرِ nm_insight را راه می‌اندازد."""
        self.get_response = get_response
        ensure_flusher_thread()

    def __call__(self, request):
        """درخواست را اجرا می‌کند، سپس (بدونِ اینکه جوابِ کاربر را خراب کند) رویدادِ کار را ثبت می‌کند."""
        response = self.get_response(request)
        try:
            if enabled() and getattr(response, "status_code", 500) < 400:
                hit = flow_event_for(request.method, request.path)
                if hit:
                    from nm_insight.tracking import track

                    track(request, hit[0], name=hit[1], props={"status": response.status_code})
        except Exception:  # noqa: BLE001 - analytics must never break an answer
            pass
        return response


class AdminLanguageMiddleware:
    """زبان و ساعتِ هر درخواست: زیرِ `/admin/` فارسی (و راست‌به‌چپ) با ساعتِ تهران، هر جای دیگر «بدونِ ترجمه» (مثلِ وقتی `USE_I18N` خاموش بود) و با ساعتِ پیش‌فرضِ تنظیمات
    تا پیام‌های API و زمان‌بندیِ برنامه عوض نشوند."""

    def __init__(self, get_response):
        """زنجیرهٔ middlewareِ Django را نگه می‌دارد."""
        self.get_response = get_response

    def __call__(self, request):
        """زبانِ رشتهٔ فعلی را برای همین درخواست تعیین می‌کند و درخواست را ادامه می‌دهد."""
        if request.path.startswith("/admin/"):
            translation.activate("fa")
            tz = _tehran()
            if tz is not None:
                timezone.activate(tz)
        else:
            translation.deactivate_all()
            timezone.deactivate()
        return self.get_response(request)


def _replay_on() -> bool:
    """True وقتی مالک در ادمین «ضبط نشست» را روشن کرده است (از نسخهٔ کشِ تنظیماتِ nm_insight، بدونِ پرسش از پایگاه‌داده). آنگاه تگِ ردیاب `data-replay="1"` می‌گیرد
    و ردیاب بی‌هیچ پرسشی از بازدیدکننده ضبط را شروع می‌کند؛ تا آن موقع تگ آن را ندارد و ضبط ممکن نیست (پیش‌فرض خاموش)."""
    try:
        from nm_insight import runtime as rt

        return bool(rt.runtime(allow_db=False).get("replay_enabled"))
    except Exception:  # noqa: BLE001
        return False


def script_tags() -> str:
    """تگ‌های `<script>` که باید به صفحهٔ HTML اضافه شوند: نوارِ حالتِ سبک (اگر روشن است) و ردیابِ nm_insight (اگر روشن است)؛ هیچ‌کدام روشن نبود: رشتهٔ خالی."""
    parts = []
    if lightmode.is_light():
        parts.append('<script src="/static/light/banner.js" defer></script>')
    if enabled():
        parts.append('<script src="/insight/t.js"%s defer></script>' % (' data-replay="1"' if _replay_on() else ""))
    if getattr(settings, "SITE_LOGIN", False):
        parts.append('<script src="/static/light/session.js" defer></script>')
    return "\n".join(parts)


def inject_scripts(html: bytes) -> bytes:
    """تگ‌های `script_tags()` را درست پیش از `</body>` (یا در انتهای فایل) به HTMLِ رابط می‌چسباند؛ اگر چیزی برای افزودن نیست همان بایت‌ها را برمی‌گرداند."""
    tags = script_tags()
    if not tags:
        return html
    block = ("\n" + tags + "\n").encode("utf-8")
    i = html.lower().rfind(b"</body>")
    return html + block if i < 0 else html[:i] + block + html[i:]
