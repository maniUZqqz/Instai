"""مدل‌های «هویتِ کانال»: `ChannelIdentity` (هویتِ جاریِ یک صفحه)، `IdentityVersion` (هر ذخیره یک نسخه)، `EpisodePillar` (ستونِ محتوایی یک قسمت)، `DriftCheck` (نتیجهٔ محافظِ انحراف برای یک قسمت) و `ConsistencySnapshot` (نمرهٔ ثبات در یک زمان، برای روند).

The models of the channel identity: the current identity of a page, its versions, the pillar of an episode, the drift-guard result of an episode and the consistency snapshots (for the trend).
"""
from __future__ import annotations

from django.db import models


class ChannelIdentity(models.Model):
    """هویتِ جاریِ یک کانال: دادهٔ نرمال‌شده (`schema.normalize`) و شمارهٔ نسخه.

    The current identity of a channel: normalised data and its version number."""

    page = models.OneToOneField("pages.ContentPage", related_name="channel_identity", on_delete=models.CASCADE)
    version = models.IntegerField(default=1)
    data = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class IdentityVersion(models.Model):
    """یک نسخهٔ ذخیره‌شدهٔ هویت (برای تاریخچه و بازگرداندن).

    One saved version of an identity (history and restore). `actor`: user | wizard | restore | system."""

    identity = models.ForeignKey(ChannelIdentity, related_name="versions", on_delete=models.CASCADE)
    version = models.IntegerField()
    data = models.JSONField(default=dict)
    note = models.CharField(max_length=300, blank=True, default="")
    actor = models.CharField(max_length=20, default="user")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """نسخهٔ تازه‌تر اول؛ هر نسخه برای هر هویت یکتاست."""

        ordering = ["-version"]
        unique_together = [("identity", "version")]


class EpisodePillar(models.Model):
    """ستونِ محتواییِ یک قسمت: خودکار (از کلیدواژه‌ها) یا دستی (مالک / «اصلاحِ یک‌کلیکی»).

    The content pillar of an episode: automatic (from keywords) or manual (the owner / a one-click fix). `pillar_key` is a key of `identity.pillars`."""

    episode = models.OneToOneField("story.Episode", related_name="pillar_tag", on_delete=models.CASCADE)
    pillar_key = models.CharField(max_length=40)
    source = models.CharField(max_length=10, default="auto")      # auto | manual
    updated_at = models.DateTimeField(auto_now=True)


class DriftCheck(models.Model):
    """نتیجهٔ آخرین بررسیِ محافظِ انحراف برای یک قسمت (بدنهٔ یافته‌ها، نمره و وضعیت).

    The latest drift-guard result of an episode: status ok | warn | block, a 0..100 score and the findings; `dismissed` = finding ids the owner accepted as exceptions."""

    episode = models.ForeignKey("story.Episode", related_name="drift_checks", on_delete=models.CASCADE)
    identity_version = models.IntegerField(default=1)
    status = models.CharField(max_length=6, default="ok")
    score = models.IntegerField(default=100)
    findings = models.JSONField(default=list, blank=True)
    dismissed = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """تازه‌ترین اول."""

        ordering = ["-id"]


class ConsistencySnapshot(models.Model):
    """نمرهٔ ثباتِ یک کانال در یک زمان (برای نمایشِ روند).

    The consistency score of a channel at one time (for the trend), with the dimension breakdown."""

    page = models.ForeignKey("pages.ContentPage", related_name="consistency_snapshots", on_delete=models.CASCADE)
    identity_version = models.IntegerField(default=1)
    window = models.IntegerField(default=12)
    score = models.IntegerField(default=0)
    dims = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """تازه‌ترین اول."""

        ordering = ["-id"]
