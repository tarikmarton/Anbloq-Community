from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("discussions", "0040_trace_posts_and_comment_quotes"),
    ]

    operations = [
        migrations.CreateModel(
            name="TraceView",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("viewed_at", models.DateTimeField(auto_now=True, verbose_name="viewed at")),
                (
                    "trace",
                    models.ForeignKey(
                        limit_choices_to={"post_type": "trace"},
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="trace_views",
                        to="discussions.post",
                        verbose_name="trace",
                    ),
                ),
                (
                    "viewer",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="viewed_traces",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="viewer",
                    ),
                ),
            ],
            options={
                "verbose_name": "trace view",
                "verbose_name_plural": "trace views",
            },
        ),
        migrations.AddConstraint(
            model_name="traceview",
            constraint=models.UniqueConstraint(
                fields=("trace", "viewer"),
                name="unique_trace_viewer",
            ),
        ),
        migrations.AddIndex(
            model_name="traceview",
            index=models.Index(
                fields=["viewer", "viewed_at"],
                name="trace_viewer_seen_idx",
            ),
        ),
    ]
