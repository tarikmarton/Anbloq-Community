import mimetypes
import unicodedata
import uuid
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.translation import gettext as _

from .models import LibraryFile, LibraryFolder, UserStorageUsage
from .plans import get_user_plan
from .storage import library_storage
from billing.entitlements import user_has_premium
from accounts.verification import publishing_blocked
from premium_tools.models import PremiumUpload


DANGEROUS_EXTENSIONS = {
    ".apk",
    ".app",
    ".bat",
    ".cmd",
    ".com",
    ".cpl",
    ".dll",
    ".dmg",
    ".exe",
    ".gadget",
    ".hta",
    ".htm",
    ".html",
    ".inf",
    ".ins",
    ".iso",
    ".jar",
    ".js",
    ".jse",
    ".lnk",
    ".msi",
    ".msp",
    ".pif",
    ".ps1",
    ".py",
    ".reg",
    ".scr",
    ".sh",
    ".svg",
    ".vb",
    ".vbe",
    ".vbs",
    ".ws",
    ".wsc",
    ".wsf",
}

TEXT_EXTENSIONS = {
    ".csv",
    ".json",
    ".log",
    ".md",
    ".rst",
    ".text",
    ".txt",
    ".xml",
    ".yaml",
    ".yml",
}


class StorageLimitExceeded(ValidationError):
    pass


def clean_item_name(value, *, max_length):
    name = unicodedata.normalize("NFC", Path(str(value)).name).strip()
    if not name or name in {".", ".."} or "\x00" in name:
        raise ValidationError(_("Enter a valid name."))
    if len(name) > max_length:
        raise ValidationError(
            _("Keep names under %(count)s characters.") % {"count": max_length + 1}
        )
    return name


def detect_mime_type(uploaded_file):
    name = clean_item_name(uploaded_file.name, max_length=255)
    extension = Path(name).suffix.lower()
    if extension in DANGEROUS_EXTENSIONS:
        raise ValidationError(
            _("%(name)s is an executable or active-content file and cannot be uploaded.")
            % {"name": name}
        )

    uploaded_file.seek(0)
    header = uploaded_file.read(8192)
    uploaded_file.seek(0)
    if header.startswith(b"MZ") or header.startswith(b"\x7fELF"):
        raise ValidationError(
            _("%(name)s appears to be executable and cannot be uploaded.")
            % {"name": name}
        )

    guessed_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    if guessed_type.startswith("image/"):
        try:
            with Image.open(uploaded_file) as image:
                image.verify()
                guessed_type = Image.MIME.get(image.format, guessed_type)
        except (Image.DecompressionBombError, UnidentifiedImageError, OSError, ValueError) as exc:
            raise ValidationError(
                _("%(name)s is not a readable image.") % {"name": name}
            ) from exc
        finally:
            uploaded_file.seek(0)
    elif extension == ".pdf":
        if not header.startswith(b"%PDF-"):
            raise ValidationError(
                _("%(name)s is not a readable PDF.") % {"name": name}
            )
        guessed_type = "application/pdf"
    elif extension in TEXT_EXTENSIONS:
        try:
            header.decode("utf-8")
        except UnicodeDecodeError:
            guessed_type = "application/octet-stream"
        else:
            guessed_type = "text/plain"

    return name, guessed_type[:150]


def validate_upload(uploaded_file, plan):
    if uploaded_file.size > plan.max_file_bytes:
        raise ValidationError(
            _("%(name)s is larger than the %(plan)s per-file limit.")
            % {"name": Path(uploaded_file.name).name, "plan": plan.label}
        )
    return detect_mime_type(uploaded_file)


def calculate_storage_usage(user, *, save=True):
    used_bytes = (
        LibraryFile.objects.filter(owner=user).aggregate(total=Sum("size"))["total"]
        or 0
    )
    used_bytes += PremiumUpload.objects.filter(user=user).aggregate(total=Sum("size"))["total"] or 0
    if save:
        UserStorageUsage.objects.update_or_create(
            user=user,
            defaults={"used_bytes": used_bytes, "calculated_at": timezone.now()},
        )
    return used_bytes


def storage_snapshot(user):
    plan = get_user_plan(user)
    used_bytes = calculate_storage_usage(user)
    percentage = min(100, round((used_bytes / plan.storage_bytes) * 100, 1)) if plan.storage_bytes else (100 if used_bytes else 0)
    if used_bytes >= plan.storage_bytes:
        warning_level = "full"
    elif percentage >= 95:
        warning_level = "critical"
    elif percentage >= 80:
        warning_level = "warning"
    else:
        warning_level = ""
    return {
        "plan": plan,
        "used_bytes": used_bytes,
        "limit_bytes": plan.storage_bytes,
        "percentage": percentage,
        "warning_level": warning_level,
    }


