"""آداپتورهای انتشار: بستهٔ دستی (`ManualExport`) پیش‌فرضِ کارآمد است؛ آداپتورِ Instagram Graph API اسکلتی پشتِ پرچمِ ویژگی است (سه فراخوانیِ رسمی: ساختِ کانتینرِ ریلز، انتظار، انتشار). انتشارِ خودکار فقط وقتی همهٔ شرط‌ها برقرار باشد (`can_auto_publish`) و هرگز بی‌اجازه.

Publishing adapters. The manual-export package is the working default. The Instagram Graph API adapter is a SKELETON behind a feature flag:
it implements the official three calls (create a Reels container from a public video URL, wait until it is processed, publish it) and
refuses to run unless every requirement is met. Nothing bypasses authentication, rate limits or platform controls, and nothing is ever
posted without explicit enablement (see `can_auto_publish`).

Instagram requirements (official): a Professional (Business or Creator) account, linked to a Facebook Page, a Meta app with the
`instagram_content_publish` permission and a long-lived access token, and the video must be fetchable from a PUBLIC https URL (the Graph API pulls
the file from that URL; a local PC has none - use your own public storage or a tunnel you control). Availability from Iran is not assured.
"""
from __future__ import annotations

import abc
import os
import time

import requests

from instai.core import settings_store
from instai.providers.base import ProviderError

from .models import Publication

FLAG = "INSTAI_FEATURE_INSTAGRAM_API"
GRAPH_BASE = "https://graph.facebook.com"
API_VERSION = "v21.0"


class PublishAdapter(abc.ABC):
    """پایهٔ انتزاعیِ آداپتورِ انتشار (name، label، requirements، publish)."""

    name = "base"
    label = ""
    label_fa = ""

    @abc.abstractmethod
    def requirements(self, target) -> list[dict]:
        """فهرستِ پیش‌نیازها `{key, ok, text}` برای این مقصد."""
        ...

    @abc.abstractmethod
    def publish(self, publication: Publication) -> dict:
        """انتشارِ یک `Publication` را انجام می‌دهد؛ نتیجه."""
        ...

    def ready(self, target) -> bool:
        """True اگر همهٔ پیش‌نیازها برقرارند."""
        return all(r["ok"] for r in self.requirements(target))


class ManualExport(PublishAdapter):
    """آداپتورِ پیش‌فرض: بستهٔ ZIP (ویدئو، کاور، کپشن، هشتگ) برای بارگذاریِ دستی؛ حساب یا کلید لازم نیست."""

    name, label, label_fa = "manual", "Manual export package (default)", "بستهٔ آمادهٔ انتشار (بارگذاری با خودتان)"

    def requirements(self, target) -> list[dict]:
        """همیشه برقرار."""
        return [{"key": "none", "ok": True, "text": "No account or key needed: a ZIP with video, cover, caption, hashtags and a reminder to upload by hand.",
                 "text_fa": "حساب یا کلیدی لازم نیست: یک پوشهٔ فشرده با ویدیو، کاور، کپشن و هشتگ‌ها می‌سازیم و خودتان بارگذاری می‌کنید."}]

    def publish(self, publication: Publication) -> dict:
        """بستهٔ تحویل را می‌سازد (`export_package`)."""
        from .services import export_package

        return export_package(publication.pk)


def feature_enabled() -> bool:
    """True اگر پرچمِ ویژگیِ آداپتورِ اینستاگرام روشن است."""
    return os.environ.get(FLAG, "").strip().lower() in ("1", "true", "yes", "on")


