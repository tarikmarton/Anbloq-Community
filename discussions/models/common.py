import uuid
from datetime import timedelta
from pathlib import Path

from django.utils.text import slugify

REVIVAL_GAP = timedelta(days=30)


def upload_extension(filename, fallback=""):
    suffix = Path(filename).suffix.lower()
    if suffix and len(suffix) <= 10:
        return suffix
    return fallback


def post_attachment_upload_path(instance, filename):
    extension = upload_extension(filename)
    return (
        f"posts/{instance.post_id}/attachments/original/{uuid.uuid4().hex}{extension}"
    )


def post_attachment_processed_path(instance, filename):
    extension = upload_extension(filename, ".mp4")
    return (
        f"posts/{instance.post_id}/attachments/processed/{uuid.uuid4().hex}{extension}"
    )


def post_image_upload_path(instance, filename):
    extension = ".gif" if Path(filename).suffix.lower() == ".gif" else ".webp"
    return f"posts/{instance.post_id}/images/display/{uuid.uuid4().hex}{extension}"


def post_image_thumbnail_path(instance, filename):
    extension = ".gif" if Path(filename).suffix.lower() == ".gif" else ".webp"
    return f"posts/{instance.post_id}/images/feed/{uuid.uuid4().hex}{extension}"


def comment_image_upload_path(instance, filename):
    extension = ".gif" if Path(filename).suffix.lower() == ".gif" else ".webp"
    return f"comments/{instance.comment_id}/{uuid.uuid4().hex}{extension}"


def unique_slug(instance, value):
    base_slug = slugify(value) or "item"
    slug = base_slug
    index = 2
    model = instance.__class__

    while model.objects.filter(slug=slug).exclude(pk=instance.pk).exists():
        slug = f"{base_slug}-{index}"
        index += 1

    return slug


# Keep migration serialization paths stable after splitting models.py.
post_attachment_upload_path.__module__ = "discussions.models"
post_attachment_processed_path.__module__ = "discussions.models"
post_image_upload_path.__module__ = "discussions.models"
post_image_thumbnail_path.__module__ = "discussions.models"
