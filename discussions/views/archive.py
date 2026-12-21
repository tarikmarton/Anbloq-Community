from django.core.paginator import Paginator
from django.db.models import Q
from django.http import QueryDict
from django.shortcuts import redirect, render
from django.utils import timezone

from ..forms import (
    SORT_CHOICES,
    ArchiveFilterForm,
)
from .common import (
    archive_preset_config,
    archive_presets,
    get_platform_stats,
    post_queryset,
    request_shows_nsfw,
    sorted_posts,
)


def archive(request, preset="archive"):
    if preset == "traces":
        return redirect("home")
    preset_config = archive_preset_config(preset)
    filter_data = request.GET.copy()
    if not filter_data.get("sort"):
        filter_data["sort"] = preset_config["sort"]
    form = ArchiveFilterForm(filter_data, request=request)
    posts = post_queryset(
        include_deleted=preset_config["include_deleted"],
        include_nsfw=request_shows_nsfw(request),
        request=request,
    )
    query = ""
    selected_tag = ""
    selected_sort = preset_config["sort"]
    selected_category = None

    if form.is_valid():
        query = form.cleaned_data.get("q", "").strip()
        selected_category = form.cleaned_data.get("category")
        selected_tag = form.cleaned_data.get("tag", "")
        selected_sort = form.cleaned_data.get("sort") or preset_config["sort"]

        if query:
            posts = posts.filter(
                Q(title__icontains=query)
                | Q(deleted=False, content__icontains=query)
                | Q(deleted=False, tags__name__icontains=query)
                | Q(category__name__icontains=query)
                | Q(subcategory__name__icontains=query)
            )

        if selected_category:
            posts = posts.filter(
                Q(category=selected_category)
                | Q(subcategory=selected_category)
                | Q(category__parent=selected_category)
                | Q(subcategory__parent=selected_category)
            )

        if selected_tag:
            posts = posts.filter(
                Q(tags__name__iexact=selected_tag) | Q(tags__slug__iexact=selected_tag),
                deleted=False,
            )

    if preset == "ruins":
        posts = posts.filter(Q(locked=True) | Q(deleted=True))
    elif preset == "revived":
        posts = posts.filter(latest_comment_at__isnull=False)
    elif preset == "on_this_day":
        today = timezone.localdate()
        posts = posts.filter(
            created_at__month=today.month,
            created_at__day=today.day,
        )

    posts = sorted_posts(posts.distinct(), selected_sort)
    paginator = Paginator(posts, 24)
    page = paginator.get_page(request.GET.get("page"))
    page_query = request.GET.copy()
    page_query.pop("page", None)
    archive_query = page_query.urlencode()
    # Retain the subject when changing archive view, and let each view select
    # its own default order instead of carrying a contradictory previous sort.
    view_query = QueryDict(mutable=True)
    for key in ("q", "category", "tag", "lang"):
        if request.GET.get(key):
            view_query[key] = request.GET[key]
    reset_query = QueryDict(mutable=True)
    if request.GET.get("lang"):
        reset_query["lang"] = request.GET["lang"]
    reset_url = request.path + (f"?{reset_query.urlencode()}" if reset_query else "")
    context = {
        "form": form,
        "archive_preset": preset,
        "archive_title": preset_config["title"],
        "archive_eyebrow": preset_config["eyebrow"],
        "archive_intro": preset_config["intro"],
        "archive_presets": archive_presets(),
        "query": query,
        "selected_tag": selected_tag,
        "selected_sort": selected_sort,
        "selected_sort_label": dict(SORT_CHOICES).get(selected_sort, selected_sort),
        "posts": page.object_list,
        "total_posts": paginator.count,
        "stats": get_platform_stats(),
        "archive_page": page,
        "archive_query": archive_query + "&" if archive_query else "",
        "archive_view_query": view_query.urlencode(),
        "archive_reset_url": reset_url,
        "archive_filters_open": bool(
            form.errors
            or selected_category
            or selected_tag
            or selected_sort != preset_config["sort"]
        ),
    }
    return render(request, "discussions/archive.html", context)
