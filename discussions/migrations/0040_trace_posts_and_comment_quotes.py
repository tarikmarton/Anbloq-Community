from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("discussions", "0039_canonical_forum_structure")]

    operations = [
        migrations.AlterField(
            model_name="post",
            name="post_type",
            field=models.CharField(
                choices=[
                    ("discussion", "Discussion"),
                    ("question", "Question"),
                    ("opinion", "Opinion"),
                    ("analysis", "Analysis"),
                    ("news", "News"),
                    ("poll", "Poll"),
                    ("fact_check", "Fact Check"),
                    ("trace", "Trace"),
                ],
                default="discussion",
                max_length=20,
                verbose_name="post type",
            ),
        ),
        migrations.AddField(
            model_name="comment",
            name="quoted_comment",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="quote_responses",
                to="discussions.comment",
                verbose_name="quoted comment",
            ),
        ),
        migrations.AddField(
            model_name="comment",
            name="quoted_text",
            field=models.TextField(blank=True, max_length=500, verbose_name="quoted text"),
        ),
    ]
