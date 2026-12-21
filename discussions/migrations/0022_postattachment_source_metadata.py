from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("discussions", "0021_post_attachments"),
    ]

    operations = [
        migrations.AddField(
            model_name="postattachment",
            name="attribution",
            field=models.CharField(blank=True, max_length=240, verbose_name="attribution"),
        ),
        migrations.AddField(
            model_name="postattachment",
            name="license_note",
            field=models.CharField(blank=True, max_length=240, verbose_name="license note"),
        ),
        migrations.AddField(
            model_name="postattachment",
            name="source_platform",
            field=models.CharField(blank=True, max_length=80, verbose_name="source platform"),
        ),
        migrations.AddField(
            model_name="postattachment",
            name="source_url",
            field=models.URLField(blank=True, max_length=700, verbose_name="source URL"),
        ),
    ]
