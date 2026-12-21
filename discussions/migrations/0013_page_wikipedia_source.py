from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("discussions", "0012_math_format_binomialtest"),
    ]

    operations = [
        migrations.AddField(
            model_name="page",
            name="source_url",
            field=models.URLField(blank=True, max_length=500, verbose_name="source URL"),
        ),
        migrations.AddField(
            model_name="page",
            name="wikipedia_language",
            field=models.CharField(blank=True, max_length=12, verbose_name="Wikipedia language"),
        ),
        migrations.AddField(
            model_name="page",
            name="wikipedia_title",
            field=models.CharField(blank=True, max_length=300, verbose_name="Wikipedia title"),
        ),
        migrations.AddConstraint(
            model_name="page",
            constraint=models.UniqueConstraint(
                condition=~models.Q(wikipedia_title=""),
                fields=("wikipedia_language", "wikipedia_title"),
                name="unique_wikipedia_page",
            ),
        ),
    ]
