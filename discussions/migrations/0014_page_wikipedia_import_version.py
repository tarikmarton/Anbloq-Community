from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("discussions", "0013_page_wikipedia_source"),
    ]

    operations = [
        migrations.AddField(
            model_name="page",
            name="wikipedia_import_version",
            field=models.PositiveSmallIntegerField(default=1, verbose_name="Wikipedia import version"),
        ),
    ]
