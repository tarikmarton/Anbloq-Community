"""Read and replace editable notes in the private Library file storage."""

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from accounts.verification import publishing_blocked
from billing.entitlements import user_has_premium

from .models import LibraryFile, LibraryFolder, UserStorageUsage
from .plans import get_user_plan
from .services import StorageLimitExceeded, calculate_storage_usage, clean_item_name


MAX_NOTE_CHARACTERS = 100_000


class NoteConflict(ValidationError):
    pass


def clean_note_name(value):
    name = clean_item_name(value, max_length=255)
    if name.lower().endswith(".txt"):
        name = clean_item_name(name[:-4], max_length=251)
    return clean_item_name(f"{name}.txt", max_length=255)


def read_note(note):
    with note.file.open("rb") as source:
        return source.read(4 * MAX_NOTE_CHARACTERS).decode("utf-8")


def save_note(owner, *, name, content, folder=None, note_id=None, revision=None):
    if not user_has_premium(owner) or publishing_blocked(owner):
        raise PermissionDenied
    name = clean_note_name(name)
    if len(content) > MAX_NOTE_CHARACTERS or "\x00" in content:
        raise ValidationError(_("Enter valid note text."))
    data = content.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
    plan = get_user_plan(owner)
    if len(data) > plan.max_file_bytes:
        raise StorageLimitExceeded(_("This note is larger than your per-file limit."))

    stored = None
    try:
        with transaction.atomic():
            UserStorageUsage.objects.get_or_create(user=owner)
            usage = UserStorageUsage.objects.select_for_update().get(user=owner)
            if note_id:
                note = LibraryFile.objects.select_for_update().get(
                    pk=note_id, owner=owner, is_note=True, trashed_at__isnull=True,
                )
                if note.updated_at.isoformat() != revision:
                    raise NoteConflict(_("This note has changed since you opened it."))
            else:
                if folder:
                    folder = LibraryFolder.objects.select_for_update().get(
                        pk=folder.pk, owner=owner, trashed_at__isnull=True,
                    )
                items = (
                    LibraryFile.objects.filter(owner=owner).count()
                    + LibraryFolder.objects.filter(owner=owner).count()
                )
                if items >= settings.ANBLOQ_LIBRARY_MAX_ITEMS:
                    raise StorageLimitExceeded(_("Your Library has reached its item limit."))
                note = LibraryFile(owner=owner, folder=folder, mime_type="text/plain", is_note=True)

            projected_bytes = calculate_storage_usage(owner, save=False) - note.size + len(data)
            if projected_bytes > plan.storage_bytes and len(data) > note.size:
                raise StorageLimitExceeded(_("Saving this note would exceed your Library storage limit."))

            storage = note.file.storage
            old_name = note.file.name
            note.name = name
            note.size = len(data)
            # Write a new object first so a failed database save leaves the old note intact.
            note.file.save(name, ContentFile(data), save=False)
            stored = note.file.name
            if note_id:
                note.save(update_fields=("name", "size", "file", "updated_at"))
            else:
                note.save()
            usage.used_bytes = projected_bytes
            usage.calculated_at = timezone.now()
            usage.save(update_fields=("used_bytes", "calculated_at"))
            if old_name:
                transaction.on_commit(lambda: storage.delete(old_name), robust=True)
    except Exception:
        if stored:
            storage.delete(stored)
        raise
    return note