class InstagramGraph(PublishAdapter):
    """اسکلتِ آداپتورِ رسمیِ Instagram Graph API پشتِ پرچمِ ویژگی (ساختِ کانتینرِ ریلز از یک آدرسِ ویدئوی عمومی، انتشار و پرسیدنِ وضعیت)."""

    name, label, label_fa = "instagram_graph", "Automatic posting with Instagram's official service", "انتشارِ خودکار با سرویسِ رسمیِ اینستاگرام"

    def __init__(self, session: requests.Session | None = None):
        """نشستِ HTTP (قابلِ تزریق برای آزمون)."""
        self.http = session or requests.Session()

    @staticmethod
    def cfg(target) -> dict:
        """تنظیماتِ مقصد (دیکشنری)."""
        return (target.config if target is not None else None) or {}

    def token(self, target) -> str:
        """توکنِ دسترسی از متغیرِ محیطی (نامِ آن در تنظیمِ مقصد یا INSTAI_IG_TOKEN)."""
        return os.environ.get(self.cfg(target).get("token_env") or "INSTAI_IG_TOKEN", "").strip()

    def requirements(self, target) -> list[dict]:
        """پیش‌نیازها: پرچم، توکن، شناسهٔ حساب، آدرسِ عمومیِ ویدئو."""
        c = self.cfg(target)
        base = str(c.get("public_base_url") or "").rstrip("/")
        public = base.startswith("https://") and not any(h in base for h in ("localhost", "127.", "192.168.", "10.", "172.16.", "0.0.0.0"))
        return [
            {"key": "flag", "ok": feature_enabled(), "text": "Automatic posting is switched on by the site administrator (off by default)", "text_fa": "مدیرِ برنامه باید انتشارِ خودکار را روشن کند (در حالتِ عادی خاموش است)."},
            {"key": "account", "ok": bool(c.get("ig_user_id")), "text": "Instagram Professional (Business/Creator) account: its numeric Instagram user id", "text_fa": "حسابِ حرفه‌ایِ اینستاگرام (کسب‌وکار یا تولیدکننده) و شمارهٔ آن حساب."},
            {"key": "page", "ok": bool(c.get("facebook_page_linked")), "text": "The account is linked to a Facebook Page (confirm in the target settings)", "text_fa": "حساب به یک صفحهٔ فیس‌بوک وصل باشد (همین پایین تأیید کنید)."},
            {"key": "token", "ok": bool(self.token(target)), "text": "The access key of the Instagram account, entered by the site administrator", "text_fa": "کلیدِ دسترسیِ حسابِ اینستاگرام که مدیرِ برنامه وارد می‌کند."},
            {"key": "public_url", "ok": public, "text": "A public https address for the videos (Instagram downloads the video from it)", "text_fa": "نشانیِ عمومیِ امن (https) که اینستاگرام ویدیو را از آن بردارد."},
            {"key": "mode", "ok": bool(target is not None and target.mode == "api" and target.enabled), "text": "This target is set to automatic posting and switched on", "text_fa": "همین مقصد روی «انتشارِ خودکار» و روشن باشد."},
        ]

    def _call(self, method: str, path: str, target, **params):
        """یک فراخوانیِ Graph API می‌زند و خطاها را به متنِ قابلِ فهم تبدیل می‌کند."""
        base = str(self.cfg(target).get("graph_base") or GRAPH_BASE).rstrip("/")
        ver = self.cfg(target).get("api_version") or API_VERSION
        try:
            r = self.http.request(method, f"{base}/{ver}/{path}", params={**params, "access_token": self.token(target)}, timeout=60)
        except requests.RequestException as e:
            raise ProviderError(f"Instagram Graph API unreachable ({type(e).__name__}); it may not be reachable from this network", retryable=True) from e
        if r.status_code >= 400:
            msg = ""
            try:
                msg = (r.json().get("error") or {}).get("message", "")
            except ValueError:
                msg = r.text[:160]
            raise ProviderError(f"Instagram refused the request (HTTP {r.status_code}): {msg}", retryable=r.status_code >= 500 and r.status_code != 429)
        return r.json()

    def publish(self, publication: Publication) -> dict:
        """سه فراخوانیِ رسمی را انجام می‌دهد (ساختِ کانتینر، انتظار، انتشار)."""
        target = publication.target
        missing = [r["text"] for r in self.requirements(target) if not r["ok"]]
        if missing:
            raise ProviderError("The Instagram adapter cannot run: " + "; ".join(missing), retryable=False, code="not_ready")
        from .services import best_video

        video = best_video(publication.episode)
        if video is None:
            raise ProviderError("this episode has no video yet", retryable=False, code="not_ready")
        url = str(self.cfg(target)["public_base_url"]).rstrip("/") + video.url
        tags = " ".join(h if h.startswith("#") else "#" + h for h in (publication.hashtags or []))
        caption = (publication.caption or publication.episode.title) + ("\n\n" + tags if tags else "")
        ig = self.cfg(target)["ig_user_id"]
        created = self._call("POST", f"{ig}/media", target, media_type="REELS", video_url=url, caption=caption, share_to_feed="true")
        cid = created.get("id")
        if not cid:
            raise ProviderError("Instagram returned no container id", retryable=True)
        for _ in range(60):                                    # processing a video takes seconds to minutes
            st = self._call("GET", cid, target, fields="status_code")
            code = st.get("status_code")
            if code == "FINISHED":
                break
            if code in ("ERROR", "EXPIRED"):
                raise ProviderError(f"Instagram could not process the video ({code})", retryable=False)
            time.sleep(float(self.cfg(target).get("poll_seconds") or 5))
        else:
            raise ProviderError("Instagram did not finish processing in time", retryable=True)
        done = self._call("POST", f"{ig}/media_publish", target, creation_id=cid)
        return {"external_id": done.get("id"), "container": cid, "video_url": url}


