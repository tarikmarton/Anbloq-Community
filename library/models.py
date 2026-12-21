import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .storage import library_storage


def library_upload_path(instance, filename):
    suffix = Path(filename).suffix.lower()[:16]
    token = uuid.uuid4().hex
    return f"{instance.owner_id}/{token[:2]}/{token}{suffix}"


class LibraryFolder(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="library_folders",
        verbose_name=_("owner"),
    )
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        related_name="children",
        verbose_name=_("parent folder"),
        blank=True,
        null=True,
    )
    name = models.CharField(_("name"), max_length=180)
    is_favorite = models.BooleanField(_("favorite"), default=False)
    trashed_at = models.DateTimeField(_("trashed at"), blank=True, null=True)
    trash_batch = models.UUIDField(_("trash batch"), blank=True, null=True)
    last_opened_at = models.DateTimeField(_("last opened at"), blank=True, null=True)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        ordering = ("name",)
        verbose_name = _("library folder")
        verbose_name_plural = _("library folders")
        indexes = [
            models.Index(fields=("owner", "parent", "trashed_at")),
            models.Index(fields=("owner", "is_favorite")),
            models.Index(fields=("owner", "updated_at")),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.parent_id:
            if self.parent_id == self.id:
                raise ValidationError({"parent": _("A folder cannot contain itself.")})
            if self.parent.owner_id != self.owner_id:
                raise ValidationError(
                    {"parent": _("Move folders only within the same Library.")}
                )
            ancestor = self.parent
            seen = {self.id}
            while ancestor:
                if ancestor.id in seen:
                    raise ValidationError(
                        {"parent": _("A folder cannot be moved into its own subfolder.")}
                    )
                seen.add(ancestor.id)
                ancestor = ancestor.parent

    @property
    def is_trashed(self):
        return self.trashed_at is not None


class LibraryFile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="library_files",
        verbose_name=_("owner"),
    )
    folder = models.ForeignKey(
        LibraryFolder,
        on_delete=models.CASCADE,
        related_name="files",
        verbose_name=_("folder"),
        blank=True,
        null=True,
    )
    name = models.CharField(_("name"), max_length=255)
    file = models.FileField(
        _("stored file"),
        upload_to=library_upload_path,
        storage=library_storage,
        max_length=500,
    )
    mime_type = models.CharField(_("MIME type"), max_length=150)
    size = models.PositiveBigIntegerField(_("size"), default=0)
    is_note = models.BooleanField(_("editable note"), default=False, editable=False)
    is_favorite = models.BooleanField(_("favorite"), default=False)
    trashed_at = models.DateTimeField(_("trashed at"), blank=True, null=True)
    trash_batch = models.UUIDField(_("trash batch"), blank=True, null=True)
    last_opened_at = models.DateTimeField(_("last opened at"), blank=True, null=True)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        ordering = ("name",)
        verbose_name = _("library file")
        verbose_name_plural = _("library files")
        indexes = [
            models.Index(fields=("owner", "folder", "trashed_at")),
            models.Index(fields=("owner", "mime_type")),
            models.Index(fields=("owner", "is_favorite")),
            models.Index(fields=("owner", "updated_at")),
            models.Index(fields=("owner", "last_opened_at")),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.folder_id and self.folder.owner_id != self.owner_id:
            raise ValidationError(
                {"folder": _("Move files only within the same Library.")}
            )

    @property
    def preview_kind(self):
        mime = self.mime_type.lower()
        if mime.startswith("image/"):
            return "image"
        if mime == "application/pdf":
            return "pdf"
        if mime.startswith("text/"):
            return "text"
        if mime.startswith("video/"):
            return "video"
        if mime.startswith("audio/"):
            return "audio"
        return "download"

    @property
    def is_trashed(self):
        return self.trashed_at is not None


class LibraryShare(models.Model):
    class Permission(models.TextChoices):
        VIEW = "view", _("Can view")
        EDIT = "edit", _("Can edit")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="created_library_shares",
        verbose_name=_("owner"),
    )
    folder = models.ForeignKey(
        LibraryFolder,
        on_delete=models.CASCADE,
        related_name="shares",
        verbose_name=_("folder"),
        blank=True,
        null=True,
    )
    file = models.ForeignKey(
        LibraryFile,
        on_delete=models.CASCADE,
        related_name="shares",
        verbose_name=_("file"),
        blank=True,
        null=True,
    )
    shared_with = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_library_shares",
        verbose_name=_("shared with"),
        blank=True,
        null=True,
    )
    link_token = models.UUIDField(
        _("share link token"), default=None, unique=True, blank=True, null=True
    )
    permission = models.CharField(
        _("permission"),
        max_length=8,
        choices=Permission.choices,
        default=Permission.VIEW,
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = _("library share")
        verbose_name_plural = _("library shares")
        indexes = [
            models.Index(fields=["link_token", "-created_at"], name="library_share_link_token_idx"),
            models.Index(fields=["shared_with"], name="library_share_shared_with_idx"),
            models.Index(fields=["file", "created_at"], name="library_share_file_date_idx"),
            models.Index(fields=["folder", "created_at"], name="library_share_folder_date_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(folder__isnull=False, file__isnull=True)
                    | Q(folder__isnull=True, file__isnull=False)
                ),
                name="library_share_exactly_one_target",
            ),
            models.CheckConstraint(
                condition=(
                    Q(shared_with__isnull=False, link_token__isnull=True)
                    | Q(shared_with__isnull=True, link_token__isnull=False)
                ),
                name="library_share_exactly_one_audience",
            ),
            models.UniqueConstraint(
                fields=("folder", "shared_with"),
                condition=Q(folder__isnull=False, shared_with__isnull=False),
                name="unique_library_folder_user_share",
            ),
            models.UniqueConstraint(
                fields=("file", "shared_with"),
                condition=Q(file__isnull=False, shared_with__isnull=False),
                name="unique_library_file_user_share",
            ),
            models.UniqueConstraint(
                fields=("folder",),
                condition=Q(folder__isnull=False, link_token__isnull=False),
                name="unique_library_folder_link_share",
            ),
            models.UniqueConstraint(
                fields=("file",),
                condition=Q(file__isnull=False, link_token__isnull=False),
                name="unique_library_file_link_share",
            ),
        ]

    def __str__(self):
        target = self.folder or self.file
        audience = self.shared_with or self.link_token
        return f"{target} -> {audience}"

    def clean(self):
        super().clean()
        target = self.folder or self.file
        if target and target.owner_id != self.owner_id:
            raise ValidationError(_("Only the owner can share this item."))
        if self.shared_with_id and self.shared_with_id == self.owner_id:
            raise ValidationError(_("You already own this item."))

    @classmethod
    def new_link_token(cls):
        return uuid.uuid4()


