"""Submitted revisions are frozen; approval alone changes the public article."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from accounts.roles import can_manage_posts
from discussions.models.common import unique_slug

from .content import clean_article_html, page_content_html
from .models import Page, PageRevision

ARTICLE_FIELDS = (
    "title",
    "topic",
    "summary",
    "content_html",
    "language",
    "edit_summary",
)


class RevisionConflict(ValidationError):
    pass


def can_edit_page(user, page):
    if not user.is_authenticated or not user.is_active:
        return False
    if page.wikipedia_title:
        return Page.objects.public().filter(pk=page.pk).exists()
    return page.author_id == user.pk


def edit_token(page, latest):
    return latest.token if latest else f"page:{page.pk}:{page.updated_at.isoformat()}"


def published_article_data(page):
    return {
        "title": page.title,
        "topic": page.topic,
        "summary": page.summary,
        "content_html": page_content_html(page),
        "language": page.article_language or page.wikipedia_language or "en",
        "edit_summary": "",
    }


def _preserve_wikipedia_import(page):
    if page.wikipedia_title and not page.revisions.exists():
        # The original was already public; record it separately from moderator
        # approvals and leave the public page itself untouched while editing.
        PageRevision.objects.create(
            page=page,
            number=1,
            status=PageRevision.Status.IMPORTED,
            base_updated_at=page.updated_at,
            **published_article_data(page),
        )


@transaction.atomic
def save_revision(user, page_id, data, *, submit=False):
    if page_id:
        page = Page.objects.select_for_update().get(pk=page_id)
        if not can_edit_page(user, page):
            raise PermissionDenied
        latest = page.revisions.filter(author=user).first()
        if data.get("revision_token") != edit_token(page, latest):
            raise RevisionConflict(
                _(
                    "This draft changed in another tab. Reload before saving again; your text has not been overwritten."
                )
            )
        if latest and latest.status == PageRevision.Status.PENDING:
            raise RevisionConflict(
                _("Withdraw the submitted revision before editing it.")
            )
        _preserve_wikipedia_import(page)
    else:
        page = Page.objects.create(title=data["title"], author=user, published=False)
        latest = None
    if latest and latest.status == PageRevision.Status.DRAFT:
        revision = latest
        revision.version += 1
    else:
        previous = page.revisions.first()
        revision = PageRevision(
            page=page,
            author=user,
            number=previous.number + 1 if previous else 1,
            base_updated_at=page.updated_at,
        )
    for name in ARTICLE_FIELDS:
        setattr(revision, name, data[name])
    revision.content_html = clean_article_html(revision.content_html)
    if submit:
        revision.status = PageRevision.Status.PENDING
        revision.submitted_at = timezone.now()
    revision.save()
    return revision


@transaction.atomic
def withdraw_revision(user, page_id):
    page = Page.objects.select_for_update().get(pk=page_id)
    revision = page.revisions.filter(author=user).first()
    if not revision:
        raise PermissionDenied
    if revision and revision.status == PageRevision.Status.PENDING:
        revision.status = PageRevision.Status.WITHDRAWN
        revision.save(update_fields=["status", "updated_at"])


@transaction.atomic
def review_revision(user, revision_id, decision, note):
    if not can_manage_posts(user):
        raise PermissionDenied
    page_id = PageRevision.objects.values_list("page_id", flat=True).get(pk=revision_id)
    page = Page.objects.select_for_update().get(pk=page_id)
    revision = PageRevision.objects.select_for_update().get(pk=revision_id)
    if revision.author_id == user.pk:
        raise PermissionDenied(_("Another moderator must review your own article."))
    if revision.status != PageRevision.Status.PENDING:
        raise RevisionConflict(
            _("This revision has already been reviewed or withdrawn.")
        )
    if decision not in {"approve", "return"}:
        raise ValidationError(_("Choose a review decision."))
    if decision == "return" and not note.strip():
        raise ValidationError(
            _("Explain what needs to change before this article can be approved.")
        )
    if (
        decision == "approve"
        and revision.base_updated_at
        and revision.base_updated_at != page.updated_at
    ):
        raise RevisionConflict(
            _(
                "The published article changed after this draft was started. Request changes so the author can update the submission."
            )
        )
    revision.status = (
        PageRevision.Status.APPROVED
        if decision == "approve"
        else PageRevision.Status.CHANGES_REQUESTED
    )
    revision.reviewer = user
    revision.review_note = note
    revision.reviewed_at = timezone.now()
    revision.save(
        update_fields=["status", "reviewer", "review_note", "reviewed_at", "updated_at"]
    )
    if decision == "approve":
        if not page.published and not page.title:
            page.slug = unique_slug(page, revision.title)
        page.title = revision.title
        page.topic = revision.topic
        page.summary = revision.summary
        page.content_html = clean_article_html(revision.content_html)
        page.article_language = revision.language
        page.published_revision = revision
        page.published = True
        page.save(
            update_fields=[
                "title",
                "slug",
                "topic",
                "summary",
                "content_html",
                "article_language",
                "published_revision",
                "published",
                "updated_at",
            ]
        )
    return revision
