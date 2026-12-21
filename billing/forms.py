from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .models import CancellationRequest, WithdrawalRequest


class DeclarationForm(forms.ModelForm):
    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None and user.is_authenticated:
            self.fields["email"].initial = user.email


class WithdrawalForm(DeclarationForm):
    class Meta:
        model = WithdrawalRequest
        fields = ("name", "contract", "email")
        labels = {
            "name": _("Your name"),
            "contract": _("Contract or part of the contract you are withdrawing from"),
            "email": _("Email for the confirmation"),
        }
        help_texts = {
            "contract": _("Identify the service and account or invoice. Do not enter payment details."),
        }


class CancellationForm(DeclarationForm):
    """The confirmation page behind "Cancel contracts here" (section 312k BGB)."""

    class Meta:
        model = CancellationRequest
        fields = ("kind", "reason", "name", "username", "email", "contract", "timing", "requested_date")
        labels = {
            "kind": _("Type of cancellation"),
            "reason": _("Reason (only for extraordinary cancellation)"),
            "name": _("Your name"),
            "username": _("Anbloq username (optional)"),
            "email": _("Email for the confirmation"),
            "contract": _("Which contract do you want to cancel?"),
            "timing": _("When should the cancellation take effect?"),
            "requested_date": _("Date (only if you chose a specific date)"),
        }
        widgets = {
            "kind": forms.RadioSelect,
            "timing": forms.RadioSelect,
            "reason": forms.Textarea(attrs={"rows": 3}),
            "requested_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, user=user, **kwargs)
        self.fields["kind"].choices = CancellationRequest.Kind.choices
        self.fields["timing"].choices = CancellationRequest.Timing.choices
        self.fields["kind"].initial = CancellationRequest.Kind.ORDINARY
        self.fields["timing"].initial = CancellationRequest.Timing.NEXT_POSSIBLE
        if user is not None and user.is_authenticated:
            self.fields["username"].initial = user.username

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("timing") != CancellationRequest.Timing.DATE:
            cleaned["requested_date"] = None
        if cleaned.get("kind") == CancellationRequest.Kind.EXTRAORDINARY and not cleaned.get("reason", "").strip():
            self.add_error("reason", _("Give the reason for an extraordinary cancellation."))
        if cleaned.get("timing") == CancellationRequest.Timing.DATE:
            requested_date = cleaned.get("requested_date")
            if not requested_date:
                self.add_error("requested_date", _("Choose the date the cancellation should take effect."))
            elif requested_date < timezone.localdate():
                self.add_error("requested_date", ValidationError(_("The date cannot be in the past.")))
        return cleaned
