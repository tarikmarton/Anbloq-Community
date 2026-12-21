import difflib

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Prefetch, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from accounts.roles import can_manage_posts
from anbloq.ratelimit import consume_rate_limit

from .content import article_document, page_content_html
from .forms import ArticleForm, ReviewForm
from .models import Page, PageRevision
from .workflow import (
    ARTICLE_FIELDS,
    RevisionConflict,
    can_edit_page,
    edit_token,
    published_article_data,
    review_revision,
    save_revision,
    withdraw_revision,
)


def _document_context(revision):
    return {"revision": revision, "document": article_document(revision.content_html)}


def _review_snapshot(article):
    language = getattr(article, "language", getattr(article, "article_language", ""))
    return "\n".join(
        [
            f"{_('Title')}: {article.title}",
            f"{_('Topic')}: {article.topic}",
            f"{_('Language')}: {language}",
            article.summary,
            (
                page_content_html(article)
                if isinstance(article, Page)
                else article.content_html
            ).replace("><", ">\n<"),
        ]
    ).splitlines()


@login_required
@never_cache
def my_articles(request):
    pages = Paginator(
        Page.objects.filter(Q(author=request.user) | Q(revisions__author=request.user))
        .distinct()
        .prefetch_related(
            Prefetch(
                "revisions", queryset=PageRevision.objects.filter(author=request.user)
            )
        )
        .order_by("-created_at"),
        20,
    ).get_page(request.GET.get("page"))
    items = [
        {"article": page, "revision": next(iter(page.revisions.all()), None)}
        for page in pages
    ]
    return render(
        request, "knowledge/my_articles.html", {"items": items, "pagination": pages}
    )


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def edit_article(request, pk=None):
    page = get_object_or_404(Page, pk=pk) if pk else None
    if page and not can_edit_page(request.user, page):
        raise Http404
    latest = page.revisions.filter(author=request.user).first() if page else None
    if latest and latest.status == PageRevision.Status.PENDING:
        if request.method == "POST":
            return JsonResponse(
                {"error": _("Withdraw the submitted revision before editing it.")},
                status=409,
            )
        return redirect("article_revision", pk=latest.pk)
    submitting = request.POST.get("action") == "submit"
    initial = (
        {name: getattr(latest, name) for name in ARTICLE_FIELDS}
        if latest and latest.status != PageRevision.Status.APPROVED
        else published_article_data(page)
        if page
        else {
            "language": translation.get_language().split("-")[0],
        }
    )
    initial["revision_token"] = edit_token(page, latest) if page else ""
    form = ArticleForm(
        request.POST if request.method == "POST" else None,
        initial=initial,
        submitting=submitting,
    )
    if page and page.wikipedia_title:
        form.fields["language"].disabled = True
    status = 200
    json_request = request.headers.get("Accept") == "application/json"
    if request.method == "POST" and form.is_valid():
        # Autosaving existing drafts is inexpensive; creating articles and submitting
        # them have separate limits so a typing session cannot exhaust publication limits.
        if (not page or submitting) and consume_rate_limit(
            f"knowledge-submit:{request.user.pk}", 20, 3600
        ):
            form.add_error(
                None, _("Too many article submissions. Please try again later.")
            )
            status = 429
        else:
            try:
                revision = save_revision(
                    request.user,
                    page.pk if page else None,
                    form.cleaned_data,
                    submit=submitting,
                )
            except RevisionConflict as exc:
                form.add_error(None, exc)
                status = 409
            else:
                if json_request:
                    return JsonResponse(
                        {
                            "revision_token": revision.token,
                            "edit_url": reverse(
                                "edit_article", args=[revision.page_id]
                            ),
                            "preview_url": reverse(
                                "article_revision", args=[revision.pk]
                            ),
                            "message": _("Draft saved."),
                        }
                    )
                if submitting:
                    messages.success(request, _("Article submitted for moderator review."))
                    return redirect("article_revision", pk=revision.pk)
                return redirect("edit_article", pk=revision.page_id)
    if request.method == "POST" and json_request:
        return JsonResponse(
            {"errors": form.errors.get_json_data()},
            status=status if status != 200 else 400,
        )
    return render(
        request,
        "knowledge/article_form.html",
        {
            "form": form,
            "article": page,
            "latest": latest,
        },
        status=status,
    )


