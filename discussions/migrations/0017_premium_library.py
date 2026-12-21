from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import discussions.models


class Migration(migrations.Migration):

    dependencies = [
        ("discussions", "0016_auto_source_imports"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PremiumNote",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=140, verbose_name="title")),
                ("body", models.TextField(verbose_name="body")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="created at")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="updated at")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="premium_notes", to=settings.AUTH_USER_MODEL, verbose_name="user")),
            ],
            options={
                "verbose_name": "premium note",
                "verbose_name_plural": "premium notes",
                "ordering": ["-updated_at", "-created_at"],
            },
        ),
        migrations.CreateModel(
            name="PremiumUpload",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("file", models.FileField(upload_to=discussions.models.premium_upload_path, verbose_name="file")),
                ("original_name", models.CharField(max_length=255, verbose_name="original name")),
                ("content_type", models.CharField(blank=True, max_length=120, verbose_name="content type")),
                ("size", models.PositiveIntegerField(default=0, verbose_name="size")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="created at")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="premium_uploads", to=settings.AUTH_USER_MODEL, verbose_name="user")),
            ],
            options={
                "verbose_name": "premium upload",
                "verbose_name_plural": "premium uploads",
                "ordering": ["-created_at"],
            },
        ),
    ]
