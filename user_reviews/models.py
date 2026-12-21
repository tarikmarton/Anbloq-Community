from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _


class UserReview(models.Model):
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="written_user_reviews",
        verbose_name=_("reviewer"),
    )
    title = models.CharField(_("title"), max_length=140)
    body = models.TextField(_("review"), max_length=5000)
    edited = models.BooleanField(_("edited"), default=False)
    deleted = models.BooleanField(_("deleted"), default=False)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("user review")
        verbose_name_plural = _("user reviews")
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["reviewer"],
                condition=models.Q(deleted=False),
                name="unique_active_site_review_per_user",
            ),
        ]
        indexes = [
            models.Index(fields=["deleted", "-created_at"], name="review_state_date"),
        ]

    def __str__(self):
        return f"{self.reviewer}: {self.title}"

    def get_absolute_url(self):
        return reverse("user_reviews:index") + f"#review-{self.pk}"

    @property
    def viewer_vote(self):
        votes = getattr(self, "viewer_votes", ())
        return votes[0].value if votes else 0


class ReviewVote(models.Model):
    class Value(models.IntegerChoices):
        DOWN = -1, _("Downvote")
        UP = 1, _("Upvote")

    review = models.ForeignKey(
        UserReview,
        on_delete=models.CASCADE,
        related_name="votes",
        verbose_name=_("user review"),
    )
    voter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="user_review_votes",
        verbose_name=_("voter"),
    )
    value = models.SmallIntegerField(_("vote"), choices=Value.choices)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("review vote")
        verbose_name_plural = _("review votes")
        constraints = [
            models.UniqueConstraint(
                fields=["review", "voter"],
                name="unique_vote_per_user_review",
            ),
            models.CheckConstraint(
                condition=models.Q(value__in=(-1, 1)),
                name="valid_user_review_vote",
            ),
        ]

    def __str__(self):
        return f"{self.voter} voted {self.value} on review {self.review_id}"

    def clean(self):
        super().clean()
        if (
            self.review_id
            and self.voter_id
            and self.review.reviewer_id == self.voter_id
        ):
            raise ValidationError(
                {"voter": _("You cannot vote on your own review.")}
            )
