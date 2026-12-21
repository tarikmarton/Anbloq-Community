from django.db import migrations, models


OLD_DEFAULT_ACCENT = "#0e7c66"
NEW_DEFAULT_ACCENT = "#ffd100"


def update_old_default_profile_accents(apps, schema_editor):
    Profile = apps.get_model("discussions", "Profile")
    Profile.objects.filter(accent_color__iexact=OLD_DEFAULT_ACCENT).update(accent_color=NEW_DEFAULT_ACCENT)


class Migration(migrations.Migration):

    dependencies = [
        ("discussions", "0028_remove_communities"),
    ]

    operations = [
        migrations.AlterField(
            model_name="profile",
            name="accent_color",
            field=models.CharField(default=NEW_DEFAULT_ACCENT, max_length=20, verbose_name="accent color"),
        ),
        migrations.RunPython(update_old_default_profile_accents, migrations.RunPython.noop),
    ]