class UserStorageUsage(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="library_storage_usage",
        verbose_name=_("user"),
    )
    used_bytes = models.PositiveBigIntegerField(_("used bytes"), default=0)
    calculated_at = models.DateTimeField(_("calculated at"), default=timezone.now)

    class Meta:
        verbose_name = _("user storage usage")
        verbose_name_plural = _("user storage usages")

    def __str__(self):
        return f"{self.user.get_username()}: {self.used_bytes}"


class LibraryBillingCustomer(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="library_billing_customer",
        verbose_name=_("user"),
    )
    provider_customer_id = models.CharField(
        _("Stripe customer ID"),
        max_length=255,
        unique=True,
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("library billing customer")
        verbose_name_plural = _("library billing customers")

    def __str__(self):
        return f"{self.user.get_username()} ({self.provider_customer_id})"


class LibrarySubscription(models.Model):
    class Plan(models.TextChoices):
        UNKNOWN = "unknown", _("Unknown")
        FREE = "free", _("Library Free")
        PLUS = "plus", _("Library Plus")
        PRO = "pro", _("Library Pro")

    class Status(models.TextChoices):
        INCOMPLETE = "incomplete", _("Incomplete")
        INCOMPLETE_EXPIRED = "incomplete_expired", _("Incomplete and expired")
        TRIALING = "trialing", _("Trialing")
        ACTIVE = "active", _("Active")
        PAST_DUE = "past_due", _("Past due")
        CANCELED = "canceled", _("Canceled")
        UNPAID = "unpaid", _("Unpaid")
        PAUSED = "paused", _("Paused")

    ENTITLED_STATUSES = {Status.ACTIVE, Status.TRIALING}
    CHECKOUT_BLOCKING_STATUSES = {
        Status.INCOMPLETE,
        Status.TRIALING,
        Status.ACTIVE,
        Status.PAST_DUE,
        Status.UNPAID,
        Status.PAUSED,
    }
    ATTENTION_STATUSES = {Status.PAST_DUE, Status.UNPAID, Status.PAUSED}

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="library_subscription",
        verbose_name=_("user"),
    )
    plan = models.CharField(
        _("plan"), max_length=8, choices=Plan.choices, default=Plan.FREE
    )
    status = models.CharField(
        _("status"),
        max_length=32,
        choices=Status.choices,
        default=Status.INCOMPLETE,
    )
    provider_subscription_id = models.CharField(
        _("Stripe subscription ID"),
        max_length=255,
        unique=True,
        blank=True,
        null=True,
    )
    price_id = models.CharField(_("Stripe price ID"), max_length=255, blank=True)
    current_period_end = models.DateTimeField(
        _("current period end"), blank=True, null=True
    )
    cancel_at_period_end = models.BooleanField(
        _("cancel at period end"),
        default=False,
    )
    provider_event_created_at = models.DateTimeField(
        _("latest Stripe event at"),
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("library subscription")
        verbose_name_plural = _("library subscriptions")

    @property
    def is_active(self):
        return self.plan == self.Plan.FREE or (
            self.plan in {self.Plan.PLUS, self.Plan.PRO}
            and self.status in self.ENTITLED_STATUSES
        )

    @property
    def blocks_new_checkout(self):
        return bool(
            self.provider_subscription_id
            and self.plan != self.Plan.FREE
            and self.status in self.CHECKOUT_BLOCKING_STATUSES
        )

    @property
    def needs_attention(self):
        return self.status in self.ATTENTION_STATUSES

    def __str__(self):
        return f"{self.user.get_username()} ({self.plan})"


class LibraryWebhookEvent(models.Model):
    provider_event_id = models.CharField(
        _("Stripe event ID"),
        max_length=255,
        unique=True,
    )
    event_type = models.CharField(_("event type"), max_length=120)
    livemode = models.BooleanField(_("live mode"), default=False)
    received_at = models.DateTimeField(_("received at"), auto_now_add=True)
    processed_at = models.DateTimeField(
        _("processed at"),
        blank=True,
        null=True,
    )

    class Meta:
        verbose_name = _("library webhook event")
        verbose_name_plural = _("library webhook events")
        ordering = ("-received_at",)

    def __str__(self):
        return f"{self.event_type}: {self.provider_event_id}"
