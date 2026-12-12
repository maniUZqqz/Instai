"""مایگریشنِ «0001_initial» برای برنامهٔ chanid (هویتِ کانال): جدول‌های هویت، نسخه‌ها، ستونِ قسمت، نتیجهٔ محافظ و نمرهٔ ثبات.

Initial migration of the channel-identity app."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """ساختِ پنج جدولِ هویتِ کانال."""

    initial = True

    dependencies = [("pages", "0004_keep_legacy_loudness"), ("story", "0004_shot_tone")]

    operations = [
        migrations.CreateModel(
            name="ChannelIdentity",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("version", models.IntegerField(default=1)),
                ("data", models.JSONField(default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("page", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="channel_identity", to="pages.contentpage")),
            ],
        ),
        migrations.CreateModel(
            name="IdentityVersion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("version", models.IntegerField()),
                ("data", models.JSONField(default=dict)),
                ("note", models.CharField(blank=True, default="", max_length=300)),
                ("actor", models.CharField(default="user", max_length=20)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("identity", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="versions", to="chanid.channelidentity")),
            ],
            options={"ordering": ["-version"], "unique_together": {("identity", "version")}},
        ),
        migrations.CreateModel(
            name="EpisodePillar",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("pillar_key", models.CharField(max_length=40)),
                ("source", models.CharField(default="auto", max_length=10)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("episode", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="pillar_tag", to="story.episode")),
            ],
        ),
        migrations.CreateModel(
            name="DriftCheck",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("identity_version", models.IntegerField(default=1)),
                ("status", models.CharField(default="ok", max_length=6)),
                ("score", models.IntegerField(default=100)),
                ("findings", models.JSONField(blank=True, default=list)),
                ("dismissed", models.JSONField(blank=True, default=list)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("episode", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="drift_checks", to="story.episode")),
            ],
            options={"ordering": ["-id"]},
        ),
        migrations.CreateModel(
            name="ConsistencySnapshot",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("identity_version", models.IntegerField(default=1)),
                ("window", models.IntegerField(default=12)),
                ("score", models.IntegerField(default=0)),
                ("dims", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("page", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="consistency_snapshots", to="pages.contentpage")),
            ],
            options={"ordering": ["-id"]},
        ),
    ]
