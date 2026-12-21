from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import (
    Count,
    DateTimeField,
    F,
    IntegerField,
    OuterRef,
    Prefetch,
    Q,
    Subquery,
)
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from accounts.roles import can_manage_posts
from accounts.category_preferences import filter_category_posts

from ..models import (
    Comment,
    Post,
    PostImage,
    PostSource,
    SafetyStatus,
)

User = get_user_model()


TRACE_LIFETIME = timedelta(hours=24)
GUEST_NSFW_SESSION_KEY = "guest_nsfw"


def active_trace_groups(request, include_nsfw, author=None):
    manager = can_manage_posts(request.user)
    traces = post_queryset(include_nsfw=include_nsfw, include_traces=True, request=request).filter(
        post_type=Post.PostType.TRACE,
        created_at__gte=timezone.now() - TRACE_LIFETIME,
    )
    if author is not None:
        traces = traces.filter(author=author)
    traces = list(traces.order_by("created_at", "pk"))
    if not traces:
        return []

    seen_ids = set()
    if request.user.is_authenticated:
        seen_ids = set(
            request.user.viewed_traces.filter(trace__in=traces).values_list(
                "trace_id", flat=True
            )
        )

    groups_by_author = {}
    for trace in traces:
        trace_author = trace.author
        group = groups_by_author.setdefault(
            trace_author.pk,
            {
                "author": trace_author,
                "frames": [],
                "trace_ids": set(),
                "latest_at": trace.created_at,
                "is_owner": request.user.is_authenticated
                and request.user.pk == trace_author.pk,
            },
        )
        group["latest_at"] = max(group["latest_at"], trace.created_at)
        group["trace_ids"].add(trace.pk)
        images = list(trace.images.all())
        if images:
            for image in images:
                group["frames"].append({"trace": trace, "image": image})
        else:
            # Keep freshly-created legacy traces viewable during the transition.
            group["frames"].append({"trace": trace, "image": None})

    groups = list(groups_by_author.values())
    for group in groups:
        group["can_delete"] = group["is_owner"] or manager
        group["is_seen"] = group["is_owner"] or group["trace_ids"].issubset(seen_ids)
    groups.sort(
        key=lambda group: (
            not group["is_owner"],
            group["is_seen"],
            -group["latest_at"].timestamp(),
        )
    )
    return groups


def user_shows_nsfw(user):
    if not getattr(user, "is_authenticated", False):
        return False
    safety_status, was_created = SafetyStatus.objects.get_or_create(user=user)
    return safety_status.show_nsfw


def request_shows_nsfw(request):
    """Use account settings for members and an explicit session choice for guests."""
    if request.user.is_authenticated:
        return user_shows_nsfw(request.user)
    return getattr(request, "session", {}).get(GUEST_NSFW_SESSION_KEY) == "show"


def count_subquery(queryset, group_field):
    return Coalesce(
        Subquery(
            queryset.order_by()
            .values(group_field)
            .annotate(total=Count("pk"))
            .values("total")[:1],
            output_field=IntegerField(),
        ),
        0,
    )


def post_queryset(include_deleted=False, include_nsfw=True, include_traces=False, request=None):
    comment_count = count_subquery(
        Comment.objects.filter(post_id=OuterRef("pk"), deleted=False),
        "post_id",
    )
    upvote_count = count_subquery(
        Post.upvotes.through.objects.filter(post_id=OuterRef("pk")),
        "post_id",
    )
    downvote_count = count_subquery(
        Post.downvotes.through.objects.filter(post_id=OuterRef("pk")),
        "post_id",
    )
    latest_comment_at = Subquery(
        Comment.objects.filter(post_id=OuterRef("pk"), deleted=False)
        .order_by("-created_at")
        .values("created_at")[:1],
        output_field=DateTimeField(),
    )

    queryset = (
        Post.objects.select_related(
            "author",
            "author__profile__badge_preference",
            "author__billing_customer__subscription",
            "category",
            "subcategory",
        )
        .prefetch_related(
            "tags",
            Prefetch(
                "comments",
                queryset=Comment.objects.filter(deleted=False).select_related(
                    "author",
                    "author__profile",
                    "author__billing_customer__subscription",
                ),
                to_attr="visible_comments_cache",
            ),
            Prefetch(
                "sources",
                queryset=PostSource.objects.order_by("sort_order", "created_at"),
            ),
            Prefetch(
                "images",
                queryset=PostImage.objects.order_by("sort_order", "created_at"),
            ),
        )
        .annotate(
            comment_count=comment_count,
            upvote_count=upvote_count,
            downvote_count=downvote_count,
            latest_comment_at=latest_comment_at,
        )
        .annotate(
            activity_at=Coalesce("latest_comment_at", "created_at"),
            net_vote_score=F("upvote_count") - F("downvote_count"),
            controversy_score=F("comment_count")
            + F("downvote_count")
            - F("upvote_count"),
        )
    )

    if not include_deleted:
        queryset = queryset.filter(deleted=False)
    if not include_nsfw:
        queryset = queryset.filter(is_nsfw=False)
    if not include_traces:
        queryset = queryset.exclude(post_type=Post.PostType.TRACE)

    return filter_category_posts(queryset, request) if request is not None else queryset


