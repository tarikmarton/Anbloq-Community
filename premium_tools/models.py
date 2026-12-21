import uuid
from pathlib import Path

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


_SAFE_PREMIUM_EXTENSIONS = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".txt",
    ".csv",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
}


def premium_upload_path(instance, filename):
    extension = Path(filename).suffix.lower()
    if extension not in _SAFE_PREMIUM_EXTENSIONS:
        extension = ""
    return f"premium/{instance.user_id}/uploads/{uuid.uuid4().hex}{extension}"


class PremiumNote(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="premium_notes",
        verbose_name=_("user"),
    )
    title = models.CharField(_("title"), max_length=140)
    body = models.TextField(_("body"))
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        db_table = "discussions_premiumnote"
        verbose_name = _("premium note")
        verbose_name_plural = _("premium notes")
        ordering = ["-updated_at", "-created_at"]

    def __str__(self):
        return self.title


class PremiumUpload(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="premium_uploads",
        verbose_name=_("user"),
    )
    file = models.FileField(_("file"), upload_to=premium_upload_path)
    original_name = models.CharField(_("original name"), max_length=255)
    content_type = models.CharField(_("content type"), max_length=120, blank=True)
    size = models.PositiveIntegerField(_("size"), default=0)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        db_table = "discussions_premiumupload"
        verbose_name = _("premium upload")
        verbose_name_plural = _("premium uploads")
        ordering = ["-created_at"]

    def __str__(self):
        return self.original_name


# Keep migration serialization paths stable after splitting models.py.
premium_upload_path.__module__ = "discussions.models"
