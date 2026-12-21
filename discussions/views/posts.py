from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q, Value
from django.core.cache import cache
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.utils.translation import get_language
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from accounts.verification import publishing_blocked, verified_email_required
from accounts.roles import can_manage_posts
from accounts.category_preferences import post_category_hidden
from moderation.post_actions import log_post_action
from anbloq.age_label import mark_adult
from anbloq.seo import absolute_url

from ..forms import (
    CommentForm,
    PostForm,
    TraceForm,
)
from ..models import (
    Category,
    Comment,
    PollOption,
    PollVote,
    Post,
    SavedPost,
    TraceView,
)
from ..pdf_export import build_post_pdf
from ..comment_threads import comment_page
from ..share_image import render_share_image
from ..view_counts import record_post_view
from .common import (
    archive_presets,
    post_queryset,
    safe_post_redirect,
    thread_history,
    request_shows_nsfw,
)

RELATED_THREAD_LIMIT = 5


def poll_view(post, user):
    """Results and voting state of a blog's poll, or None without a poll."""
    poll = getattr(post, "poll", None)
    if poll is None:
        return None
    options = list(poll.options.annotate(vote_count=Count("votes")))
    total = sum(option.vote_count for option in options)
    for option in options:
        option.percent = round(option.vote_count * 100 / total) if total else 0
    user_choice = (
        poll.votes.filter(voter=user).values_list("option_id", flat=True).first()
        if user.is_authenticated
        else None
    )
    return {
        "poll": poll,
        "options": options,
        "total": total,
        "user_choice": user_choice,
        "can_vote": user.is_authenticated and poll.is_open and not post.locked and not post.deleted,
    }


def related_threads(post, request):
    """Threads sharing tags or the forum, most shared tags first."""
    tag_ids = list(post.tags.values_list("pk", flat=True))
    match = Q(category=post.category)
    shared_tags = Value(0)
    if tag_ids:
        match |= Q(tags__in=tag_ids)
        shared_tags = Count("tags", filter=Q(tags__in=tag_ids), distinct=True)
    return (
        post_queryset(include_nsfw=request_shows_nsfw(request), request=request)
        .exclude(pk=post.pk)
        .filter(match)
        .annotate(shared_tags=shared_tags)
        .order_by("-shared_tags", "-comment_count", "-created_at")
        .distinct()[:RELATED_THREAD_LIMIT]
    )


