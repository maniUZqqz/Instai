"""مهاجرتِ نقش‌های «زبانِ دوم» برای دارایی‌ها (`narration_en`، `final_en` و ...)؛ فقط فهرستِ انتخاب‌ها، ستون عوض نمی‌شود."""
from django.db import migrations, models


class Migration(migrations.Migration):
    """فهرستِ نقش‌های دارایی، با ده نقشِ زبانِ دوم."""

    dependencies = [
        ('assets', '0002_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='asset',
            name='role',
            field=models.CharField(choices=[('keyframe', 'keyframe'), ('layer', 'layer'), ('narration', 'narration'), ('music', 'music'), ('sfx', 'sfx'), ('shot_clip', 'shot_clip'), ('render_clip', 'render_clip'), ('preview', 'preview'), ('final', 'final'), ('cover', 'cover'), ('subtitles', 'subtitles'), ('reference', 'reference'), ('export', 'export'), ('other', 'other'), ('narration_fa', 'narration_fa'), ('narration_en', 'narration_en'), ('clip_fa', 'clip_fa'), ('clip_en', 'clip_en'), ('preview_fa', 'preview_fa'), ('preview_en', 'preview_en'), ('final_fa', 'final_fa'), ('final_en', 'final_en'), ('subs_fa', 'subs_fa'), ('subs_en', 'subs_en')], default='other', max_length=14),
        ),
    ]
