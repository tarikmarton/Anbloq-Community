from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from discussions.models import Category, Tag
from discussions.models.common import unique_slug
from discussions.models.taxonomy import ADULT_FORUM_SLUG


class ExternalSource(models.Model):
    name = models.CharField(_("name"), max_length=80, unique=True)
    slug = models.SlugField(_("slug"), max_length=100, unique=True, blank=True)
    homepage_url = models.URLField(_("homepage URL"), max_length=500, blank=True)
    default_license_note = models.CharField(
        _("default license note"), max_length=240, blank=True
    )
    default_import_method = models.CharField(
        _("default import method"),
        max_length=16,
        choices=(
            ("manual", _("Manual")),
            ("api", _("API")),
            ("embed", _("Embed")),
        ),
        default="manual",
    )
    active = models.BooleanField(_("active"), default=True)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        db_table = "discussions_externalsource"
        verbose_name = _("external source")
        verbose_name_plural = _("external sources")
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.name)
        super().save(*args, **kwargs)


class SourceLibraryEntry(models.Model):
    class Visibility(models.TextChoices):
        PUBLIC = "public", _("Public")
        PRIVATE = "private", _("Private")

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="source_library_entries",
        verbose_name=_("owner"),
    )
    title = models.CharField(_("title"), max_length=180)
    url = models.URLField(_("URL"), max_length=700)
    site_name = models.CharField(_("website"), max_length=80, blank=True)
    note = models.TextField(_("note"), max_length=500, blank=True)
    visibility = models.CharField(
        _("visibility"),
        max_length=12,
        choices=Visibility.choices,
        default=Visibility.PUBLIC,
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("source library entry")
        verbose_name_plural = _("source library entries")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["owner", "-created_at"], name="source_owner_created_idx"),
            models.Index(
                fields=["visibility", "-created_at"], name="source_public_created_idx"
            ),
            models.Index(fields=["site_name"], name="source_library_site_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "url"], name="unique_source_library_owner_url"
            ),
        ]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        from .metadata import source_platform_from_url

        self.site_name = source_platform_from_url(self.url)
        super().save(*args, **kwargs)


