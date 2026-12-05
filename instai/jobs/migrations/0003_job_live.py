"""مایگریشنِ Django «0003_job_live» برای برنامهٔ «jobs»: ساختارِ جدول‌ها را عوض می‌کند. ساخته‌شدهٔ خودکار است؛ دست نزنید و فقط با makemigrations
بسازید.
"""
from django.db import migrations, models


class Migration(migrations.Migration):
    """مهاجرتِ پایگاه‌داده «0003_job_live» (برنامهٔ jobs): ساختِ یا تغییرِ جدول‌ها و فیلدها؛ تولیدِ خودکارِ Django است و دستی عوض نمی‌شود."""

    dependencies = [
        ("jobs", "0002_pairingcode_workernode_remotetask"),
    ]

    operations = [
        migrations.AddField(
            model_name="job",
            name="live",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
