from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, F, IntegerField, Prefetch, Q, Value
from django.db.models.functions import Coalesce
from django.core.paginator import Paginator
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST

from accounts.verification import verified_email_required

from .forms import UserReviewForm
from .models import ReviewVote, UserReview


SORT_CHOICES = (
    ("newest", _("Newest first")),
    ("oldest", _("Oldest first")),
    ("upvoted", _("Highest score")),
    ("controversial", _("Most controversial")),
)


def _review_queryset(user):
    queryset = (
        UserReview.objects.select_related(
            "reviewer",
            "reviewer__profile__badge_preference",
            "reviewer__billing_customer__subscription",
        )
        .annotate(
            upvote_count=Count(
                "votes",
                filter=Q(votes__value=ReviewVote.Value.UP),
            ),
            downvote_count=Count(
                "votes",
                filter=Q(votes__value=ReviewVote.Value.DOWN),
            ),
        )
        .annotate(
            score=Coalesce(
                F("upvote_count") - F("downvote_count"),
                Value(0),
                output_field=IntegerField(),
            ),
            vote_count=Coalesce(
                F("upvote_count") + F("downvote_count"),
                Value(0),
                output_field=IntegerField(),
            ),
        )
    )
    if user.is_authenticated:
        queryset = queryset.prefetch_related(
            Prefetch(
                "votes",
                queryset=ReviewVote.objects.filter(voter=user),
                to_attr="viewer_votes",
            )
        )
    return queryset


def _ordered_reviews(queryset, sort):
    ordering = {
        "oldest": ("created_at", "pk"),
        "upvoted": ("-score", "-upvote_count", "-created_at"),
        "controversial": ("-vote_count", "score", "-created_at"),
    }
    return queryset.order_by(*ordering.get(sort, ("-created_at", "-pk")))


def review_index(request):
    query = request.GET.get("q", "").strip()
    sort = request.GET.get("sort", "newest")
    if sort not in {value for value, _label in SORT_CHOICES}:
        sort = "newest"

    reviews = _review_queryset(request.user)
    if query:
        reviews = reviews.filter(
            Q(reviewer__username__icontains=query)
            | Q(reviewer__profile__display_name__icontains=query)
            | (
                Q(deleted=False)
                & (Q(title__icontains=query) | Q(body__icontains=query))
            )
        )

    page_obj = Paginator(_ordered_reviews(reviews, sort), 20).get_page(
        request.GET.get("page")
    )
    own_review = None
    if request.user.is_authenticated:
        own_review = UserReview.objects.filter(
            reviewer=request.user,
            deleted=False,
        ).first()
    return render(
        request,
        "user_reviews/index.html",
        {
            "page_obj": page_obj,
            "query": query,
            "selected_sort": sort,
            "sort_choices": SORT_CHOICES,
            "own_review": own_review,
        },
    )


@login_required
@verified_email_required
def create_review(request):
    existing_review = UserReview.objects.filter(
        reviewer=request.user,
        deleted=False,
    ).first()
    if existing_review:
        messages.info(
            request,
            _("You already reviewed Anbloq. Edit your existing review instead."),
        )
        return redirect("user_reviews:edit", pk=existing_review.pk)

    if request.method == "POST":
        form = UserReviewForm(request.POST, reviewer=request.user)
        if form.is_valid():
            review = form.save()
            messages.success(request, _("Your review of Anbloq is now public."))
            return redirect(review.get_absolute_url())
    else:
        form = UserReviewForm(reviewer=request.user)

    return render(
        request,
        "user_reviews/form.html",
        {
            "form": form,
            "form_title": _("New review"),
            "form_intro": _(
                "Record your experience with the platform. Your review remains part of Anbloq's public history."
            ),
            "submit_label": _("Publish review"),
        },
    )


@login_required
def edit_review(request, pk):
    review = get_object_or_404(UserReview, pk=pk, deleted=False)
    if review.reviewer_id != request.user.pk:
        raise PermissionDenied

    if request.method == "POST":
        form = UserReviewForm(
            request.POST,
            instance=review,
            reviewer=request.user,
        )
        if form.is_valid():
            review = form.save()
            messages.success(request, _("User review updated."))
            return redirect(review.get_absolute_url())
    else:
        form = UserReviewForm(instance=review, reviewer=request.user)

    return render(
        request,
        "user_reviews/form.html",
        {
            "form": form,
            "form_title": _("Edit your review"),
            "form_intro": _(
                "Update your assessment while preserving its original publication date and visible edit state."
            ),
            "submit_label": _("Save changes"),
        },
    )


@require_POST
@login_required
def delete_review(request, pk):
    review = get_object_or_404(UserReview, pk=pk, deleted=False)
    if review.reviewer_id != request.user.pk:
        raise PermissionDenied
    review.deleted = True
    review.edited = True
    review.save(update_fields=["deleted", "edited", "updated_at"])
    messages.success(
        request,
        _("Review deleted. A placeholder remains in the public record."),
    )
    return redirect("user_reviews:index")


def _safe_redirect(request, fallback):
    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return fallback


@require_POST
@login_required
def toggle_vote(request, pk, value):
    review = get_object_or_404(UserReview, pk=pk, deleted=False)
    fallback = review.get_absolute_url()
    if review.reviewer_id == request.user.pk:
        messages.info(request, _("You cannot vote on your own review."))
        return redirect(_safe_redirect(request, fallback))

    with transaction.atomic():
        existing = ReviewVote.objects.select_for_update().filter(
            review=review,
            voter=request.user,
        ).first()
        if existing and existing.value == value:
            existing.delete()
        elif existing:
            existing.value = value
            existing.save(update_fields=["value", "updated_at"])
        else:
            ReviewVote.objects.create(
                review=review,
                voter=request.user,
                value=value,
            )

    return redirect(_safe_redirect(request, fallback))
