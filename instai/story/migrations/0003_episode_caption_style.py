"""مایگریشنِ Django «0003_episode_caption_style» برای برنامهٔ «story»: ساختارِ جدول‌ها را عوض می‌کند. ساخته‌شدهٔ خودکار است؛ دست نزنید و فقط با
makemigrations بسازید.
"""
# Per-episode caption override (render/captions.py): {} = use the page's visual.caption_style.

from django.db import migrations, models


class Migration(migrations.Migration):
    """مهاجرتِ پایگاه‌داده «0003_episode_caption_style» (برنامهٔ story): ساختِ یا تغییرِ جدول‌ها و فیلدها؛ تولیدِ خودکارِ Django است و دستی عوض
    نمی‌شود.
    """

    dependencies = [
        ("story", "0002_episode_studio_episode_translations_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="episode",
            name="caption_style",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