ADAPTERS = {"manual": ManualExport, "instagram_graph": InstagramGraph}


def adapter_for(target) -> PublishAdapter:
    """آداپتورِ یک مقصد: اینستاگرام Graph اگر حالت api و پرچم روشن؛ وگرنه دستی."""
    if target is not None and target.mode == "api" and target.platform in ("instagram", "ig_reel"):    # the API posts a Reel: the old name and the delivery key mean the same
        return InstagramGraph()
    return ManualExport()


def can_auto_publish(page, target) -> tuple[bool, str]:
    """انتشارِ خودکار همهٔ این‌ها را لازم دارد.

    Automatic posting needs ALL of: the owner's explicit per-page enablement (with a confirmation time), an API target set up by the owner, the feature
    flag and every adapter requirement. Anything missing = nothing is posted (the manual package is prepared instead)."""
    from instai.production.models import PageProductionConfig

    cfg = PageProductionConfig.objects.filter(page=page).first()
    if not (cfg and cfg.auto_publish_enabled and cfg.auto_publish_confirmed_at):
        return False, "automatic publishing is not enabled for this page"
    if target is None or target.mode != "api":
        return False, "no API publish target"
    ad = InstagramGraph()
    missing = [r["key"] for r in ad.requirements(target) if not r["ok"]]
    return (not missing), ("missing: " + ", ".join(missing) if missing else "")


def why_not_fa(text: str) -> str:
    """همتای فارسیِ آنچه `can_auto_publish` می‌گوید (متنِ انگلیسی همان ماشین‌خوان می‌ماند).

    The Persian twin of what `can_auto_publish` says (the English text stays the machine-readable one)."""
    known = {"automatic publishing is not enabled for this page": "انتشار خودکار برای این صفحه روشن نشده است.",
             "no API publish target": "هدفِ انتشار از راهِ API تنظیم نشده است."}
    if text in known:
        return known[text]
    if text.startswith("missing: "):
        from instai.core.fa_digits import fa_numbers

        return fa_numbers("این موارد هنوز آماده نیست: " + text[len("missing: "):])
    return text


def settings_hint() -> dict:
    """برآوردِ هزینهٔ API (قیمتِ هر هزار توکنِ ورودی/خروجی) از تنظیمات."""
    return {"price_in": settings_store.get_setting("openai_price_in_per_1k"), "price_out": settings_store.get_setting("openai_price_out_per_1k")}