def post_detail(request, slug):
    post = get_object_or_404(post_queryset(), slug=slug)
    if request.user != post.author and post_category_hidden(post, request):
        return render(request, "discussions/category_hidden.html")
    if post.requires_adult_access:
        mark_adult(request)
    if post.requires_adult_access and request.user != post.author and not request_shows_nsfw(request):
        return render(request, "discussions/nsfw_gate.html", {"post": post})
    record_post_view(request, post)
    sources = list(post.sources.all())

    if request.method == "POST":
        if not request.user.is_authenticated:
            messages.info(request, _("Log in to join the discussion."))
            return redirect("login")
        if post.locked:
            messages.info(request, _("This discussion is locked."))
            return redirect(post.get_absolute_url())
        if publishing_blocked(request.user):
            messages.info(
                request, _("Confirm your email address before publishing on Anbloq.")
            )
            return redirect("verify_email_notice")

        form = CommentForm(request.POST, request.FILES, user=request.user, post=post)
        if form.is_valid():
            quoted_text = form.cleaned_data.get("quoted_text", "")
            quoted_comment = None
            quoted_comment_id = form.cleaned_data.get("quoted_comment_id")
            if quoted_comment_id:
                quoted_comment = post.comments.filter(
                    pk=quoted_comment_id,
                    deleted=False,
                ).first()
                if quoted_comment is None:
                    form.add_error(None, _("The quoted comment is no longer available."))

            quote_source = quoted_comment.content if quoted_comment else post.content
            normalized_quote = " ".join(quoted_text.split())
            normalized_source = " ".join(quote_source.split())
            if quoted_text and normalized_quote not in normalized_source:
                form.add_error(
                    None,
                    _("The quote changed. Select the passage again before publishing."),
                )

            if not form.errors:
                comment = form.save(commit=False)
                comment.post = post
                comment.author = request.user
                comment.quoted_comment = quoted_comment
                comment.quoted_text = quoted_text
                comment.parent_comment = form.parent_comment
                with transaction.atomic():
                    comment.save()
                    form.save_images(comment)
                messages.success(request, _("Your comment was added."))
                return redirect(f"{post.get_absolute_url()}?comment={comment.pk}#comment-{comment.pk}")
    else:
        reply_id = request.GET.get("reply_to", "")
        parent = (
            post.comments.filter(pk=reply_id, deleted=False).first()
            if reply_id.isdecimal() and len(reply_id) <= 20 else None
        )
        form = CommentForm(user=request.user, post=post, initial={"parent_comment_id": parent.pk if parent else ""})
        form.parent_comment = parent

    page = comment_page(post, request.GET, request.user)
    context = {
        "post": post,
        "sources": sources,
        "comments": page,
        "comment_page": page,
        "reply_to": getattr(form, "parent_comment", None),
        "comment_form": form,
        "thread_history": thread_history(post),
        "is_saved": request.user.is_authenticated
        and SavedPost.objects.filter(user=request.user, post=post).exists(),
        "user_post_vote": post_vote_for_user(post, request.user),
        "related_threads": related_threads(post, request),
        "poll_view": poll_view(post, request.user),
    }
    return render(request, "discussions/post_detail.html", context)


@require_POST
@login_required
def delete_comment(request, pk):
    with transaction.atomic():
        comment = get_object_or_404(Comment.objects.select_for_update().select_related("post"), pk=pk)
        if comment.author_id != request.user.pk:
            raise PermissionDenied
        if not comment.deleted:
            comment.deleted = True
            comment.content = ""
            comment.quoted_text = ""
            comment.quoted_comment = None
            comment.removed_reason = ""
            comment.save(update_fields=["deleted", "content", "quoted_text", "quoted_comment", "removed_reason", "updated_at"])
    messages.success(request, _("Your comment was deleted. Replies remain visible."))
    return redirect(f"{comment.post.get_absolute_url()}?comment={comment.pk}#comment-{comment.pk}")


@login_required
@verified_email_required
def create_post(request):
    forum = None
    if forum_slug := request.GET.get("forum", "")[:100]:
        forum = Category.objects.select_related("knowledge_forum").filter(
            slug=forum_slug, parent__isnull=True, is_active=True
        ).first()
    initial = {"category": forum} if forum else {}
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES, user=request.user, initial=initial)
        if form.is_valid():
            with transaction.atomic():
                post = form.save(author=request.user)
            messages.success(request, _("Your blog is live."))
            return redirect(post.get_absolute_url())
    else:
        form = PostForm(user=request.user, initial=initial)

    return render(
        request,
        "discussions/post_form.html",
        {
            "form": form,
            "form_eyebrow": _("Create"),
            "form_title": _("New blog"),
            "form_intro": form.knowledge_category.localized_name if form.knowledge_category else _(
                "Choose a forum, label the blog type, and give readers enough context to respond with structure."
            ),
            "submit_label": _("Publish blog"),
        },
    )


@login_required
def edit_post(request, slug):
    post = get_object_or_404(Post, slug=slug, deleted=False)
    if post.author != request.user:
        if not can_manage_posts(request.user):
            raise PermissionDenied
        from moderation.views import moderate_post
        return moderate_post(request, post.pk)

    if request.method == "POST":
        form = PostForm(request.POST, request.FILES, instance=post, user=request.user)
        if form.is_valid():
            with transaction.atomic():
                post = form.save()
            messages.success(request, _("Blog updated."))
            return redirect(post.get_absolute_url())
    else:
        form = PostForm(instance=post, user=request.user)

    return render(
        request,
        "discussions/post_form.html",
        {
            "form": form,
            "form_eyebrow": _("Edit"),
            "form_title": _("Edit blog"),
            "form_intro": _(
                "Update the title, forum, tags, or body while preserving the discussion history."
            ),
            "submit_label": _("Save changes"),
        },
    )


