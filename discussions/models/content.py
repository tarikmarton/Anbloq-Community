from datetime import timedelta

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

REVIVAL_GAP = timedelta(days=30)
from .common import comment_image_upload_path, post_image_thumbnail_path, post_image_upload_path, unique_slug
from .taxonomy import ADULT_FORUM_SLUG, Category, Tag


class RemovalReason(models.TextChoices):
    ILLEGAL = "illegal", _("Illegal content")
    DOXXING = "doxxing", _("Doxxing")
    SPAM = "spam", _("Spam")
    MALWARE = "malware", _("Malware")
    THREATS = "threats", _("Direct threats")
    VIOLENCE = "violence", _("Calls for real-world violence")
    BOT_ABUSE = "bot_abuse", _("Automated bot abuse")
    PLATFORM_RISK = "platform_risk", _("Platform risk")


class PostQuerySet(models.QuerySet):
    def general_audience(self):
        # Older imported discussions may lack the flag even in the adult forum.
        return self.filter(is_nsfw=False).exclude(
            models.Q(category__slug=ADULT_FORUM_SLUG)
            | models.Q(category__parent__slug=ADULT_FORUM_SLUG)
        )

    def public_blogs(self):
        return self.general_audience().filter(deleted=False).exclude(post_type=Post.PostType.TRACE)


class Post(models.Model):
    objects = PostQuerySet.as_manager()

    class PostType(models.TextChoices):
        DISCUSSION = "discussion", _("Discussion")
        QUESTION = "question", _("Question")
        OPINION = "opinion", _("Opinion")
        ANALYSIS = "analysis", _("Analysis")
        NEWS = "news", _("News")
        POLL = "poll", _("Poll")
        FACT_CHECK = "fact_check", _("Fact Check")
        TRACE = "trace", _("Trace")

    title = models.CharField(_("title"), max_length=180)
    slug = models.SlugField(_("slug"), max_length=220, unique=True, blank=True)
    content = models.TextField(_("content"))
    show_link_previews = models.BooleanField(_("Show link previews"), default=True)
    link_preview_exclusions = models.JSONField(default=list, blank=True, editable=False)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="posts",
        verbose_name=_("author"),
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="posts",
        verbose_name=_("category"),
    )
    subcategory = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="subcategory_posts",
        verbose_name=_("subcategory"),
        blank=True,
        null=True,
    )
    tags = models.ManyToManyField(
        Tag, related_name="posts", verbose_name=_("tags"), blank=True
    )
    post_type = models.CharField(
        _("post type"),
        max_length=20,
        choices=PostType.choices,
        default=PostType.DISCUSSION,
    )
    upvotes = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name="upvoted_posts",
        verbose_name=_("upvotes"),
        blank=True,
    )
    downvotes = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name="downvoted_posts",
        verbose_name=_("downvotes"),
        blank=True,
    )
    is_nsfw = models.BooleanField(_("NSFW"), default=False)
    nsfw_reason = models.CharField(_("NSFW reason"), max_length=160, blank=True)
    edited = models.BooleanField(_("edited"), default=False)
    locked = models.BooleanField(_("locked"), default=False)
    deleted = models.BooleanField(_("deleted"), default=False)
    removed_reason = models.CharField(
        _("removed reason"),
        max_length=32,
        choices=RemovalReason.choices,
        blank=True,
    )
    # Distinct readers per day; see discussions.view_counts.
    view_count = models.PositiveIntegerField(_("views"), default=0, editable=False)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("post")
        verbose_name_plural = _("posts")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["deleted", "created_at"], name="post_deleted_date_idx"),
            models.Index(fields=["deleted", "is_nsfw", "created_at"], name="post_feed_idx"),
            models.Index(
                fields=["author", "deleted", "created_at"],
                name="post_author_deleted_idx",
            ),
            models.Index(fields=["category", "deleted"], name="post_category_deleted_idx"),
        ]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.title)
        if self.subcategory and self.subcategory.parent:
            self.category = self.subcategory.parent
        update_fields = kwargs.get("update_fields")
        label_fields = {"category", "category_id", "subcategory", "subcategory_id", "is_nsfw"}
        check_label = update_fields is None or not label_fields.isdisjoint(update_fields)
        if check_label and not self.is_nsfw and self.category_id and self.category.is_adult:
            self.is_nsfw = True
            self.nsfw_reason = self.nsfw_reason or "18+"
            if update_fields is not None:
                kwargs["update_fields"] = set(update_fields) | {"is_nsfw", "nsfw_reason"}
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("post_detail", kwargs={"slug": self.slug})

    @property
    def requires_adult_access(self):
        return self.is_nsfw or self.category.is_adult

    @property
    def display_category(self):
        return self.subcategory or self.category

    @property
    def visible_comment_count(self):
        if hasattr(self, "comment_count"):
            return self.comment_count
        visible_comments = self._visible_comments()
        if visible_comments is not None:
            return len(visible_comments)
        return self.comments.filter(deleted=False).count()

    @property
    def last_active_at(self):
        if getattr(self, "latest_comment_at", None):
            return self.latest_comment_at

        visible_comments = self._visible_comments()
        if visible_comments is not None:
            latest_comment = max(
                (comment.created_at for comment in visible_comments), default=None
            )
            return latest_comment or self.created_at

        latest_comment = (
            self.comments.filter(deleted=False)
            .order_by("-created_at")
            .values_list("created_at", flat=True)
            .first()
        )
        return latest_comment or self.created_at

    @property
    def lifespan_days(self):
        return max((self.last_active_at.date() - self.created_at.date()).days, 0)

    @property
    def age_days(self):
        return max((timezone.now().date() - self.created_at.date()).days, 0)

    @property
    def revival_count(self):
        cutoff = self.created_at + REVIVAL_GAP
        visible_comments = self._visible_comments()
        if visible_comments is not None:
            return sum(
                1 for comment in visible_comments if comment.created_at >= cutoff
            )
        return self.comments.filter(deleted=False, created_at__gte=cutoff).count()

    @property
    def visible_participant_count(self):
        visible_comments = self._visible_comments()
        if visible_comments is not None:
            participant_ids = {self.author_id}
            participant_ids.update(comment.author_id for comment in visible_comments)
            return len(participant_ids)

        participant_ids = set(
            self.comments.filter(deleted=False)
            .values_list("author_id", flat=True)
            .distinct()
        )
        participant_ids.add(self.author_id)
        return len(participant_ids)

    @property
    def removed_label(self):
        return (
            self.get_removed_reason_display() if self.removed_reason else _("deleted")
        )

    @property
    def vote_score(self):
        return self.visible_upvote_count - self.visible_downvote_count

    @property
    def visible_upvote_count(self):
        upvote_count = getattr(self, "upvote_count", None)
        if upvote_count is not None:
            return upvote_count
        return self.upvotes.count()

    @property
    def visible_downvote_count(self):
        downvote_count = getattr(self, "downvote_count", None)
        if downvote_count is not None:
            return downvote_count
        return self.downvotes.count()

    def _visible_comments(self):
        if hasattr(self, "visible_comments_cache"):
            return self.visible_comments_cache
        return None


