from django.db import migrations, models
from django.db.models import F
import django.utils.timezone


def mark_existing_profiles_verified(apps, schema_editor):
    # Accounts that existed before email verification keep full access. Their
    # creation date is the most honest "verified" trace we have.
    Profile = apps.get_model("accounts", "Profile")
    Profile.objects.update(email_verified_at=F("created_at"))


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0004_githubidentity"),
    ]

    operations = [
        migrations.AddField(
            model_name="profile",
            name="email_verified_at",
            field=models.DateTimeField(
                blank=True,
                default=django.utils.timezone.now,
                null=True,
                verbose_name="email verified at",
            ),
        ),
        migrations.RunPython(
            mark_existing_profiles_verified, migrations.RunPython.noop
        ),
    ]
