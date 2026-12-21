"""Explicit personal category filters, independent of the separate NSFW opt-in."""

from django.db.models import Q

GUEST_CATEGORY_SESSION_KEY = "hidden_category_slugs"


def default_hidden_category_slugs():
    return []


def hidden_category_slugs(request):
    if not hasattr(request, "_hidden_category_slugs"):
        if request.user.is_authenticated:
            values = request.user.profile.hidden_category_slugs
        else:
            values = getattr(request, "session", {}).get(
                GUEST_CATEGORY_SESSION_KEY, default_hidden_category_slugs()
            )
        request._hidden_category_slugs = frozenset(values)
    return request._hidden_category_slugs


def hidden_post_q(slugs, prefix=""):
    return (
        Q(**{f"{prefix}category__slug__in": slugs})
        | Q(**{f"{prefix}category__parent__slug__in": slugs})
        | Q(**{f"{prefix}subcategory__slug__in": slugs})
        | Q(**{f"{prefix}subcategory__parent__slug__in": slugs})
    )


def filter_category_posts(queryset, request, prefix=""):
    return queryset.exclude(hidden_post_q(hidden_category_slugs(request), prefix))


def filter_categories(queryset, request):
    slugs = hidden_category_slugs(request)
    return queryset.exclude(Q(slug__in=slugs) | Q(parent__slug__in=slugs))


def post_category_hidden(post, request):
    slugs = hidden_category_slugs(request)
    for category in (post.category, post.subcategory):
        if category and (category.slug in slugs or
                         (category.parent_id and category.parent.slug in slugs)):
            return True
    return False
