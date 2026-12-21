from urllib.parse import urlparse

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q, Sum
from django.db.models.functions import Lower
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from accounts.verification import verified_email_required
from discussions.models import (
    Category,
    Post,
)
from discussions.views.common import request_shows_nsfw

from .forms import (
    ExternalThreadForm,
    SourceLibraryEntryForm,
)
from .metadata import source_platform_from_url
from .models import ExternalSource, ExternalThread, SourceLibraryEntry


SOURCE_LIBRARY_SORTS = {
    "newest": ("-created_at", "title"),
    "oldest": ("created_at", "title"),
    "updated": ("-updated_at", "title"),
    "title": (Lower("title"), "created_at"),
    "site": (Lower("site_name"), Lower("title")),
}


def source_library(request, username=None):
    query = request.GET.get("q", "").strip()
    selected_sort = request.GET.get("sort", "newest")
    if selected_sort not in SOURCE_LIBRARY_SORTS:
        selected_sort = "newest"

    library_owner = None
    selected_scope = request.GET.get("scope", "").strip()
    entries = SourceLibraryEntry.objects.select_related("owner", "owner__profile").annotate(
        usage_count=Count("post_sources", distinct=True)
    )

    if username:
        library_owner = get_object_or_404(
            User.objects.select_related("profile"), username=username
        )
        is_own_library = request.user.is_authenticated and request.user == library_owner
        entries = entries.filter(owner=library_owner)
        if not is_own_library:
            entries = entries.filter(
                visibility=SourceLibraryEntry.Visibility.PUBLIC
            )
        selected_scope = "profile"
    elif request.user.is_authenticated and selected_scope != "public":
        entries = entries.filter(owner=request.user)
        selected_scope = "mine"
        is_own_library = True
    else:
        entries = entries.filter(visibility=SourceLibraryEntry.Visibility.PUBLIC)
        selected_scope = "public"
        is_own_library = False

    if query:
        entries = entries.filter(
            Q(title__icontains=query)
            | Q(url__icontains=query)
            | Q(site_name__icontains=query)
            | Q(note__icontains=query)
            | Q(owner__username__icontains=query)
            | Q(owner__profile__display_name__icontains=query)
        )

    entries = entries.order_by(*SOURCE_LIBRARY_SORTS[selected_sort])
    total_entries = entries.count()
    site_count = entries.order_by().values("site_name").distinct().count()
    used_count = entries.aggregate(total=Sum("usage_count"))["total"] or 0
    context = {
        "library_entries": entries[:100],
        "library_owner": library_owner,
        "is_own_library": is_own_library,
        "selected_query": query,
        "selected_sort": selected_sort,
        "selected_scope": selected_scope,
        "total_entries": total_entries,
        "site_count": site_count,
        "used_count": used_count,
    }
    return render(request, "sources/source_library.html", context)


@login_required
def create_library_source(request):
    if request.method == "POST":
        form = SourceLibraryEntryForm(request.POST, user=request.user)
        if form.is_valid():
            entry = form.save(commit=False)
            entry.owner = request.user
            entry.save()
            messages.success(request, _("Source added to your library."))
            return redirect("source_library")
    else:
        initial = {
            "url": request.GET.get("url", ""),
            "title": request.GET.get("title", ""),
        }
        form = SourceLibraryEntryForm(
            initial={key: value for key, value in initial.items() if value},
            user=request.user,
        )

    return render(
        request,
        "sources/source_library_form.html",
        {
            "form": form,
            "form_title": _("Add source"),
            "form_intro": _(
                "Save a link once, then reuse it as evidence or context in future blogs."
            ),
            "submit_label": _("Add to library"),
        },
    )


@login_required
def edit_library_source(request, pk):
    entry = get_object_or_404(SourceLibraryEntry, pk=pk)
    if entry.owner != request.user:
        raise PermissionDenied

    if request.method == "POST":
        form = SourceLibraryEntryForm(
            request.POST, instance=entry, user=request.user
        )
        if form.is_valid():
            form.save()
            messages.success(request, _("Source updated."))
            return redirect("source_library")
    else:
        form = SourceLibraryEntryForm(instance=entry, user=request.user)

    return render(
        request,
        "sources/source_library_form.html",
        {
            "form": form,
            "form_title": _("Edit source"),
            "form_intro": _(
                "Update the title, note, or visibility without changing sources already attached to blogs."
            ),
            "submit_label": _("Save changes"),
        },
    )


@require_POST
@login_required
def delete_library_source(request, pk):
    entry = get_object_or_404(SourceLibraryEntry, pk=pk)
    if entry.owner != request.user:
        raise PermissionDenied
    entry.delete()
    messages.success(request, _("Source removed from your library."))
    return redirect("source_library")


def external_sources(request):
    query = request.GET.get("q", "").strip()
    selected_platform = request.GET.get("platform", "").strip()
    selected_status = request.GET.get("status", "").strip()
    source_url = normalize_source_query(query)
    threads = (
        ExternalThread.objects.visible(include_nsfw=request_shows_nsfw(request)).select_related(
            "source",
            "category",
            "subcategory",
            "discussion_post",
            "created_by",
            "import_rule",
        )
        .prefetch_related("tags")
    )

    if query:
        if source_url:
            threads = threads.filter(source_url__icontains=source_url)
        else:
            threads = threads.filter(
                Q(title__icontains=query)
                | Q(short_excerpt__icontains=query)
                | Q(source_url__icontains=query)
                | Q(platform__icontains=query)
                | Q(author_handle__icontains=query)
                | Q(tags__name__icontains=query)
            ).distinct()
    if selected_platform:
        threads = threads.filter(source__slug=selected_platform)
    if selected_status in {value for value, _label in ExternalThread.Status.choices}:
        threads = threads.filter(status=selected_status)

    sources = ExternalSource.objects.filter(active=True)
    thread_count = threads.count()
    context = {
        "threads": threads[:48],
        "sources": sources,
        "status_choices": ExternalThread.Status.choices,
        "selected_query": query,
        "selected_platform": selected_platform,
        "selected_status": selected_status,
        "thread_count": thread_count,
        "thread_platform_count": threads.order_by().values("platform").distinct().count(),
        "thread_discussion_count": threads.filter(discussion_post__isnull=False).count(),
        **quick_source_context(request, "external"),
    }
    return render(request, "sources/external_sources.html", context)