@require_POST
@login_required
def delete_post(request, slug):
    post = get_object_or_404(Post, slug=slug, deleted=False)
    is_manager = can_manage_posts(request.user)
    if post.author != request.user and not is_manager:
        raise PermissionDenied

    with transaction.atomic():
        post.deleted = True
        post.save(update_fields=["deleted", "updated_at"])
        if is_manager:
            log_post_action(request.user, post, "Deleted post")
    messages.success(request, _("Blog deleted. A placeholder remains in the archive."))
    if is_manager:
        return redirect("manage_posts")
    return redirect("home")


def post_pdf(request, slug):
    post = get_object_or_404(post_queryset(), slug=slug)
    if request.user != post.author and post_category_hidden(post, request):
        return redirect(post.get_absolute_url())
    if post.requires_adult_access and request.user != post.author and not request_shows_nsfw(request):
        return redirect(post.get_absolute_url())
    pdf = build_post_pdf(
        post,
        absolute_url(request, post.get_absolute_url()),
    )
    filename = f"{post.slug}.pdf"
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    if post.requires_adult_access:
        response["Cache-Control"] = "private, no-store"
    return response


@login_required
@verified_email_required
def create_trace(request):
    category = Category.objects.general_forums().filter(parent__isnull=True, is_active=True).first()
    if category is None:
        messages.error(request, _("A forum must exist before you can publish a story."))
        return redirect("home")

    now = timezone.localtime()
    initial = {
        "title": f"Story · {request.user.username} · {now:%Y-%m-%d %H:%M}",
        "category": category,
        "subcategory": "",
        "content": "",
        "library_sources": [],
        "sources_text": "",
        "tags_text": "",
    }
    if request.method == "POST":
        trace_data = request.POST.copy()
        for key, value in initial.items():
            trace_data[key] = value.pk if key == "category" else value
        form = TraceForm(trace_data, request.FILES, user=request.user)
        if form.is_valid():
            with transaction.atomic():
                post = form.save(author=request.user)
            messages.success(request, _("Your story is live for 24 hours."))
            return redirect(f"{reverse('home')}?trace={post.pk}")
    else:
        form = TraceForm(initial=initial, user=request.user)

    return render(
        request,
        "discussions/trace_form.html",
        {"form": form},
    )


@require_POST
@login_required
def mark_trace_seen(request, pk):
    trace = get_object_or_404(
        Post,
        pk=pk,
        post_type=Post.PostType.TRACE,
        deleted=False,
        created_at__gte=timezone.now() - timedelta(hours=24),
    )
    if trace.author_id != request.user.pk:
        TraceView.objects.update_or_create(trace=trace, viewer=request.user)
    return JsonResponse({"seen": True})


@require_POST
@login_required
def delete_trace(request, pk):
    trace = get_object_or_404(
        Post,
        pk=pk,
        post_type=Post.PostType.TRACE,
        deleted=False,
    )
    if trace.author_id != request.user.pk and not can_manage_posts(request.user):
        raise PermissionDenied
    with transaction.atomic():
        trace.deleted = True
        trace.save(update_fields=["deleted", "updated_at"])
        if can_manage_posts(request.user):
            log_post_action(request.user, trace, "Deleted story")
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"deleted": True, "trace_id": trace.pk})
    messages.success(request, _("Story deleted."))
    return redirect("home")


