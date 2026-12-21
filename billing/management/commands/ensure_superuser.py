import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


SUPERUSER_ENVIRONMENT_VARIABLES = (
    "ANBLOQ_SUPERUSER_USERNAME",
    "ANBLOQ_SUPERUSER_EMAIL",
    "ANBLOQ_SUPERUSER_PASSWORD",
)


class Command(BaseCommand):
    help = "Create or update the deployment superuser from environment variables."

    @transaction.atomic
    def handle(self, *args, **options):
        credentials = {name: os.getenv(name, "").strip() for name in SUPERUSER_ENVIRONMENT_VARIABLES}
        configured_values = [value for value in credentials.values() if value]

        if not configured_values:
            self.stdout.write("Superuser bootstrap skipped: no credentials configured.")
            return

        missing = [name for name, value in credentials.items() if not value]
        if missing:
            raise CommandError(f"Superuser bootstrap is incomplete. Missing: {', '.join(missing)}")

        user_model = get_user_model()
        username = credentials["ANBLOQ_SUPERUSER_USERNAME"]
        email = credentials["ANBLOQ_SUPERUSER_EMAIL"]
        password = credentials["ANBLOQ_SUPERUSER_PASSWORD"]
        user, created = user_model.objects.get_or_create(
            username=username,
            defaults={
                "email": email,
                "is_active": True,
                "is_staff": True,
                "is_superuser": True,
            },
        )

        validate_password(password, user=user)
        user.email = email
        user.is_active = True
        user.is_staff = True
        user.is_superuser = True
        user.set_password(password)
        user.save(update_fields=("email", "is_active", "is_staff", "is_superuser", "password"))

        action = "created" if created else "updated"
        self.stdout.write(self.style.SUCCESS(f'Superuser "{username}" {action}.'))
