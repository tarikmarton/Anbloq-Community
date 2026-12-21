"""Legacy records retained for archive integrity; prediction features are retired."""

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .content import Post

# Community resolution: at least this many verdicts, and this share agreeing.
MIN_COMMUNITY_VERDICTS = 5
COMMUNITY_AGREEMENT = 0.7


class Prediction(models.Model):
    """A falsifiable claim attached to a blog, resolved after its due date."""

    class Status(models.TextChoices):
        OPEN = "open", _("Open")
        CORRECT = "correct", _("Came true")
        INCORRECT = "incorrect", _("Did not come true")
        VOID = "void", _("Could not be resolved")

    class ResolvedBy(models.TextChoices):
        COMMUNITY = "community", _("Community")
        MODERATOR = "moderator", _("Moderator")

    post = models.OneToOneField(Post, on_delete=models.CASCADE, related_name="prediction", verbose_name=_("blog"))
    claim = models.CharField(_("prediction"), max_length=280)
    resolves_on = models.DateField(_("resolves on"))
    status = models.CharField(_("status"), max_length=12, choices=Status.choices, default=Status.OPEN)
    resolved_at = models.DateTimeField(_("resolved at"), blank=True, null=True)
    resolved_by = models.CharField(_("resolved by"), max_length=12, choices=ResolvedBy.choices, blank=True)
    resolution_note = models.TextField(_("resolution note"), blank=True)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("prediction")
        verbose_name_plural = _("predictions")
        indexes = [models.Index(fields=["status", "resolves_on"], name="prediction_status_due_idx")]

    def __str__(self):
        return self.claim

    @property
    def is_resolved(self):
        return self.status != self.Status.OPEN

    @property
    def is_due(self):
        return not self.is_resolved and self.resolves_on <= timezone.localdate()

    @property
    def phase(self):
        if self.is_resolved:
            return "resolved"
        return "due" if self.is_due else "open"

    def verdict_counts(self):
        counts = {choice: 0 for choice in PredictionVerdict.Verdict.values}
        for verdict in self.verdicts.values_list("verdict", flat=True):
            counts[verdict] += 1
        return counts

    def resolve(self, status, by, note=""):
        self.status = status
        self.resolved_by = by
        self.resolution_note = note
        self.resolved_at = timezone.now()
        self.save(update_fields=["status", "resolved_by", "resolution_note", "resolved_at"])

    def apply_community_verdicts(self):
        """Resolve once enough members agree; unclear verdicts count against a result."""
        if not self.is_due:
            return False
        counts = self.verdict_counts()
        total = sum(counts.values())
        if total < MIN_COMMUNITY_VERDICTS:
            return False
        for verdict, status in (
            (PredictionVerdict.Verdict.CORRECT, self.Status.CORRECT),
            (PredictionVerdict.Verdict.INCORRECT, self.Status.INCORRECT),
        ):
            if counts[verdict] / total >= COMMUNITY_AGREEMENT:
                self.resolve(status, self.ResolvedBy.COMMUNITY)
                return True
        return False


class PredictionVerdict(models.Model):
    class Verdict(models.TextChoices):
        CORRECT = "correct", _("Came true")
        INCORRECT = "incorrect", _("Did not come true")
        UNCLEAR = "unclear", _("Unclear")

    prediction = models.ForeignKey(
        Prediction, on_delete=models.CASCADE, related_name="verdicts", verbose_name=_("prediction")
    )
    voter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="prediction_verdicts",
        verbose_name=_("voter"),
    )
    verdict = models.CharField(_("verdict"), max_length=12, choices=Verdict.choices)
    source_url = models.URLField(_("source"), max_length=500, blank=True)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("prediction verdict")
        verbose_name_plural = _("prediction verdicts")
        constraints = [
            models.UniqueConstraint(fields=["prediction", "voter"], name="one_verdict_per_prediction"),
        ]

    def __str__(self):
        return f"{self.voter_id}: {self.verdict}"


def prediction_record(user):
    """Hit rate over a member's resolved predictions (void ones do not count)."""
    predictions = Prediction.objects.filter(post__author=user, post__deleted=False)
    correct = predictions.filter(status=Prediction.Status.CORRECT).count()
    incorrect = predictions.filter(status=Prediction.Status.INCORRECT).count()
    open_count = predictions.filter(status=Prediction.Status.OPEN).count()
    resolved = correct + incorrect
    return {
        "correct": correct,
        "resolved": resolved,
        "open": open_count,
        "hit_rate": round(correct * 100 / resolved) if resolved else None,
    }