def post_vote_for_user(post, user):
    if not user.is_authenticated:
        return ""
    if post.upvotes.filter(pk=user.pk).exists():
        return "upvote"
    if post.downvotes.filter(pk=user.pk).exists():
        return "downvote"
    return ""


def toggle_vote(target, user, vote_type):
    vote_field = target.upvotes if vote_type == "upvote" else target.downvotes
    opposite_field = target.downvotes if vote_type == "upvote" else target.upvotes
    if vote_field.filter(pk=user.pk).exists():
        vote_field.remove(user)
        return ""
    opposite_field.remove(user)
    vote_field.add(user)
    return vote_type


@require_POST
@login_required
def toggle_comment_vote(request, pk):
    vote_type = request.POST.get("vote")
    if vote_type not in {"upvote", "downvote"}:
        return HttpResponseBadRequest()

    with transaction.atomic():
        comment = get_object_or_404(
            Comment.objects.select_related("post").select_for_update(of=("self",)),
            pk=pk, deleted=False, post__deleted=False,
        )
        post = comment.post
        if request.user.pk != post.author_id and (
            post_category_hidden(post, request)
            or (post.requires_adult_access and not request_shows_nsfw(request))
        ):
            raise Http404
        vote = toggle_vote(comment, request.user, vote_type)
        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({
                "vote": vote,
                "upvotes": comment.upvotes.count(),
                "downvotes": comment.downvotes.count(),
            })
    return redirect(f"{post.get_absolute_url()}?comment={comment.pk}#comment-{comment.pk}")


@require_POST
@login_required
def toggle_post_vote(request, slug, vote_type):
    post = get_object_or_404(Post, slug=slug, deleted=False)
    toggle_vote(post, request.user, vote_type)

    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse(
            {
                "vote": post_vote_for_user(post, request.user),
                "upvotes": post.upvotes.count(),
                "downvotes": post.downvotes.count(),
            }
        )
    return redirect(safe_post_redirect(request, post.get_absolute_url()))


@require_POST
@login_required
def toggle_save(request, slug):
    post = get_object_or_404(Post, slug=slug, deleted=False)
    saved, created = SavedPost.objects.get_or_create(user=request.user, post=post)
    if not created:
        saved.delete()

    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"saved": created})
    return redirect(safe_post_redirect(request, post.get_absolute_url()))


SHARE_IMAGE_CACHE_SECONDS = 60 * 60 * 24


def post_share_image(request, slug):
    """Link-preview image with title, forum, and activity; never for NSFW blogs."""
    post = get_object_or_404(post_queryset(), slug=slug)
    if post.requires_adult_access:
        raise Http404
    cache_key = ":".join(
        [
            "share-image-v1",
            str(post.pk),
            str(int(post.updated_at.timestamp())),
            str(post.comment_count),
            str(post.poll.votes.count() if hasattr(post, "poll") else 0),
            get_language() or "",
        ]
    )
    image = cache.get(cache_key)
    if image is None:
        image = render_share_image(post)
        cache.set(cache_key, image, SHARE_IMAGE_CACHE_SECONDS)
    response = HttpResponse(image, content_type="image/png")
    response["Cache-Control"] = "no-cache"
    return response


@login_required
@require_POST
def vote_in_poll(request, slug):
    post = get_object_or_404(Post, slug=slug, deleted=False)
    poll = getattr(post, "poll", None)
    if poll is None:
        raise Http404
    poll_url = f"{post.get_absolute_url()}#poll"
    if post.locked or not poll.is_open:
        messages.info(request, _("This poll is closed."))
        return redirect(poll_url)
    option_id = request.POST.get("option", "")
    if not option_id.isdigit():
        messages.error(request, _("Choose an option to vote."))
        return redirect(poll_url)
    option = get_object_or_404(PollOption, pk=option_id, poll=poll)
    PollVote.objects.update_or_create(poll=poll, voter=request.user, defaults={"option": option})
    messages.success(request, _("Your vote was saved."))
    return redirect(poll_url)
