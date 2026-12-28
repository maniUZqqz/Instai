"""مهاجرتِ «چه چیزی در نما حرکت می‌کند»: `Shot.motion` (دستورِ حرکتِ مدلِ ویدیو؛ تهی = از روی نما ساخته می‌شود).

Migration for the video motion prompt `Shot.motion` ("" = derived from the shot)."""
from django.db import migrations, models


class Migration(migrations.Migration):
    """افزودنِ ستونِ `motion` به نما (پیش‌فرضِ تهی)."""

    dependencies = [("story", "0004_shot_tone")]

    operations = [
        migrations.AddField(model_name="shot", name="motion", field=models.TextField(blank=True, default="")),
    ]
