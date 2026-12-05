"""مایگریشنِ Django «0002_stylepreview» برای برنامهٔ «styles»: ساختارِ جدول‌ها را عوض می‌کند. ساخته‌شدهٔ خودکار است؛ دست نزنید و فقط با makemigrations
بسازید.
"""
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """مهاجرتِ پایگاه‌داده «0002_stylepreview» (برنامهٔ styles): ساختِ یا تغییرِ جدول‌ها و فیلدها؛ تولیدِ خودکارِ Django است و دستی عوض نمی‌شود."""

    dependencies = [
        ("assets", "0002_initial"),
        ("styles", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="StylePreview",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("style_key", models.CharField(max_length=64, unique=True)),
                ("prompt_hash", models.CharField(blank=True, default="", max_length=40)),
                ("device", models.CharField(blank=True, default="", max_length=80)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "asset",
                    models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="assets.asset"),
                ),
            ],
            options={"ordering": ["style_key"]},
        ),
    ]
