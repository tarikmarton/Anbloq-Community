from django import forms
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from discussions.forms.common import PREMIUM_POST_LIMIT
from discussions.models import Category, Post, PostImage
from .models import Report, SafetyStatus, SitePolicy


class ModeratePostForm(forms.ModelForm):
    content = forms.CharField(
        label=_("Blog content"), max_length=PREMIUM_POST_LIMIT,
        widget=forms.Textarea(attrs={"rows": 15}),
    )
    remove_images = forms.ModelMultipleChoiceField(
        label=_("Remove attachments"), required=False,
        queryset=PostImage.objects.none(), widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = Post
        fields = ("title", "category", "subcategory", "content", "is_nsfw", "nsfw_reason", "locked")
        labels = {
            "title": _("Title"), "category": _("Main forum"),
            "subcategory": _("Subcategory"), "content": _("Blog content"),
            "is_nsfw": _("NSFW"), "nsfw_reason": _("NSFW reason"),
            "locked": _("Lock discussion"),
        }
        widgets = {"content": forms.Textarea(attrs={"rows": 15})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = Category.objects.filter(
            Q(parent__isnull=True, is_active=True) | Q(pk=self.instance.category_id)
        )
        self.fields["subcategory"].queryset = Category.objects.filter(
            Q(parent__isnull=False, is_active=True, parent__is_active=True)
            | Q(pk=self.instance.subcategory_id)
        )
        self.fields["content"].required = self.instance.post_type != Post.PostType.TRACE
        self.fields["remove_images"].queryset = self.instance.images.all()

    def clean(self):
        cleaned = super().clean()
        category = cleaned.get("category")
        subcategory = cleaned.get("subcategory")
        if category and subcategory and subcategory.parent_id != category.pk:
            self.add_error("subcategory", _("Choose a subcategory from the selected main forum."))
        if category and category.is_adult:
            cleaned["is_nsfw"] = True
            cleaned["nsfw_reason"] = cleaned.get("nsfw_reason") or "18+"
        return cleaned


class SafetySettingsForm(forms.ModelForm):
    class Meta:
        model = SafetyStatus
        fields = ("show_nsfw",)
        labels = {
            "show_nsfw": _("Show NSFW posts"),
        }
        help_texts = {
            "show_nsfw": _(
                "Turning this on confirms that you are 18 or older. When it is off, NSFW posts "
                "and the +18 forum stay hidden from feeds and search."
            ),
        }


class BanUserForm(forms.ModelForm):
    class Meta:
        model = SafetyStatus
        fields = ("is_banned", "ban_reason", "ban_note", "banned_until")
        labels = {
            "is_banned": _("Ban account"),
            "ban_reason": _("Reason"),
            "ban_note": _("Moderator note"),
            "banned_until": _("Banned until"),
        }
        widgets = {
            "ban_note": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": _(
                        "Record the platform-risk reason for this action."
                    ),
                }
            ),
            "banned_until": forms.DateTimeInput(attrs={"type": "datetime-local"}),
        }


class SitePolicyForm(forms.ModelForm):
    class Meta:
        model = SitePolicy
        fields = ("key", "title", "body", "published")


class ReportForm(forms.ModelForm):
    good_faith = forms.BooleanField(
        label=_("I confirm in good faith that the information in this report is accurate and complete."),
    )

    class Meta:
        model = Report
        fields = ("reason", "reporter_name", "reporter_email", "detail", "good_faith")
        labels = {
            "reporter_name": _("Your name"),
            "reporter_email": _("Your email address"),
            "reason": _("Reason"),
            "detail": _("Additional context"),
        }
        help_texts = {
            "reporter_name": _("Name and email are optional for reports of sexual abuse or exploitation of minors."),
            "reporter_email": _("We confirm receipt and tell you our decision at this address."),
            "detail": _("Explain why you are reporting this content. Do not send copies of illegal material."),
        }
        widgets = {
            "detail": forms.Textarea(
                attrs={
                    "rows": 5,
                    "placeholder": _("Add the relevant context for moderators."),
                }
            ),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None and user.is_authenticated:
            del self.fields["reporter_name"]
            del self.fields["reporter_email"]

    def clean(self):
        cleaned = super().clean()
        reason = cleaned.get("reason")
        if reason != Report.Reason.CHILD_SAFETY:
            for field in ("reporter_name", "reporter_email"):
                if field in self.fields and field not in self.errors and not cleaned.get(field):
                    self.add_error(field, self.fields[field].error_messages["required"])
        if reason in (Report.Reason.ILLEGAL, Report.Reason.CHILD_SAFETY) and not cleaned.get("detail"):
            self.add_error("detail", self.fields["detail"].error_messages["required"])
        return cleaned
