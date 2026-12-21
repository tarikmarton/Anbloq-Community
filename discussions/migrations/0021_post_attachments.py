# Generated manually because the local SQLite migration history is inconsistent.

import django.db.models.deletion
import discussions.models
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("discussions", "0020_seed_cultural_places"),
    ]

    operations = [
        migrations.CreateModel(
            name="PostAttachment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "media_type",
                    models.CharField(
                        choices=[("image", "Image"), ("video", "Video")],
                        max_length=12,
                        verbose_name="media type",
                    ),
                ),
                (
                    "file",
                    models.FileField(
                        max_length=500,
                        upload_to=discussions.models.post_attachment_upload_path,
                        verbose_name="original file",
                    ),
                ),
                (
                    "processed_file",
                    models.FileField(
                        blank=True,
                        max_length=500,
                        upload_to=discussions.models.post_attachment_processed_path,
                        verbose_name="processed file",
                    ),
                ),
                ("original_name", models.CharField(max_length=255, verbose_name="original name")),
                ("content_type", models.CharField(max_length=120, verbose_name="content type")),
                ("processed_content_type", models.CharField(blank=True, max_length=120, verbose_name="processed content type")),
                ("original_size", models.PositiveIntegerField(default=0, verbose_name="original size")),
                ("processed_size", models.PositiveIntegerField(default=0, verbose_name="processed size")),
                (
                    "processing_status",
                    models.CharField(
                        choices=[("ready", "Ready"), ("failed", "Failed")],
                        default="ready",
                        max_length=12,
                        verbose_name="processing status",
                    ),
                ),
                ("processing_error", models.TextField(blank=True, verbose_name="processing error")),
                ("sort_order", models.PositiveSmallIntegerField(default=0, verbose_name="sort order")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="created at")),
                (
                    "post",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="attachments",
                        to="discussions.post",
                        verbose_name="post",
                    ),
                ),
            ],
            options={
                "verbose_name": "post attachment",
                "verbose_name_plural": "post attachments",
                "ordering": ["sort_order", "created_at"],
            },
        ),
        migrations.AddIndex(
            model_name="postattachment",
            index=models.Index(fields=["post", "sort_order"], name="post_attachment_order_idx"),
        ),
        migrations.AddIndex(
            model_name="postattachment",
            index=models.Index(fields=["media_type", "processing_status"], name="post_attachment_type_idx"),
        ),
    ]
