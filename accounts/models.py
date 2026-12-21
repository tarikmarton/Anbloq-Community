import uuid
from pathlib import Path

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .category_preferences import default_hidden_category_slugs


class RateLimitBucket(models.Model):
    """Short-lived, hashed abuse counters shared across server processes."""

    key = models.CharField(max_length=64, primary_key=True)
    count = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(db_index=True)


def profile_image_upload_path(instance, filename):
    extension = ".gif" if Path(filename).suffix.lower() == ".gif" else ".webp"
    return f"profiles/{instance.user_id}/avatar/{uuid.uuid4().hex}{extension}"


def profile_banner_upload_path(instance, filename):
    extension = ".gif" if Path(filename).suffix.lower() == ".gif" else ".webp"
    return f"profiles/{instance.user_id}/banner/{uuid.uuid4().hex}{extension}"


class Profile(models.Model):
    class Role(models.TextChoices):
        MEMBER = "member", _("Member")
        DEVELOPER = "developer", _("Developer")
        MODERATOR = "moderator", _("Moderator")

    class ThemePreference(models.TextChoices):
        SYSTEM = "system", _("System")
        DARK = "dark", _("Dark")
        LEDGER = "ledger", _("Ledger")
        NOCTURNE = "nocturne", _("Nocturne")
        SIGNAL = "signal", _("Signal")

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
        verbose_name=_("user"),
    )
    display_name = models.CharField(_("display name"), max_length=80, blank=True)
    hidden_category_slugs = models.JSONField(default=default_hidden_category_slugs, blank=True)
    role = models.CharField(
        _("platform role"), max_length=16, choices=Role.choices, default=Role.MEMBER,
        help_text=_("Developers and moderators can manage all posts. Only administrators can assign roles."),
    )
    bio = models.TextField(_("bio"), blank=True)
    profile_image = models.URLField(_("profile image"), blank=True)
    banner_image = models.URLField(_("banner image"), blank=True)
    profile_image_file = models.ImageField(
        _("profile picture"),
        upload_to=profile_image_upload_path,
        max_length=500,
        blank=True,
    )
    banner_image_file = models.ImageField(
        _("profile banner"),
        upload_to=profile_banner_upload_path,
        max_length=500,
        blank=True,
    )
    location = models.CharField(_("location"), max_length=120, blank=True)
    website = models.URLField(_("website"), blank=True)
    accent_color = models.CharField(_("accent color"), max_length=20, default="#ffd100")
    premium_name_color = models.CharField(
        _("premium name color"), max_length=7, default="#e6b93f"
    )
    # Legacy preference stored before the interface followed the device setting.
    theme_preference = models.CharField(
        _("theme preference"),
        max_length=12,
        choices=ThemePreference.choices,
        default=ThemePreference.SYSTEM,
    )
    # Accounts created by operators (admin, createsuperuser) count as verified.
    # Self-service registration and email changes clear this until the emailed
    # link is confirmed; Google/GitHub sign-ins arrive with a verified address.
    email_verified_at = models.DateTimeField(
        _("email verified at"), null=True, blank=True, default=None
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        db_table = "discussions_profile"
        verbose_name = _("profile")
        verbose_name_plural = _("profiles")

    def __str__(self):
        return self.display_name or self.user.get_username()

    def get_absolute_url(self):
        return reverse("profile", kwargs={"username": self.user.username})

    @property
    def email_verified(self):
        return self.email_verified_at is not None

    @property
    def profile_image_src(self):
        if self.profile_image_file:
            if self.profile_image_file.name.lower().endswith(".gif"):
                from billing.entitlements import user_has_premium

                if not user_has_premium(self.user):
                    return self.profile_image
            return self.profile_image_file.url
        return self.profile_image

    @property
    def banner_image_src(self):
        if self.banner_image_file:
            if self.banner_image_file.name.lower().endswith(".gif"):
                from billing.entitlements import user_has_premium

                if not user_has_premium(self.user):
                    return self.banner_image
            return self.banner_image_file.url
        return self.banner_image


class ProfileBadgePreference(models.Model):
    profile = models.OneToOneField(
        Profile, on_delete=models.CASCADE, related_name="badge_preference", primary_key=True
    )
    hidden_kinds = models.JSONField(default=list, blank=True)


class GoogleIdentity(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="google_identity",
        verbose_name=_("user"),
    )
    subject = models.CharField(
        _("Google account ID"),
        max_length=255,
        unique=True,
    )
    email = models.EmailField(_("Google email"))
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        db_table = "accounts_google_identity"
        verbose_name = _("Google identity")
        verbose_name_plural = _("Google identities")

    def __str__(self):
        return f"{self.user.get_username()} ({self.email})"


class GitHubIdentity(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="github_identity",
        verbose_name=_("user"),
    )
    subject = models.CharField(_("GitHub account ID"), max_length=255, unique=True)
    email = models.EmailField(_("GitHub email"))
    login = models.CharField(_("GitHub login"), max_length=255, blank=True)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("GitHub identity")
        verbose_name_plural = _("GitHub identities")

    def __str__(self):
        return f"{self.user.get_username()} ({self.login or self.email})"


class Follow(models.Model):
    follower = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="following_relationships",
        verbose_name=_("follower"),
    )
    following = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="follower_relationships",
        verbose_name=_("following"),
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        db_table = "discussions_follow"
        verbose_name = _("follow")
        verbose_name_plural = _("follows")
        constraints = [
            models.UniqueConstraint(
                fields=["follower", "following"], name="unique_follow"
            ),
            models.CheckConstraint(
                condition=~models.Q(follower=models.F("following")),
                name="prevent_self_follow",
            ),
        ]

    def __str__(self):
        return f"{self.follower} -> {self.following}"


class Notification(models.Model):
    class Kind(models.TextChoices):
        COMMENT = "comment", _("New comment")
        REPLY = "reply", _("New reply")
        SAVED = "saved", _("Saved discussion update")
        FOLLOW = "follow", _("New follower")

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sent_notifications"
    )
    kind = models.CharField(max_length=12, choices=Kind.choices)
    post = models.ForeignKey(
        "discussions.Post", on_delete=models.CASCADE, null=True, blank=True,
        related_name="notifications",
    )
    comment = models.ForeignKey(
        "discussions.Comment", on_delete=models.CASCADE, null=True, blank=True,
        related_name="notifications",
    )
    follow = models.OneToOneField(
        Follow, on_delete=models.CASCADE, null=True, blank=True,
        related_name="notification",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["recipient", "read_at", "-created_at"], name="notification_unread_idx"),
            models.Index(fields=["recipient", "-created_at"], name="notification_date_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["recipient", "comment"], name="unique_comment_notification"),
            models.CheckConstraint(
                condition=~models.Q(recipient=models.F("actor")),
                name="prevent_self_notification",
            ),
        ]

    def get_target_url(self):
        if self.comment_id:
            return f"{self.post.get_absolute_url()}?comment={self.comment_id}#comment-{self.comment_id}"
        return reverse("profile", kwargs={"username": self.actor.username})