class ExternalImportRule(models.Model):
    name = models.CharField(_("name"), max_length=120, unique=True)
    source = models.ForeignKey(
        ExternalSource,
        on_delete=models.PROTECT,
        related_name="import_rules",
        verbose_name=_("source"),
    )
    query = models.CharField(
        _("query"),
        max_length=240,
        blank=True,
        help_text=_("Human-readable search topic or platform query."),
    )
    search_terms = models.JSONField(
        _("search terms"),
        default=list,
        blank=True,
        help_text=_("Terms used by the automatic source connector."),
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        related_name="external_import_rules",
        verbose_name=_("category"),
        blank=True,
        null=True,
    )
    subcategory = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        related_name="external_subcategory_import_rules",
        verbose_name=_("subcategory"),
        blank=True,
        null=True,
    )
    tags = models.ManyToManyField(
        Tag,
        related_name="external_import_rules",
        verbose_name=_("tags"),
        blank=True,
        db_table="discussions_externalimportrule_tags",
    )
    min_external_score = models.PositiveIntegerField(
        _("minimum external score"), default=20
    )
    min_comment_count = models.PositiveIntegerField(
        _("minimum comment count"), default=5
    )
    daily_limit = models.PositiveSmallIntegerField(_("daily limit"), default=10)
    lookback_days = models.PositiveSmallIntegerField(_("lookback days"), default=2)
    active = models.BooleanField(_("active"), default=True)
    last_run_at = models.DateTimeField(_("last run at"), blank=True, null=True)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        db_table = "discussions_externalimportrule"
        verbose_name = _("external import rule")
        verbose_name_plural = _("external import rules")
        ordering = ["source__name", "name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if self.subcategory and self.subcategory.parent:
            self.category = self.subcategory.parent
        super().save(*args, **kwargs)


class ExternalImportRun(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", _("Running")
        SUCCESS = "success", _("Success")
        FAILED = "failed", _("Failed")

    rule = models.ForeignKey(
        ExternalImportRule,
        on_delete=models.SET_NULL,
        related_name="runs",
        verbose_name=_("rule"),
        blank=True,
        null=True,
    )
    status = models.CharField(
        _("status"), max_length=16, choices=Status.choices, default=Status.RUNNING
    )
    started_at = models.DateTimeField(_("started at"), auto_now_add=True)
    finished_at = models.DateTimeField(_("finished at"), blank=True, null=True)
    candidates_found = models.PositiveIntegerField(_("candidates found"), default=0)
    created_count = models.PositiveIntegerField(_("created count"), default=0)
    skipped_count = models.PositiveIntegerField(_("skipped count"), default=0)
    error_message = models.TextField(_("error message"), blank=True)

    class Meta:
        db_table = "discussions_externalimportrun"
        verbose_name = _("external import run")
        verbose_name_plural = _("external import runs")
        ordering = ["-started_at"]

    def __str__(self):
        rule_name = self.rule.name if self.rule_id else _("manual import run")
        return f"{rule_name} - {self.status}"


class ExternalThreadQuerySet(models.QuerySet):
    def visible(self, *, include_nsfw=False):
        threads = self.filter(review_status__in=[
            ExternalThread.ReviewStatus.APPROVED,
            ExternalThread.ReviewStatus.ARCHIVED_ONLY,
        ])
        if not include_nsfw:
            threads = threads.exclude(
                models.Q(category__slug=ADULT_FORUM_SLUG)
                | models.Q(category__parent__slug=ADULT_FORUM_SLUG)
                | models.Q(discussion_post__is_nsfw=True)
                | models.Q(discussion_post__category__slug=ADULT_FORUM_SLUG)
            )
        return threads


class ExternalThread(models.Model):
    objects = ExternalThreadQuerySet.as_manager()

    class Status(models.TextChoices):
        AVAILABLE = "available", _("Available")
        DELETED = "deleted", _("Deleted")
        REMOVED = "removed", _("Removed")
        PRIVATE = "private", _("Private")

    class ImportMethod(models.TextChoices):
        MANUAL = "manual", _("Manual")
        API = "api", _("API")
        EMBED = "embed", _("Embed")

    class ReviewStatus(models.TextChoices):
        APPROVED = "approved", _("Approved")
        PENDING_REVIEW = "pending_review", _("Pending review")
        REJECTED = "rejected", _("Rejected")
        ARCHIVED_ONLY = "archived_only", _("Archived only")

    source = models.ForeignKey(
        ExternalSource,
        on_delete=models.PROTECT,
        related_name="threads",
        verbose_name=_("source"),
    )
    platform = models.CharField(_("platform"), max_length=80)
    external_id = models.CharField(_("external ID"), max_length=255, blank=True)
    author_handle = models.CharField(_("author handle"), max_length=120, blank=True)
    source_url = models.URLField(_("source URL"), max_length=700, unique=True)
    title = models.CharField(_("title"), max_length=240)
    short_excerpt = models.TextField(_("short excerpt"), blank=True)
    published_at = models.DateTimeField(_("published at"), blank=True, null=True)
    last_seen_at = models.DateTimeField(_("last seen at"), blank=True, null=True)
    status = models.CharField(
        _("status"), max_length=16, choices=Status.choices, default=Status.AVAILABLE
    )
    license_note = models.CharField(_("license note"), max_length=240, blank=True)
    import_method = models.CharField(
        _("import method"),
        max_length=16,
        choices=ImportMethod.choices,
        default=ImportMethod.MANUAL,
    )
    review_status = models.CharField(
        _("review status"),
        max_length=20,
        choices=ReviewStatus.choices,
        default=ReviewStatus.APPROVED,
    )
    import_rule = models.ForeignKey(
        ExternalImportRule,
        on_delete=models.SET_NULL,
        related_name="threads",
        verbose_name=_("import rule"),
        blank=True,
        null=True,
    )
    import_run = models.ForeignKey(
        ExternalImportRun,
        on_delete=models.SET_NULL,
        related_name="threads",
        verbose_name=_("import run"),
        blank=True,
        null=True,
    )
    matched_terms = models.JSONField(_("matched terms"), default=list, blank=True)
    archive_score = models.PositiveSmallIntegerField(_("archive score"), default=0)
    external_score = models.PositiveIntegerField(_("external score"), default=0)
    external_comment_count = models.PositiveIntegerField(
        _("external comment count"), default=0
    )
    external_last_activity_at = models.DateTimeField(
        _("external last activity at"), blank=True, null=True
    )
    last_checked_at = models.DateTimeField(_("last checked at"), blank=True, null=True)
    category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        related_name="external_threads",
        verbose_name=_("category"),
        blank=True,
        null=True,
    )
    subcategory = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        related_name="external_subcategory_threads",
        verbose_name=_("subcategory"),
        blank=True,
        null=True,
    )
    tags = models.ManyToManyField(
        Tag,
        related_name="external_threads",
        verbose_name=_("tags"),
        blank=True,
        db_table="discussions_externalthread_tags",
    )
    discussion_post = models.OneToOneField(
        "discussions.Post",
        on_delete=models.SET_NULL,
        related_name="external_source_thread",
        verbose_name=_("discussion post"),
        blank=True,
        null=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="external_threads",
        verbose_name=_("created by"),
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        db_table = "discussions_externalthread"
        verbose_name = _("external thread")
        verbose_name_plural = _("external threads")
        ordering = ["-published_at", "-created_at"]
        indexes = [
            models.Index(
                fields=["platform", "external_id"], name="ext_thread_platform_idx"
            ),
            models.Index(
                fields=["status", "last_seen_at"], name="ext_thread_status_idx"
            ),
            models.Index(
                fields=["review_status", "archive_score"], name="ext_thread_review_idx"
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["platform", "external_id"],
                condition=~models.Q(external_id=""),
                name="unique_external_thread_platform_id",
            ),
        ]

    def __str__(self):
        return f"{self.platform}: {self.title}"

    def save(self, *args, **kwargs):
        if not self.platform and self.source_id:
            self.platform = self.source.name
        if not self.license_note and self.source_id:
            self.license_note = self.source.default_license_note
        if self.subcategory and self.subcategory.parent:
            self.category = self.subcategory.parent
        super().save(*args, **kwargs)

    @property
    def display_author(self):
        return self.author_handle or _("unknown author")

    @property
    def is_available(self):
        return self.status == self.Status.AVAILABLE


class ExternalCommentReference(models.Model):
    thread = models.ForeignKey(
        ExternalThread,
        on_delete=models.CASCADE,
        related_name="comment_references",
        verbose_name=_("thread"),
    )
    external_id = models.CharField(_("external ID"), max_length=255, blank=True)
    parent_external_id = models.CharField(
        _("parent external ID"), max_length=255, blank=True
    )
    author_handle = models.CharField(_("author handle"), max_length=120, blank=True)
    short_excerpt = models.TextField(_("short excerpt"), blank=True)
    source_url = models.URLField(_("source URL"), max_length=700, blank=True)
    published_at = models.DateTimeField(_("published at"), blank=True, null=True)
    status = models.CharField(
        _("status"),
        max_length=16,
        choices=ExternalThread.Status.choices,
        default=ExternalThread.Status.AVAILABLE,
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        db_table = "discussions_externalcommentreference"
        verbose_name = _("external comment reference")
        verbose_name_plural = _("external comment references")
        ordering = ["published_at", "created_at"]

    def __str__(self):
        return f"{self.thread.platform}: {self.external_id or self.author_handle}"
