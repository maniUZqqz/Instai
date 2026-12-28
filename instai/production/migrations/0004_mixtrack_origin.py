"""مهاجرتِ «منبعِ ردیفِ میکس»: `MixTrack.origin`؛ ردیف‌های قدیمی از روی متنشان شناخته می‌شوند و هر چه شناخته نشد «دستی» می‌ماند (یعنی هیچ برنامه‌ای پاکش نمی‌کند).

Migration for `MixTrack.origin`: old rows are recognised by their text; anything unrecognised stays «hand», which no plan ever replaces."""
from django.db import migrations, models
from django.db.models import F


def recognise(apps, schema_editor):
    """ردیف‌های قدیمیِ خودکار را auto و فایل‌های خودِ کاربر را own علامت می‌زند."""
    Track = apps.get_model("production", "MixTrack")
    Track.objects.filter(kind="music", label="موسیقیِ زمینه").update(origin="auto")
    Track.objects.filter(kind="ambience", prompt__startswith="ambience of ", prompt__endswith=", no music, no speech").update(origin="auto")
    Track.objects.filter(pk__in=list(Track.objects.filter(kind="sfx", shot__isnull=False, shot__sfx=F("prompt")).exclude(prompt="").values_list("pk", flat=True))).update(origin="auto")
    Track.objects.filter(pk__in=[t.pk for t in Track.objects.filter(prompt="", asset__isnull=False).select_related("asset") if (t.asset.provenance or {}).get("source") == "upload"]).update(origin="own")


class Migration(migrations.Migration):
    """افزودنِ یک ستون با پیش‌فرض و شناختنِ ردیف‌های قدیمی."""

    dependencies = [("production", "0003_voicetone")]

    operations = [
        migrations.AddField(model_name="mixtrack", name="origin", field=models.CharField(
            choices=[("auto", "auto"), ("plan", "plan"), ("edited", "edited"), ("own", "own"), ("hand", "hand")], default="hand", max_length=8)),
        migrations.RunPython(recognise, migrations.RunPython.noop),
    ]
