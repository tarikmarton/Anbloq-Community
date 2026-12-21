from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class SafetyStatus(models.Model):
    class BanReason(models.TextChoices):
        SPAM = "spam", _("Spam")
        DOXXING = "doxxing", _("Doxxing")
        THREATS = "threats", _("Direct threats")
        MALWARE = "malware", _("Malware")
        BOT_ABUSE = "bot_abuse", _("Automated bot abuse")
        PLATFORM_RISK = "platform_risk", _("Platform risk")

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="safety_status",
        verbose_name=_("user"),
    )
    has_confirmed_age = models.BooleanField(_("confirmed 18+"), default=False)
    age_confirmed_at = models.DateTimeField(
        _("age confirmed at"), blank=True, null=True
    )
    show_nsfw = models.BooleanField(_("show NSFW content"), default=False)
    is_banned = models.BooleanField(_("banned"), default=False)
    ban_reason = models.CharField(
        _("ban reason"), max_length=32, choices=BanReason.choices, blank=True
    )
    ban_note = models.TextField(_("ban note"), blank=True)
    banned_until = models.DateTimeField(_("banned until"), blank=True, null=True)
    banned_at = models.DateTimeField(_("banned at"), blank=True, null=True)
    banned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="issued_bans",
        verbose_name=_("banned by"),
        blank=True,
        null=True,
    )
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        db_table = "discussions_safetystatus"
        verbose_name = _("safety status")
        verbose_name_plural = _("safety statuses")

    def __str__(self):
        return f"{self.user} safety"

    @property
    def is_currently_banned(self):
        return self.is_banned and (
            self.banned_until is None or self.banned_until > timezone.now()
        )

    @property
    def ban_label(self):
        return self.get_ban_reason_display() if self.ban_reason else _("Platform risk")


class SitePolicy(models.Model):
    class PolicyKey(models.TextChoices):
        IMPRINT = "imprint", _("Imprint")
        RULES = "rules", _("Rules")
        SAFETY = "safety", _("Safety")

    key = models.CharField(
        _("policy key"), max_length=24, choices=PolicyKey.choices, unique=True
    )
    title = models.CharField(_("title"), max_length=160)
    body = models.TextField(_("body"), blank=True)
    published = models.BooleanField(_("published"), default=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        db_table = "discussions_sitepolicy"
        verbose_name = _("site policy")
        verbose_name_plural = _("site policies")
        ordering = ["key"]

    def __str__(self):
        return self.title


class Report(models.Model):
    class TargetType(models.TextChoices):
        POST = "post", _("Post")
        COMMENT = "comment", _("Comment")

    class Reason(models.TextChoices):
        ILLEGAL = "illegal", _("Illegal content")
        CHILD_SAFETY = "child_safety", _("Sexual abuse or exploitation of minors")
        DOXXING = "doxxing", _("Doxxing")
        SPAM = "spam", _("Spam")
        MALWARE = "malware", _("Malware")
        THREATS = "threats", _("Direct threats")
        VIOLENCE = "violence", _("Calls for real-world violence")
        BOT_ABUSE = "bot_abuse", _("Automated bot abuse")
        OTHER = "other", _("Other")

    class Status(models.TextChoices):
        OPEN = "open", _("Open")
        REVIEWED = "reviewed", _("Reviewed")
        ACTIONED = "actioned", _("Actioned")
        DISMISSED = "dismissed", _("Dismissed")

    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="reports",
        verbose_name=_("reporter"),
        blank=True,
        null=True,
    )
    # Guest contact details, with the exception in Article 16(2)(c) DSA.
    reporter_name = models.CharField(_("reporter name"), max_length=120, blank=True)
    reporter_email = models.EmailField(_("reporter email"), blank=True)
    good_faith = models.BooleanField(_("confirmed in good faith"), default=False)
    target_type = models.CharField(
        _("target type"), max_length=12, choices=TargetType.choices
    )
    post = models.ForeignKey(
        "discussions.Post",
        on_delete=models.CASCADE,
        related_name="reports",
        verbose_name=_("post"),
        blank=True,
        null=True,
    )
    comment = models.ForeignKey(
        "discussions.Comment",
        on_delete=models.CASCADE,
        related_name="reports",
        verbose_name=_("comment"),
        blank=True,
        null=True,
    )
    reason = models.CharField(_("reason"), max_length=24, choices=Reason.choices)
    detail = models.TextField(_("additional context"), blank=True)
    status = models.CharField(
        _("status"), max_length=16, choices=Status.choices, default=Status.OPEN
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    resolved_at = models.DateTimeField(_("resolved at"), blank=True, null=True)

    class Meta:
        db_table = "discussions_report"
        verbose_name = _("report")
        verbose_name_plural = _("reports")
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        target_type="post", post__isnull=False, comment__isnull=True
                    )
                    | models.Q(
                        target_type="comment", comment__isnull=False, post__isnull=True
                    )
                ),
                name="valid_report_target",
            ),
        ]

    def __str__(self):
        target = self.post or self.comment
        return f"{self.reporter} reported {target}"
