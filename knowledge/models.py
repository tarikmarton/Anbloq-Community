from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from discussions.models.common import unique_slug


EMPTY_WIKIPEDIA_IMPORT = (
    ~models.Q(wikipedia_title="") & models.Q(content_html="", sections=[])
)


class PageQuerySet(models.QuerySet):
    def public(self):
        return self.filter(published=True).filter(
            models.Q(author__isnull=True)
            | models.Q(published_revision__status="approved")
        )

    def indexable(self):
        return self.public().exclude(EMPTY_WIKIPEDIA_IMPORT)

    def with_indexability(self):
        return self.annotate(search_indexable=~EMPTY_WIKIPEDIA_IMPORT)


class Page(models.Model):
    objects = PageQuerySet.as_manager()

    title = models.CharField(_("title"), max_length=140)
    slug = models.SlugField(_("slug"), max_length=160, unique=True, blank=True)
    topic = models.CharField(_("topic"), max_length=80, blank=True)
    summary = models.TextField(_("summary"), blank=True)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="knowledge_articles",
        verbose_name=_("author"),
    )
    content_html = models.TextField(_("article content"), blank=True)
    article_language = models.CharField(
        _("article language"), max_length=12, blank=True
    )
    knowledge_topic = models.ForeignKey(
        "KnowledgeTopic",
        related_name="articles",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("knowledge topic"),
    )
    published_revision = models.ForeignKey(
        "PageRevision",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="published_for",
        verbose_name=_("published revision"),
    )
    facts = models.JSONField(
        _("facts"),
        default=list,
        blank=True,
        help_text=_("List of label/value pairs shown in the page infobox."),
    )
    sections = models.JSONField(
        _("sections"),
        default=list,
        blank=True,
        help_text=_("List of heading/body sections shown in order."),
    )
    wikipedia_language = models.CharField(
        _("Wikipedia language"), max_length=12, blank=True
    )
    wikipedia_title = models.CharField(_("Wikipedia title"), max_length=300, blank=True)
    wikipedia_import_version = models.PositiveSmallIntegerField(
        _("Wikipedia import version"), default=1
    )
    source_url = models.URLField(_("source URL"), max_length=500, blank=True)
    image_url = models.URLField(_("image URL"), max_length=500, blank=True)
    image_width = models.PositiveIntegerField(_("image width"), null=True, blank=True)
    image_height = models.PositiveIntegerField(_("image height"), null=True, blank=True)
    published = models.BooleanField(_("published"), default=True)
    sort_order = models.PositiveIntegerField(_("sort order"), default=0)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        db_table = "discussions_page"
        verbose_name = _("page")
        verbose_name_plural = _("pages")
        ordering = ["sort_order", "title"]
        constraints = [
            models.UniqueConstraint(
                fields=["wikipedia_language", "wikipedia_title"],
                condition=~models.Q(wikipedia_title=""),
                name="unique_wikipedia_page",
            ),
            models.UniqueConstraint(
                fields=["knowledge_topic", "article_language"],
                condition=models.Q(knowledge_topic__isnull=False),
                name="knowledge_article_per_topic_language",
            ),
        ]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.title)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("page_detail", kwargs={"slug": self.slug})

    @property
    def content_language(self):
        return self.article_language or self.wikipedia_language


class KnowledgeForum(models.Model):
    name = models.CharField(_("name"), max_length=100)
    slug = models.SlugField(_("slug"), max_length=100, unique=True)
    description = models.TextField(_("description"))
    description_de = models.TextField(_("German description"), blank=True)
    language = models.CharField(_("language"), max_length=12)
    discussion_category = models.OneToOneField(
        "discussions.Category",
        related_name="knowledge_forum",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("forum for discussions"),
    )

    class Meta:
        ordering = ["name"]
        verbose_name = _("knowledge forum")
        verbose_name_plural = _("knowledge forums")

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return self.url_for(self.language)

    @property
    def content_languages(self):
        if self.description_de and self.language != "de":
            return (self.language, "de")
        return (self.language,)

    @property
    def has_subject_directory(self):
        return self.slug == "basic-computer-science"

    def url_for(self, language, *, subject=None):
        query = {"lang": language} if language in self.content_languages[1:] else None
        if subject and self.has_subject_directory:
            return reverse("knowledge_subject", kwargs={"slug": self.slug, "subject": subject}, query=query)
        return reverse("knowledge_forum", kwargs={"slug": self.slug}, query=query)

    def description_for(self, language):
        return self.description_de if language == "de" and self.description_de else self.description