class PostImage(models.Model):
    post = models.ForeignKey(
        Post,
        on_delete=models.CASCADE,
        related_name="images",
        verbose_name=_("post"),
    )
    image = models.ImageField(
        _("display image"),
        upload_to=post_image_upload_path,
        max_length=500,
    )
    thumbnail = models.ImageField(
        _("feed image"),
        upload_to=post_image_thumbnail_path,
        max_length=500,
    )
    alt_text = models.CharField(_("alternative text"), max_length=300, blank=True)
    original_name = models.CharField(_("original name"), max_length=255)
    width = models.PositiveIntegerField(_("width"))
    height = models.PositiveIntegerField(_("height"))
    file_size = models.PositiveIntegerField(_("file size"), default=0)
    sort_order = models.PositiveSmallIntegerField(_("sort order"), default=0)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("post image")
        verbose_name_plural = _("post images")
        ordering = ["sort_order", "created_at"]
        indexes = [
            models.Index(fields=["post", "sort_order"], name="post_image_order_idx"),
        ]

    def __str__(self):
        return f"{self.post}: {self.original_name}"


class TraceView(models.Model):
    trace = models.ForeignKey(
        Post,
        on_delete=models.CASCADE,
        related_name="trace_views",
        limit_choices_to={"post_type": Post.PostType.TRACE},
        verbose_name=_("trace"),
    )
    viewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="viewed_traces",
        verbose_name=_("viewer"),
    )
    viewed_at = models.DateTimeField(_("viewed at"), auto_now=True)

    class Meta:
        verbose_name = _("trace view")
        verbose_name_plural = _("trace views")
        constraints = [
            models.UniqueConstraint(
                fields=["trace", "viewer"],
                name="unique_trace_viewer",
            ),
        ]
        indexes = [
            models.Index(fields=["viewer", "viewed_at"], name="trace_viewer_seen_idx"),
        ]

    def __str__(self):
        return f"{self.viewer} viewed {self.trace}"


