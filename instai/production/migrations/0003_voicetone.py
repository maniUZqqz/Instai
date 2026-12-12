"""مهاجرتِ «لحن و احساسِ صدا»: `VoiceReference.emotion` و `VoiceReference.base` (نمونهٔ مرجعِ هر احساس) و `VoiceCast.tone` (لحنِ پیش‌فرضِ شخصیت).

Migration for voice tone: per-emotion reference clips (`emotion`, `base`) and the character's default tone (`VoiceCast.tone`)."""
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """افزودنِ سه ستونِ لحن (هر کدام پیش‌فرض دارد، پس دادهٔ قدیمی دست نمی‌خورد)."""

    dependencies = [("production", "0002_alter_characterrig_source")]

    operations = [
        migrations.AddField(model_name="voicereference", name="emotion", field=models.CharField(default="neutral", max_length=16)),
        migrations.AddField(model_name="voicereference", name="base", field=models.ForeignKey(
            blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="emotion_clips", to="production.voicereference")),
        migrations.AddField(model_name="voicecast", name="tone", field=models.JSONField(blank=True, default=dict)),
    ]