class KnowledgeGroup(models.Model):
    forum = models.ForeignKey(KnowledgeForum, on_delete=models.CASCADE, related_name="groups")
    title = models.CharField(_("title"), max_length=160)
    title_de = models.CharField(_("German title"), max_length=160, blank=True)
    slug = models.SlugField(_("slug"), max_length=100)
    position = models.PositiveSmallIntegerField(_("position"))

    class Meta:
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["forum", "slug"], name="knowledge_unique_group_slug"),
        ]
        verbose_name = _("knowledge subject area")
        verbose_name_plural = _("knowledge subject areas")

    def __str__(self):
        return self.title

    def title_for(self, language):
        return self.title_de if language == "de" and self.title_de else self.title

    def url_for(self, language):
        path = self.forum.url_for(language, subject=self.slug)
        return path if self.forum.has_subject_directory else f"{path}#{self.slug}"


class KnowledgeTopic(models.Model):
    class Difficulty(models.TextChoices):
        UNDERGRAD = "undergrad", _("Undergraduate")
        GRADUATE = "graduate", _("Graduate")
        VERY_HIGH = "very_high", _("Very high")
        EXTREME = "extreme", _("Extreme")

    group = models.ForeignKey(KnowledgeGroup, on_delete=models.CASCADE, related_name="topics")
    number = models.PositiveSmallIntegerField(_("number"))
    title = models.CharField(_("title"), max_length=140)
    title_de = models.CharField(_("German title"), max_length=140, blank=True)
    subjects = models.CharField(_("topics covered"), max_length=240)
    subjects_de = models.CharField(_("Topics covered in German"), max_length=240, blank=True)
    difficulty = models.CharField(_("difficulty"), max_length=10, choices=Difficulty.choices)

    class Meta:
        ordering = ["number", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["group", "number"], name="knowledge_unique_topic_number"),
        ]
        verbose_name = _("knowledge topic")
        verbose_name_plural = _("knowledge topics")

    def __str__(self):
        return self.title

    def title_for(self, language):
        return self.title_de if language == "de" and self.title_de else self.title

    def subjects_for(self, language):
        return self.subjects_de if language == "de" and self.subjects_de else self.subjects


class PageRevision(models.Model):
    class Status(models.TextChoices):
        IMPORTED = "imported", _("Original Wikipedia import")
        DRAFT = "draft", _("Draft")
        PENDING = "pending", _("Awaiting review")
        APPROVED = "approved", _("Approved")
        CHANGES_REQUESTED = "changes_requested", _("Changes requested")
        WITHDRAWN = "withdrawn", _("Withdrawn")

    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="revisions")
    number = models.PositiveIntegerField(_("revision number"))
    version = models.PositiveIntegerField(default=1)
    base_updated_at = models.DateTimeField(null=True, blank=True)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="knowledge_revisions",
        verbose_name=_("author"),
    )
    title = models.CharField(_("Title"), max_length=140)
    topic = models.CharField(_("Topic"), max_length=80, blank=True)
    summary = models.TextField(_("Summary"), blank=True)
    content_html = models.TextField(_("Article content"), blank=True)
    language = models.CharField(_("Language"), max_length=12)
    edit_summary = models.CharField(_("Change summary"), max_length=300, blank=True)
    status = models.CharField(
        _("Status"),
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reviewed_knowledge_revisions",
        verbose_name=_("reviewer"),
    )
    review_note = models.TextField(_("Review note"), blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(
                fields=["page", "number"], name="unique_page_revision_number"
            ),
            models.UniqueConstraint(
                fields=["page", "author"],
                condition=models.Q(status__in=["draft", "pending"]),
                name="one_open_page_author_revision",
            ),
        ]
        indexes = [
            models.Index(
                fields=["status", "submitted_at"], name="knowledge_review_queue"
            )
        ]

    @property
    def token(self):
        return f"{self.pk}:{self.version}"

    def __str__(self):
        return f"{self.title} · {self.number}"
