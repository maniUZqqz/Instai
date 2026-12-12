"""مهاجرتِ «لحن و احساسِ صدا»: `Shot.tone` (جایگزینِ لحنِ همین نما؛ تهی = ارث از کانال/شخصیت/فیلم‌نامه).

Migration for voice tone: the per-shot override `Shot.tone` ({} = inherit)."""
from django.db import migrations, models


class Migration(migrations.Migration):
    """افزودنِ ستونِ `tone` به نما (پیش‌فرضِ تهی)."""

    dependencies = [("story", "0003_episode_caption_style")]

    operations = [
        migrations.AddField(model_name="shot", name="tone", field=models.JSONField(blank=True, default=dict)),
    ]