class PostViewMark(models.Model):
    """Marks that one reader already counted for a post today.

    The key is a keyed hash of post, reader and day, so neither IP addresses
    nor user ids are stored. Marks older than two days are deleted.
    """

    key = models.CharField(_("key"), max_length=64, unique=True)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = _("post view mark")
        verbose_name_plural = _("post view marks")


class PostSource(models.Model):
    post = models.ForeignKey(
        Post,
        on_delete=models.CASCADE,
        related_name="sources",
        verbose_name=_("post"),
    )
    library_entry = models.ForeignKey(
        "sources.SourceLibraryEntry",
        on_delete=models.SET_NULL,
        related_name="post_sources",
        verbose_name=_("library entry"),
        blank=True,
        null=True,
    )
    title = models.CharField(_("source title"), max_length=180, blank=True)
    source_url = models.URLField(_("source URL"), max_length=700)
    source_platform = models.CharField(_("source platform"), max_length=80, blank=True)
    note = models.CharField(_("source note"), max_length=240, blank=True)
    sort_order = models.PositiveSmallIntegerField(_("sort order"), default=0)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("post source")
        verbose_name_plural = _("post sources")
        ordering = ["sort_order", "created_at"]
        indexes = [
            models.Index(fields=["post", "sort_order"], name="post_source_order_idx"),
            models.Index(fields=["source_platform"], name="post_source_platform_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["post", "source_url"], name="unique_post_source_url"
            ),
        ]

    def __str__(self):
        return self.title or self.source_url


class Comment(models.Model):
    class DebateLabel(models.TextChoices):
        AGREEMENT = "agreement", _("Agreement")
        COUNTERARGUMENT = "counterargument", _("Counterargument")
        ADDITION = "addition", _("Addition")
        QUESTION = "question", _("Question")
        FACT_CHECK = "fact_check", _("Fact Check")

    post = models.ForeignKey(
        Post, on_delete=models.CASCADE, related_name="comments", verbose_name=_("post")
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="comments",
        verbose_name=_("author"),
    )
    parent_comment = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        related_name="replies",
        verbose_name=_("parent comment"),
        blank=True,
        null=True,
    )
    content = models.TextField(_("content"))
    quoted_comment = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        related_name="quote_responses",
        verbose_name=_("quoted comment"),
        blank=True,
        null=True,
    )
    quoted_text = models.TextField(_("quoted text"), max_length=500, blank=True)
    debate_label = models.CharField(
        _("debate label"),
        max_length=24,
        choices=DebateLabel.choices,
        default=DebateLabel.ADDITION,
    )
    upvotes = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name="upvoted_comments",
        verbose_name=_("upvotes"),
        blank=True,
    )
    downvotes = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name="downvoted_comments",
        verbose_name=_("downvotes"),
        blank=True,
    )
    edited = models.BooleanField(_("edited"), default=False)
    deleted = models.BooleanField(_("deleted"), default=False)
    removed_reason = models.CharField(
        _("removed reason"),
        max_length=32,
        choices=RemovalReason.choices,
        blank=True,
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("comment")
        verbose_name_plural = _("comments")
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["post", "deleted", "created_at"], name="comment_post_visible_idx"),
            models.Index(
                fields=["author", "deleted", "created_at"],
                name="comment_author_deleted_idx",
            ),
        ]

    def __str__(self):
        return f"{self.author}: {self.content[:48]}"

    @property
    def removed_label(self):
        return (
            self.get_removed_reason_display() if self.removed_reason else _("deleted")
        )


class CommentImage(models.Model):
    comment = models.ForeignKey(Comment, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to=comment_image_upload_path, max_length=500)
    alt_text = models.CharField(max_length=300, blank=True)
    original_name = models.CharField(max_length=255)
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    file_size = models.PositiveIntegerField(default=0)
    sort_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order", "pk"]
