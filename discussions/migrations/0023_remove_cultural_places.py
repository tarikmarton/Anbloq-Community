from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("discussions", "0022_postattachment_source_metadata"),
    ]

    operations = [
        migrations.DeleteModel(
            name="CulturalPlace",
        ),
    ]