def store_uploads(user, uploads, *, folder=None):
    if not user_has_premium(user) or publishing_blocked(user):
        raise PermissionDenied
    if folder and folder.owner_id != user.id:
        raise ValidationError(_("Upload files only to folders you own."))
    plan = get_user_plan(user)
    uploads = list(uploads)
    if not uploads or len(uploads) > settings.ANBLOQ_LIBRARY_UPLOAD_MAX_FILES:
        raise ValidationError(_("Choose between 1 and 10 files per upload."))
    if sum(upload.size for upload in uploads) > settings.ANBLOQ_LIBRARY_UPLOAD_TOTAL_BYTES:
        raise ValidationError(_("This upload is too large."))
    prepared = []
    for uploaded_file in uploads:
        name, mime_type = validate_upload(uploaded_file, plan)
        prepared.append((uploaded_file, name, mime_type))

    added_bytes = sum(upload.size for upload, _name, _mime in prepared)
    stored_names = []
    created = []
    try:
        with transaction.atomic():
            UserStorageUsage.objects.get_or_create(user=user)
            usage = UserStorageUsage.objects.select_for_update().get(user=user)
            if LibraryFile.objects.filter(owner=user).count() + LibraryFolder.objects.filter(owner=user).count() + len(prepared) > settings.ANBLOQ_LIBRARY_MAX_ITEMS:
                raise StorageLimitExceeded(_("Your Library has reached its item limit."))
            actual_bytes = calculate_storage_usage(user, save=False)
            if actual_bytes + added_bytes > plan.storage_bytes:
                raise StorageLimitExceeded(
                    _(
                        "This upload would exceed your %(plan)s storage limit. "
                        "Existing files remain available."
                    )
                    % {"plan": plan.label}
                )

            for uploaded_file, name, mime_type in prepared:
                item = LibraryFile(
                    owner=user,
                    folder=folder,
                    name=name,
                    mime_type=mime_type,
                    size=uploaded_file.size,
                )
                item.file.save(name, uploaded_file, save=False)
                stored_names.append(item.file.name)
                item.full_clean()
                item.save()
                created.append(item)

            usage.used_bytes = actual_bytes + added_bytes
            usage.calculated_at = timezone.now()
            usage.save(update_fields=("used_bytes", "calculated_at"))
    except Exception:
        for stored_name in stored_names:
            library_storage.delete(stored_name)
        raise
    return created


def folder_descendants(folder, *, include_self=False):
    found = [folder] if include_self else []
    frontier = [folder.id]
    seen = {folder.id}
    while frontier:
        children = list(
            LibraryFolder.objects.filter(parent_id__in=frontier).select_related("parent")
        )
        frontier = []
        for child in children:
            if child.id in seen:
                continue
            seen.add(child.id)
            found.append(child)
            frontier.append(child.id)
    return found


def move_item(item, destination):
    if destination and destination.owner_id != item.owner_id:
        raise ValidationError(_("Move items only within the same Library."))
    if isinstance(item, LibraryFolder):
        invalid_ids = {folder.id for folder in folder_descendants(item, include_self=True)}
        if destination and destination.id in invalid_ids:
            raise ValidationError(_("A folder cannot be moved into its own subfolder."))
        item.parent = destination
    else:
        item.folder = destination
    item.full_clean()
    location_field = "parent" if isinstance(item, LibraryFolder) else "folder"
    item.save(update_fields=(location_field, "updated_at"))
    return item


def trash_item(item):
    trashed_at = timezone.now()
    batch = uuid.uuid4()
    if isinstance(item, LibraryFile):
        item.trashed_at = trashed_at
        item.trash_batch = batch
        item.save(update_fields=("trashed_at", "trash_batch", "updated_at"))
        return

    folders = folder_descendants(item, include_self=True)
    folder_ids = [folder.id for folder in folders]
    LibraryFolder.objects.filter(id__in=folder_ids, trashed_at__isnull=True).update(
        trashed_at=trashed_at,
        trash_batch=batch,
    )
    LibraryFile.objects.filter(
        folder_id__in=folder_ids,
        trashed_at__isnull=True,
    ).update(trashed_at=trashed_at, trash_batch=batch)


def restore_item(item):
    batch = item.trash_batch
    if not batch:
        return
    if isinstance(item, LibraryFile):
        item.trashed_at = None
        item.trash_batch = None
        item.save(update_fields=("trashed_at", "trash_batch", "updated_at"))
        return

    LibraryFolder.objects.filter(owner=item.owner, trash_batch=batch).update(
        trashed_at=None,
        trash_batch=None,
    )
    LibraryFile.objects.filter(owner=item.owner, trash_batch=batch).update(
        trashed_at=None,
        trash_batch=None,
    )


def permanently_delete_item(item):
    owner = item.owner
    with transaction.atomic():
        item.delete()
        calculate_storage_usage(owner)


def build_breadcrumbs(folder):
    breadcrumbs = []
    current = folder
    seen = set()
    while current and current.id not in seen:
        seen.add(current.id)
        breadcrumbs.append(current)
        current = current.parent
    return list(reversed(breadcrumbs))
