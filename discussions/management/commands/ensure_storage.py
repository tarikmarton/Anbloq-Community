from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from anbloq.persistent_storage import (
    PersistentStorageError,
    configure_runtime_storage,
)


class Command(BaseCommand):
    help = "Create media and library directories and require a Railway volume in production."

    def handle(self, *args, **options):
        try:
            configure_runtime_storage(
                settings.MEDIA_ROOT,
                settings.ANBLOQ_LIBRARY_STORAGE_ROOT,
                stream=self.stdout,
            )
        except PersistentStorageError as exc:
            raise CommandError(str(exc)) from exc