def sorted_posts(queryset, sort):
    if sort == "active":
        return queryset.order_by(
            "-activity_at",
            "-comment_count",
            "-created_at",
            "-pk",
        )
    if sort == "discussed":
        return queryset.order_by("-comment_count", "-created_at", "-pk")
    if sort == "popular":
        return queryset.order_by(
            "-net_vote_score",
            "-upvote_count",
            "-created_at",
            "-pk",
        )
    if sort == "oldest":
        return queryset.order_by("created_at", "pk")
    if sort == "revived":
        return queryset.filter(latest_comment_at__isnull=False).order_by(
            "-activity_at",
            "-comment_count",
            "-created_at",
            "-pk",
        )
    if sort == "controversial":
        return queryset.order_by(
            "-controversy_score",
            "-comment_count",
            "-created_at",
            "-pk",
        )
    return queryset.order_by("-created_at", "-pk")


def safe_post_redirect(request, fallback_url):
    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return fallback_url


def archive_presets():
    return [
        {
            "key": "on_this_day",
            "title": _("On This Day"),
            "description": _("Threads created on this calendar day across different years."),
            "url_name": "archive_on_this_day",
            "icon": "calendar-days",
        },
        {
            "key": "oldest",
            "title": _("Oldest Threads"),
            "description": _("The oldest still-visible discussions in the archive."),
            "url_name": "archive_oldest",
            "icon": "clock",
        },
        {
            "key": "revived",
            "title": _("Recently Revived"),
            "description": _(
                "Threads with new activity after their original publication."
            ),
            "url_name": "archive_revived",
            "icon": "activity",
        },
        {
            "key": "controversial",
            "title": _("Most Controversial"),
            "description": _(
                "Discussion-heavy threads ranked by replies and vote disagreement."
            ),
            "url_name": "archive_controversial",
            "icon": "message-circle",
        },
        {
            "key": "ruins",
            "title": _("Hall of Ruins"),
            "description": _(
                "Locked and removed discussions kept as visible structure."
            ),
            "url_name": "archive_ruins",
            "icon": "landmark",
        },
    ]


def archive_preset_config(preset):
    configs = {
        "on_this_day": {
            "title": _("On This Day"),
            "eyebrow": _("Archive calendar"),
            "intro": _("Threads first published on this calendar day, regardless of year."),
            "sort": "oldest",
            "include_deleted": False,
        },
        "oldest": {
            "title": _("Oldest Threads"),
            "eyebrow": _("Archive"),
            "intro": _(
                "Browse the oldest still-visible threads. Older discussions remain part of the public record."
            ),
            "sort": "oldest",
            "include_deleted": False,
        },
        "revived": {
            "title": _("Recently Revived"),
            "eyebrow": _("Archive"),
            "intro": _(
                "Threads ordered by the latest visible activity after the original blog."
            ),
            "sort": "revived",
            "include_deleted": False,
        },
        "controversial": {
            "title": _("Most Controversial"),
            "eyebrow": _("Archive"),
            "intro": _(
                "A transparent proxy: reply-heavy discussions ranked above blogs with lighter response."
            ),
            "sort": "controversial",
            "include_deleted": False,
        },
        "ruins": {
            "title": _("Hall of Ruins"),
            "eyebrow": _("Archive"),
            "intro": _(
                "Locked and removed threads remain visible as structure, not erased from history."
            ),
            "sort": "oldest",
            "include_deleted": True,
        },
    }
    return configs.get(
        preset,
        {
            "title": _("Archive"),
            "eyebrow": _("Explore"),
            "intro": _(
                "Browse durable discussions by search, forum, tag, and transparent sorting."
            ),
            "sort": "newest",
            "include_deleted": False,
        },
    )


def thread_history(post):
    events = [
        {
            "icon": "clock",
            "label": _("Created"),
            "timestamp": post.created_at,
        }
    ]

    if post.edited:
        events.append(
            {"icon": "square-pen", "label": _("Edited"), "timestamp": post.updated_at}
        )
    if post.locked:
        events.append(
            {"icon": "lock-keyhole", "label": _("Locked"), "timestamp": post.updated_at}
        )
    if post.deleted:
        events.append(
            {"icon": "trash-2", "label": _("Deleted"), "timestamp": post.updated_at}
        )
    if post.last_active_at != post.created_at:
        events.append(
            {
                "icon": "activity",
                "label": _("Last active"),
                "timestamp": post.last_active_at,
            }
        )
    if post.revival_count:
        events.append(
            {
                "icon": "activity",
                "label": _("Revived %(count)s times") % {"count": post.revival_count},
                "timestamp": post.last_active_at,
            }
        )

    return events


def get_platform_stats():
    """
    Get platform-wide statistics in a single database query.
    Combines multiple counts into one aggregation to avoid N+1 queries.
    """
    from django.db.models import Count as CountAnnotation

    # Get all stats in one query using aggregation
    stats_result = Post.objects.filter(deleted=False).exclude(
        post_type=Post.PostType.TRACE
    ).aggregate(
        post_count=CountAnnotation('pk'),
        locked_count=CountAnnotation('pk', filter=Q(locked=True)),
    )

    # Get comment and user counts separately (different tables)
    comment_count = Comment.objects.filter(deleted=False).count()
    member_count = User.objects.count()

    return {
        "posts": stats_result.get("post_count", 0),
        "comments": comment_count,
        "members": member_count,
        "locked": stats_result.get("locked_count", 0),
    }


def account_age_label(user):
    age_days = max((timezone.now() - user.date_joined).days, 0)
    if age_days >= 365:
        years = age_days // 365
        return _("Old account") if years >= 2 else _("Known user")
    if age_days >= 30:
        return _("Known user")
    return _("Newcomer")
