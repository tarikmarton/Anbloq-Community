from django.db import migrations


def enable_default_categories(apps, schema_editor):
    # Only replace the former automatic preset. Custom filters stay personal.
    previous_defaults = [
        "sexuality-and-identity", "relationships-and-dating",
        "sexual-health-and-education", "kink-and-fetish",
        "erotic-writing-and-art", "adult-industry",
        "sex-work-and-rights", "nudism-and-body",
    ]
    Profile = apps.get_model("accounts", "Profile")
    Profile.objects.using(schema_editor.connection.alias).filter(
        hidden_category_slugs=previous_defaults,
    ).update(hidden_category_slugs=[])


class Migration(migrations.Migration):
    dependencies = [("accounts", "0009_profile_hidden_category_slugs")]

    operations = [
        migrations.RunPython(enable_default_categories, migrations.RunPython.noop),
    ]
