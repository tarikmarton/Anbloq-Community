from django.conf import settings
from django.contrib.auth.models import User
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, render

from anbloq.age_label import mark_adult
from accounts.category_preferences import filter_categories

from ..forms import (
    FEED_SORT_CHOICES,
    SCOPE_CHOICES,
    SORT_CHOICES,
)
from ..models import (
    Category,
    Comment,
    Post,
    Tag,
)
from .common import (
    active_trace_groups,
    archive_presets,
    get_platform_stats,
    post_queryset,
    sorted_posts,
    request_shows_nsfw,
)

FEED_PAGE_SIZE = 24


def _feed_page(request, queryset, normalized_filters=None):
    try:
        page_number = max(int(request.GET.get("page", "1")), 1)
    except (TypeError, ValueError):
        page_number = 1

    offset = (page_number - 1) * FEED_PAGE_SIZE
    page_items = list(queryset[offset : offset + FEED_PAGE_SIZE + 1])
    posts = page_items[:FEED_PAGE_SIZE]
    has_next = len(page_items) > FEED_PAGE_SIZE

    def page_url(number):
        query = request.GET.copy()
        query.pop("feed_fragment", None)
        for key, value in (normalized_filters or {}).items():
            if value:
                query[key] = value
            else:
                query.pop(key, None)
        query["page"] = number
        return f"{request.path}?{query.urlencode()}"

    return posts, {
        "number": page_number,
        "has_next": has_next,
        "has_previous": page_number > 1,
        "next_url": page_url(page_number + 1) if has_next else "",
        "previous_url": page_url(page_number - 1) if page_number > 1 else "",
    }


def home(request):
    include_nsfw = request_shows_nsfw(request)
    posts = post_queryset(include_nsfw=include_nsfw, request=request)
    selected_category = None
    category_slug = request.GET.get("category", "")
    selected_sort = request.GET.get("sort", "newest")
    selected_scope = request.GET.get("scope", "all")
    valid_sorts = {value for value, _label in FEED_SORT_CHOICES}
    valid_scopes = {value for value, _label in SCOPE_CHOICES}

    if selected_sort not in valid_sorts:
        selected_sort = "newest"
    if selected_scope not in valid_scopes:
        selected_scope = "all"

    if category_slug:
        selected_category = get_object_or_404(
            Category,
            slug=category_slug,
            is_active=True,
        )
        posts = posts.filter(
            Q(category=selected_category)
            | Q(subcategory=selected_category)
            | Q(category__parent=selected_category)
            | Q(subcategory__parent=selected_category)
        )

    if selected_scope == "following":
        if request.user.is_authenticated:
            posts = posts.filter(author__follower_relationships__follower=request.user)
        else:
            posts = posts.none()

    posts = sorted_posts(posts.distinct(), selected_sort)
    posts, feed_page = _feed_page(
        request,
        posts,
        normalized_filters={
            "category": category_slug,
            "sort": selected_sort,
            "scope": selected_scope if selected_scope != "all" else "",
        },
    )

    if request.GET.get("feed_fragment") == "1":
        return render(
            request,
            "discussions/components/feed_page.html",
            {
                "posts": posts,
                "feed_page": feed_page,
                "defer_feed_images": True,
            },
        )

    context = {
        "guest_google_client_id": settings.GOOGLE_IDENTITY_CLIENT_ID,
        "posts": posts,
        "feed_page": feed_page,
        "selected_category": selected_category,
        "selected_sort": selected_sort,
        "selected_scope": selected_scope,
        "has_active_feed_filters": bool(
            selected_category
            or selected_sort != "newest"
            or selected_scope != "all"
        ),
        "trace_groups": active_trace_groups(request, include_nsfw),
        "feed_sort_choices": FEED_SORT_CHOICES,
        "active_tags": Tag.objects.annotate(
            post_count=Count(
                "posts",
                filter=Q(posts__deleted=False)
                & Q(posts__in=post_queryset(include_nsfw=include_nsfw, request=request).values("pk"))
                & ~Q(posts__post_type=Post.PostType.TRACE),
            )
        )
        .filter(post_count__gt=0)
        .order_by("-post_count", "name")[:12],
        "stats": get_platform_stats(),
        "archive_presets": archive_presets(),
    }
    return render(request, "discussions/home.html", context)


def category_detail(request, slug):
    category = get_object_or_404(
        Category.objects.select_related("knowledge_forum").prefetch_related("children"),
        slug=slug,
    )
    if not filter_categories(Category.objects.filter(pk=category.pk), request).exists():
        return render(request, "discussions/category_hidden.html")
    selected_sort = request.GET.get("sort", "newest")
    if selected_sort not in {value for value, _label in SORT_CHOICES}:
        selected_sort = "newest"

    shows_nsfw = request_shows_nsfw(request)
    if category.is_adult:
        mark_adult(request)
    posts = post_queryset(include_nsfw=shows_nsfw, request=request).filter(
        Q(category=category)
        | Q(subcategory=category)
        | Q(category__parent=category)
        | Q(subcategory__parent=category)
    )
    posts = sorted_posts(posts.distinct(), selected_sort)

    context = {
        "category": category,
        "knowledge_forum": getattr(category, "knowledge_forum", None),
        "knowledge_active": hasattr(category, "knowledge_forum"),
        "child_categories": filter_categories(category.children.filter(is_active=True), request),
        "selected_sort": selected_sort,
        "sort_choices": SORT_CHOICES,
        "posts": posts[:24],
        "shows_nsfw": shows_nsfw,
    }
    return render(request, "discussions/category.html", context)


def tag_detail(request, slug):
    tag = get_object_or_404(Tag, slug=slug)
    selected_sort = request.GET.get("sort", "newest")
    if selected_sort not in {value for value, _label in SORT_CHOICES}:
        selected_sort = "newest"

    include_nsfw = request_shows_nsfw(request)
    posts = sorted_posts(
        post_queryset(include_nsfw=include_nsfw, request=request)
        .filter(tags=tag)
        .distinct(),
        selected_sort,
    )[:24]
    if not posts and not tag.external_threads.visible(include_nsfw=include_nsfw).exists():
        if post_queryset(include_nsfw=include_nsfw).filter(tags=tag).exists():
            return render(request, "discussions/category_hidden.html")
        raise Http404
    context = {
        "tag": tag,
        "has_public_feed": Post.objects.public_blogs().filter(tags=tag).exists(),
        "selected_sort": selected_sort,
        "sort_choices": SORT_CHOICES,
        "posts": posts,
    }
    return render(request, "discussions/tag.html", context)
