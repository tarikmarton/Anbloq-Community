from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0005_profile_email_verified_at")]

    operations = [
        migrations.AlterField(
            model_name="profile", name="email_verified_at",
            field=models.DateTimeField(blank=True, default=None, null=True, verbose_name="email verified at"),
        ),
        migrations.CreateModel(
            name="RateLimitBucket",
            fields=[
                ("key", models.CharField(max_length=64, primary_key=True, serialize=False)),
                ("count", models.PositiveIntegerField(default=0)),
                ("expires_at", models.DateTimeField(db_index=True)),
            ],
        ),
    ]