def normalize_source_query(value):
    value = value.strip()
    if not value:
        return ""
    parsed = urlparse(value)
    if parsed.scheme and parsed.netloc:
        return value
    if "." in value and " " not in value:
        return f"https://{value}"
    return ""


def source_title_from_query(query, source_url=""):
    if source_url:
        parsed = urlparse(source_url)
        path = parsed.path.strip("/").replace("-", " ").replace("_", " ")
        if path:
            return path.split("/")[-1][:160].strip().title()
        return parsed.netloc.replace("www.", "")[:160]
    return query[:160]


def matching_external_sources(source_url):
    sources = list(ExternalSource.objects.filter(active=True))
    if not source_url:
        return sources[:4]
    host = urlparse(source_url).netloc.lower()
    matches = []
    for source in sources:
        source_host = (
            urlparse(source.homepage_url).netloc.lower() if source.homepage_url else ""
        )
        name = source.name.lower()
        slug = source.slug.lower()
        if (source_host and source_host in host) or name in host or slug in host:
            matches.append(source)
    return matches or sources[:4]


def quick_source_context(request, mode):
    query = request.GET.get("q", "").strip()
    source_url = normalize_source_query(query)
    title = source_title_from_query(query, source_url)
    platform = source_platform_from_url(source_url)
    context = {
        "quick_query": query,
        "quick_source_url": source_url,
        "quick_title": title,
        "quick_platform": platform,
        "quick_is_url": bool(source_url),
    }
    if mode == "external":
        context["quick_existing_external"] = (
            ExternalThread.objects.visible(include_nsfw=request_shows_nsfw(request))
            .filter(source_url=source_url).first()
            if source_url
            else None
        )
        context["quick_external_sources"] = matching_external_sources(source_url)
    return context


@login_required
@verified_email_required
def create_external_source(request):
    if request.method == "POST":
        form = ExternalThreadForm(request.POST)
        if form.is_valid():
            thread = form.save(created_by=request.user)
            messages.success(request, _("External source saved."))
            return redirect("external_sources")
    else:
        source_url = request.GET.get("source_url", "")
        query = request.GET.get("q", "")
        initial = {
            "source_url": source_url,
            "title": request.GET.get("title")
            or source_title_from_query(query, source_url),
            "short_excerpt": request.GET.get("short_excerpt", ""),
            "license_note": request.GET.get("license_note", ""),
        }
        if request.GET.get("source"):
            initial["source"] = request.GET["source"]
        form = ExternalThreadForm(
            initial={key: value for key, value in initial.items() if value}
        )

    return render(
        request,
        "sources/external_source_form.html",
        {
            "form": form,
            "form_title": _("Add external source"),
            "form_intro": _(
                "Search first, pick the matching source card, then save it as an Anbloq reference."
            ),
            "submit_label": _("Save source"),
            **quick_source_context(request, "external"),
        },
    )


@require_POST
@login_required
@verified_email_required
def start_external_discussion(request, pk):
    thread = get_object_or_404(
        ExternalThread.objects.visible(include_nsfw=request_shows_nsfw(request))
        .exclude(discussion_post__deleted=True)
        .select_related("category", "subcategory", "discussion_post")
        .prefetch_related("tags"),
        pk=pk,
        review_status=ExternalThread.ReviewStatus.APPROVED,
    )
    if thread.discussion_post:
        return redirect(thread.discussion_post.get_absolute_url())

    category = (
        thread.category
        if thread.category and thread.category.is_active
        else Category.objects.general_forums().filter(parent__isnull=True, is_active=True)
        .order_by("sort_order", "name")
        .first()
    )
    if category is None:
        messages.error(
            request,
            _("Create a forum before starting discussions from external sources."),
        )
        return redirect("external_sources")

    source_lines = [
        _("External source reference"),
        "",
        _("Platform: %(platform)s") % {"platform": thread.platform},
        _("Original source: %(url)s") % {"url": thread.source_url},
        _("Source status: %(status)s") % {"status": thread.get_status_display()},
    ]
    if thread.author_handle:
        source_lines.append(
            _("External author: %(author)s") % {"author": thread.author_handle}
        )
    if thread.license_note:
        source_lines.append(_("License note: %(note)s") % {"note": thread.license_note})
    if thread.short_excerpt and thread.status == ExternalThread.Status.AVAILABLE:
        source_lines.extend(["", _("Short excerpt"), thread.short_excerpt])
    source_lines.extend(
        [
            "",
            _("Discussion angle"),
            _("What should Anbloq preserve, question, or debate about this source?"),
        ]
    )

    post = Post.objects.create(
        title=thread.title[:180],
        content="\n".join(source_lines),
        author=request.user,
        category=category,
        subcategory=(
            thread.subcategory
            if thread.subcategory
            and thread.subcategory.is_active
            and thread.subcategory.parent_id == category.pk
            else None
        ),
        post_type=Post.PostType.DISCUSSION,
    )
    post.tags.set(thread.tags.all())
    thread.discussion_post = post
    thread.save(update_fields=["discussion_post", "updated_at"])
    messages.success(request, _("Anbloq discussion started from the external source."))
    return redirect(post.get_absolute_url())