@login_required
@never_cache
def article_revision(request, pk):
    revision = get_object_or_404(
        PageRevision.objects.select_related("page", "author", "reviewer"), pk=pk
    )
    if revision.author_id != request.user.pk and not can_manage_posts(request.user):
        raise PermissionDenied
    context = _document_context(revision)
    context["is_owner"] = revision.author_id == request.user.pk
    context["can_review"] = (
        can_manage_posts(request.user) and revision.author_id != request.user.pk
    )
    return render(request, "knowledge/article_revision.html", context)


@login_required
@never_cache
@require_POST
def withdraw_article(request, pk):
    page = get_object_or_404(
        Page.objects.filter(revisions__author=request.user).distinct(), pk=pk
    )
    withdraw_revision(request.user, page.pk)
    messages.success(
        request, _("Submission withdrawn. You can edit your article again.")
    )
    return redirect("edit_article", pk=page.pk)


@login_required
@never_cache
def review_articles(request):
    if not can_manage_posts(request.user):
        raise PermissionDenied
    revisions = Paginator(
        PageRevision.objects.filter(status=PageRevision.Status.PENDING)
        .select_related("author", "page")
        .order_by("submitted_at", "pk"),
        25,
    ).get_page(request.GET.get("page"))
    return render(request, "knowledge/review_articles.html", {"revisions": revisions})


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def review_article(request, pk):
    if not can_manage_posts(request.user):
        raise PermissionDenied
    revision = get_object_or_404(
        PageRevision.objects.select_related("page", "author", "reviewer"), pk=pk
    )
    form = ReviewForm(request.POST if request.method == "POST" else None)
    status = 200
    if request.method == "POST" and form.is_valid():
        try:
            review_revision(
                request.user,
                revision.pk,
                form.cleaned_data["decision"],
                form.cleaned_data["note"],
            )
        except RevisionConflict as exc:
            form.add_error(None, exc)
            status = 409
        else:
            messages.success(
                request,
                _("Article approved and published.")
                if form.cleaned_data["decision"] == "approve"
                else _("Article returned to the author with your review note."),
            )
            return redirect("review_articles")
    context = _document_context(revision)
    context.update(
        {
            "form": form,
            "can_decide": revision.status == PageRevision.Status.PENDING
            and revision.author_id != request.user.pk,
            "changes": "\n".join(
                difflib.unified_diff(
                    _review_snapshot(revision.page),
                    _review_snapshot(revision),
                    fromfile=str(_("Published version")),
                    tofile=str(_("Submitted version")),
                    lineterm="",
                )
            )
            if revision.page.published
            else "",
        }
    )
    return render(request, "knowledge/review_article.html", context, status=status)


@login_required
@never_cache
@require_POST
def preview_article(request):
    form = ArticleForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors.get_json_data()}, status=400)
    document = article_document(form.cleaned_data["content_html"])
    html = render_to_string("knowledge/_article_body.html", {"document": document})
    return JsonResponse({"html": html})


def article_history(request, slug):
    page = get_object_or_404(Page.objects.public(), slug=slug)
    revisions = page.revisions.filter(
        status__in=[PageRevision.Status.APPROVED, PageRevision.Status.IMPORTED]
    ).select_related("author", "reviewer")
    selected = None
    if "revision" in request.GET:
        try:
            number = int(request.GET["revision"])
        except ValueError as exc:
            raise Http404 from exc
        selected = get_object_or_404(revisions, number=number)
    return render(
        request,
        "knowledge/article_history.html",
        {
            "article": page,
            "revisions": revisions,
            "selected": selected,
            "document": article_document(selected.content_html) if selected else None,
            "original_document": article_document(page_content_html(page))
            if page.wikipedia_title and not revisions.exists()
            else None,
        },
    )
