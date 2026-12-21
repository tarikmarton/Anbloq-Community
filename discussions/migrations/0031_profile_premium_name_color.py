from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("discussions", "0030_post_images"),
    ]

    operations = [
        migrations.AddField(
            model_name="profile",
            name="premium_name_color",
            field=models.CharField(default="#ffffff", max_length=7, verbose_name="premium name color"),
        ),
    ]
