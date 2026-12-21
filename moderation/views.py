from datetime import date

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import get_language
from django.utils.translation import gettext as _

from anbloq.ratelimit import request_is_limited, too_many_requests
from accounts.roles import can_manage_posts

from discussions.models import (
    Comment,
    Post,
)
from discussions.views.common import (
    archive_presets,
    request_shows_nsfw,
)

from .forms import (
    BanUserForm,
    ModeratePostForm,
    ReportForm,
)
from .models import Report, SafetyStatus, SitePolicy
from .notices import send_report_receipt
from .post_actions import log_post_action
from .provider import provider_context

# Last substantive change to the texts in templates/moderation/<key>/body_<language>.html.
LEGAL_DOCUMENT_UPDATED = {
    "imprint": date(2026, 12, 21),
    "privacy": date(2026, 12, 21),
    "terms": date(2026, 12, 21),
}


@login_required
def manage_posts(request):
    if not can_manage_posts(request.user):
        raise PermissionDenied
    posts = Post.objects.select_related("author", "author__profile", "category", "subcategory")
    query = request.GET.get("q", "").strip()[:180]
    if query:
        posts = posts.filter(Q(title__icontains=query) | Q(author__username__icontains=query))
    state = request.GET.get("state", "active")
    if state == "removed":
        posts = posts.filter(deleted=True)
    elif state == "locked":
        posts = posts.filter(deleted=False, locked=True)
    else:
        state = "active"
        posts = posts.filter(deleted=False)
    page = Paginator(posts.order_by("-created_at", "-pk"), 30).get_page(request.GET.get("page"))
    return render(request, "moderation/manage_posts.html", {"posts": page, "query": query, "state": state})


@login_required
def moderate_post(request, pk):
    if not can_manage_posts(request.user):
        raise PermissionDenied
    post = get_object_or_404(Post.objects.select_related("author", "category"), pk=pk, deleted=False)
    form = ModeratePostForm(request.POST or None, instance=post)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            post = form.save(commit=False)
            if set(form.changed_data) & {"title", "content", "category", "subcategory"}:
                post.edited = True
            post.save()
            for image in form.cleaned_data["remove_images"]:
                image.delete()
            log_post_action(request.user, post, "Updated post: " + ", ".join(form.changed_data))
        messages.success(request, _("Post moderation saved."))
        return redirect("manage_posts")
    return render(request, "moderation/moderate_post.html", {"post": post, "form": form})


def legal_documents_page(request):
    language = (get_language() or "en").split("-")[0]
    if language not in {"de", "en"}:
        language = "i18n"
    documents = [
        {
            "key": key,
            "title": title,
            "body_template": f"moderation/{key}/body_{language}.html",
            "updated": LEGAL_DOCUMENT_UPDATED[key],
        }
        for key, title in (("terms", _("Terms of use")), ("privacy", _("Privacy policy")))
    ]
    return render(request, "moderation/legal_documents.html", {
        **provider_context(),
        "policy_key": "legal",
        "documents": documents,
    })


def privacy_page(request):
    return redirect(reverse("legal", query=request.GET or None, fragment="privacy"), permanent=True)


def terms_page(request):
    return redirect(reverse("legal", query=request.GET or None), permanent=True)


def legal_page(request, key="imprint"):
    defaults = {
        SitePolicy.PolicyKey.IMPRINT: {
            "title": _("Imprint"),
            "body": "",
        },
    }
    policy = SitePolicy.objects.filter(key=key, published=True).first()
    fallback = defaults[SitePolicy.PolicyKey.IMPRINT]
    context = {
        **provider_context(),
        "policy_key": key,
        "policy_title": policy.title if policy else fallback["title"],
        "policy_body": policy.body if policy else fallback["body"],
        "policy_updated_at": policy.updated_at if policy else LEGAL_DOCUMENT_UPDATED[key],
        "uses_default_imprint": (
            key == SitePolicy.PolicyKey.IMPRINT and policy is None
        ),
    }
    return render(request, "moderation/legal_page.html", context)


def about_page(request):
    return render(request, "moderation/about.html")


@staff_member_required
def moderate_user(request, username):
    target_user = get_object_or_404(
        User.objects.select_related("profile"), username=username
    )
    safety_status, was_created = SafetyStatus.objects.get_or_create(user=target_user)

    if request.method == "POST":
        form = BanUserForm(request.POST, instance=safety_status)
        if form.is_valid():
            status = form.save(commit=False)
            if status.is_banned and not status.banned_at:
                status.banned_at = timezone.now()
            if status.is_banned:
                status.banned_by = request.user
            else:
                status.banned_at = None
                status.banned_by = None
                status.ban_reason = ""
                status.ban_note = ""
                status.banned_until = None
            status.save()
            messages.success(request, _("User safety status updated."))
            return redirect("moderate_user", username=target_user.username)
    else:
        form = BanUserForm(instance=safety_status)

    return render(
        request,
        "moderation/moderate_user.html",
        {
            "target_user": target_user,
            "safety_status": safety_status,
            "form": form,
        },
    )


def user_graveyard(request):
    inactive_users = User.objects.filter(is_active=False).order_by("date_joined")[:50]
    context = {
        "inactive_users": inactive_users,
        "inactive_count": User.objects.filter(is_active=False).count(),
        "archive_presets": archive_presets(),
    }
    return render(request, "moderation/user_graveyard.html", context)


def report_post(request, slug):
    post = get_object_or_404(
        Post.objects.select_related("author", "author__profile"),
        slug=slug,
        deleted=False,
    )
    if request.user.is_authenticated and post.author_id == request.user.id:
        raise PermissionDenied
    return handle_report(request, target_type=Report.TargetType.POST, post=post)


def report_comment(request, pk):
    comment = get_object_or_404(
        Comment.objects.select_related(
            "post",
            "author",
            "author__profile__badge_preference",
            "author__billing_customer__subscription",
        ),
        pk=pk,
        deleted=False,
        post__deleted=False,
    )
    return handle_report(
        request, target_type=Report.TargetType.COMMENT, comment=comment
    )


def handle_report(request, target_type, post=None, comment=None):
    target_post = post or comment.post

    if request.method == "POST":
        extra = f"user:{request.user.pk}" if request.user.is_authenticated else ""
        if request_is_limited(request, "report", extra=extra):
            return too_many_requests(request, "report")
        form = ReportForm(request.POST, user=request.user)
        if form.is_valid():
            report = form.save(commit=False)
            if request.user.is_authenticated:
                report.reporter = request.user
            report.target_type = target_type
            report.post = post
            report.comment = comment
            report.save()
            send_report_receipt(report)
            messages.success(request, _("Report submitted for review."))
            return redirect(target_post.get_absolute_url())
    else:
        form = ReportForm(user=request.user)

    context = {
        "form": form,
        "target_type": target_type,
        "post": post,
        "comment": comment,
        "target_post": target_post,
        "hide_preview": target_post.is_nsfw and not request_shows_nsfw(request),
    }
    return render(request, "moderation/report_form.html", context)
