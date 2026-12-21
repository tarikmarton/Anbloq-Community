from django.db import migrations, models


OLD_DEFAULT_COLOR = "#ffffff"
NEW_DEFAULT_COLOR = "#e6b93f"


def update_default_premium_name_colors(apps, schema_editor):
    Profile = apps.get_model("discussions", "Profile")
    Profile.objects.filter(premium_name_color__iexact=OLD_DEFAULT_COLOR).update(
        premium_name_color=NEW_DEFAULT_COLOR,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("discussions", "0031_profile_premium_name_color"),
    ]

    operations = [
        migrations.AlterField(
            model_name="profile",
            name="premium_name_color",
            field=models.CharField(
                default=NEW_DEFAULT_COLOR,
                max_length=7,
                verbose_name="premium name color",
            ),
        ),
        migrations.RunPython(update_default_premium_name_colors, migrations.RunPython.noop),
    ]
