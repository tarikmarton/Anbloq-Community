from django import forms
from django.utils.translation import gettext_lazy as _

from discussions.forms.common import SpamTrapMixin, validate_spam_text

from .models import UserReview


class UserReviewForm(SpamTrapMixin, forms.ModelForm):
    class Meta:
        model = UserReview
        fields = ("title", "body")
        labels = {
            "title": _("Title"),
            "body": _("Review"),
        }
        help_texts = {
            "title": _("Summarize your experience with Anbloq."),
            "body": _(
                "Describe what works, what does not, and what should remain part of the platform."
            ),
        }
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "maxlength": 140,
                    "autocomplete": "off",
                }
            ),
            "body": forms.Textarea(
                attrs={
                    "rows": 10,
                    "maxlength": 5000,
                }
            ),
        }

    def __init__(self, *args, reviewer, **kwargs):
        self.reviewer = reviewer
        super().__init__(*args, **kwargs)

    def clean_title(self):
        return validate_spam_text(self.cleaned_data["title"].strip())

    def clean_body(self):
        body = self.cleaned_data["body"].strip()
        if len(body) < 40:
            raise forms.ValidationError(
                _("Write at least 40 characters so the review has useful context.")
            )
        return validate_spam_text(body)

    def save(self, commit=True):
        review = super().save(commit=False)
        review.reviewer = self.reviewer
        if review.pk and any(
            field in self.changed_data for field in ("title", "body")
        ):
            review.edited = True
        if commit:
            review.save()
        return review
