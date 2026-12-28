"""مدل‌های انتشار: `PublishTarget` (کجا منتشر می‌شود: پلتفرم، حساب، حالت manual/api، تنظیم)، `Publication` (یک انتشارِ قسمت: کپشن، هشتگ، کاور، زمان،
وضعیت draft/exported/scheduled/published/failed)، `Carousel` (پستِ چندعکسیِ یک قسمت) و `Notification` (اعلانِ رابط).
"""
from __future__ import annotations

from django.db import models


class PublishTarget(models.Model):
    """جایی که یک صفحه منتشر می‌کند.

    Where a page publishes. Release 1 only exports a package for manual upload; nothing is coupled to Instagram."""

    page = models.ForeignKey("pages.ContentPage", related_name="targets", on_delete=models.CASCADE)
    platform = models.CharField(max_length=24, default="instagram")
    handle = models.CharField(max_length=120, blank=True, default="")
    mode = models.CharField(max_length=12, default="manual")  # manual | api (later: official Graph API only)
    config = models.JSONField(default=dict, blank=True)
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """به ترتیبِ شناسه."""

        ordering = ["id"]


class Publication(models.Model):
    """یک انتشارِ قسمت روی یک مقصد."""

    STATUS = [(s, s) for s in ("draft", "exported", "scheduled", "published", "failed")]
    episode = models.ForeignKey("story.Episode", related_name="publications", on_delete=models.CASCADE)
    target = models.ForeignKey(PublishTarget, null=True, blank=True, on_delete=models.SET_NULL, related_name="publications")
    caption = models.TextField(blank=True, default="")
    hashtags = models.JSONField(default=list, blank=True)
    cover = models.ForeignKey("assets.Asset", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    package = models.ForeignKey("assets.Asset", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    scheduled_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="draft")
    external_url = models.URLField(blank=True, default="")
    ai_label = models.BooleanField(default=True)  # label AI-generated content where platforms require it
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """تازه‌ترین اول."""

        ordering = ["-id"]


class Carousel(models.Model):
    """پستِ چندعکسیِ یک قسمت: طرح (اندازه، نما، متن و عکسِ هر برگ) و برگ‌های ساخته‌شده (`publishing/carousel.py`)."""

    episode = models.OneToOneField("story.Episode", related_name="carousel", on_delete=models.CASCADE)
    spec = models.JSONField(default=dict, blank=True)                 # {size, look, slides: [{kind, text, shot}]}
    slides = models.JSONField(default=list, blank=True)               # asset ids of the drawn cards, in order
    made_hash = models.CharField(max_length=64, blank=True, default="")   # what the drawn cards were made from; different now = outdated
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class Notification(models.Model):
    """چیزی که مالک باید بداند (در زنگِ رابط نشان داده می‌شود).

    Something the owner should know about (shown in the UI bell): a decision is needed, a render finished, a budget ran out,
    a publication is due. `key` de-duplicates repeated notices (the same event is stored once)."""

    LEVELS = [(s, s) for s in ("info", "ok", "warn", "error")]
    kind = models.CharField(max_length=40, default="info")
    level = models.CharField(max_length=6, choices=LEVELS, default="info")
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True, default="")
    link = models.CharField(max_length=200, blank=True, default="")        # app route, e.g. /episodes/12
    page = models.ForeignKey("pages.ContentPage", null=True, blank=True, on_delete=models.CASCADE, related_name="notifications")
    episode = models.ForeignKey("story.Episode", null=True, blank=True, on_delete=models.CASCADE, related_name="notifications")
    key = models.CharField(max_length=160, blank=True, default="", db_index=True)
    read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """تازه‌ترین اول."""

        ordering = ["-id"]
