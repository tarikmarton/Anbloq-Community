from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.utils.translation import gettext_lazy as _

from billing.entitlements import user_has_premium
from discussions.forms.common import (
    SpamTrapMixin,
    validate_hex_color,
)

from .badges import badge_label, member_badges
from .models import Profile, ProfileBadgePreference
from discussions.models import Category
from .profile_images import PROFILE_IMAGE_MAX_BYTES, process_profile_image


PROFILE_BIO_MAX_LENGTH = 320
PROFILE_IMAGE_ACCEPT = (
    "image/jpeg,image/png,image/webp,image/avif,image/bmp,"
    ".jpg,.jpeg,.jpe,.jfif,.png,.webp,.avif,.bmp"
)
PROFILE_IMAGE_PREMIUM_ACCEPT = f"{PROFILE_IMAGE_ACCEPT},image/gif,.gif"


class ProfileImageInput(forms.ClearableFileInput):
    """File input that shows the current image instead of its storage path."""

    template_name = "accounts/widgets/profile_image_input.html"

    def __init__(self, kind, crop_width, crop_height, attrs=None):
        self.kind = kind
        self.preview_src = ""
        super().__init__(
            attrs={
                "accept": PROFILE_IMAGE_ACCEPT,
                "data-profile-crop": kind,
                "data-crop-aspect": f"{crop_width / crop_height:g}",
                "data-crop-width": str(crop_width),
                "data-crop-height": str(crop_height),
                **(attrs or {}),
            }
        )

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["widget"]["kind"] = self.kind
        context["widget"]["preview_src"] = self.preview_src
        return context


class PublicProfileFormMixin:
    def configure_public_profile_fields(self):
        has_premium = user_has_premium(self.profile_user)
        self.fields["bio"].help_text = _(
            "Write up to %(count)s characters about yourself."
        ) % {"count": PROFILE_BIO_MAX_LENGTH}
        self.fields["bio"].widget.attrs.update(
            {
                "maxlength": str(PROFILE_BIO_MAX_LENGTH),
                "placeholder": _("Add a short introduction to your profile."),
            }
        )
        upload_help = (
            _("Upload JPEG/JFIF, PNG, WebP, AVIF, BMP, or an animated Premium GIF up to %(size)s MB. GIFs use the full frame.")
            if has_premium else _("Upload JPEG/JFIF, PNG, WebP, AVIF, or BMP up to %(size)s MB.")
        ) % {"size": PROFILE_IMAGE_MAX_BYTES // (1024 * 1024)}
        self.fields["profile_image_file"].help_text = upload_help
        self.fields["banner_image_file"].help_text = upload_help
        accepted_types = (
            PROFILE_IMAGE_PREMIUM_ACCEPT if has_premium else PROFILE_IMAGE_ACCEPT
        )
        self.fields["profile_image_file"].widget.attrs["accept"] = accepted_types
        self.fields["banner_image_file"].widget.attrs["accept"] = accepted_types
        self.fields["profile_image_file"].widget.preview_src = self.instance.profile_image_src
        self.fields["banner_image_file"].widget.preview_src = self.instance.banner_image_src
        self.fields["profile_image"].help_text = _(
            "Optional image link. An uploaded picture takes priority."
        )
        self.fields["banner_image"].help_text = _(
            "Optional image link. An uploaded banner takes priority."
        )

    def clean_bio(self):
        bio = self.cleaned_data["bio"].strip()
        if len(bio) > PROFILE_BIO_MAX_LENGTH:
            raise ValidationError(
                _("Bio can contain up to %(count)s characters.")
                % {"count": PROFILE_BIO_MAX_LENGTH}
            )
        return bio

    def _clean_https_image_link(self, field_name):
        # Plain http images would load as mixed content and can be altered in transit.
        link = self.cleaned_data.get(field_name, "")
        if link and not link.lower().startswith("https://"):
            raise ValidationError(_("Image links must start with https://."))
        return link

    def clean_profile_image(self):
        return self._clean_https_image_link("profile_image")

    def clean_banner_image(self):
        return self._clean_https_image_link("banner_image")

    def clean_profile_image_file(self):
        image = self.cleaned_data.get("profile_image_file")
        if not image or image is False or not isinstance(image, UploadedFile):
            return image
        return process_profile_image(
            image,
            image_kind="avatar",
            allow_animated_gif=user_has_premium(self.profile_user),
        )

    def clean_banner_image_file(self):
        image = self.cleaned_data.get("banner_image_file")
        if not image or image is False or not isinstance(image, UploadedFile):
            return image
        return process_profile_image(
            image,
            image_kind="banner",
            allow_animated_gif=user_has_premium(self.profile_user),
        )


class RegistrationForm(SpamTrapMixin, UserCreationForm):
    display_name = forms.CharField(
        label=_("Display name"), max_length=80, required=False
    )
    email = forms.EmailField(label=_("Email"), required=True)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "display_name", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError(_("A user with this email already exists."))
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]

        if commit:
            user.save()
            profile, _ = Profile.objects.get_or_create(user=user)
            profile.display_name = self.cleaned_data.get("display_name", "")
            # Self-registered addresses stay unconfirmed until the emailed link
            # is opened (see accounts.verification).
            profile.email_verified_at = None
            profile.save(
                update_fields=["display_name", "email_verified_at", "updated_at"]
            )

        return user


class CategoryPreferencesForm(forms.ModelForm):
    hidden_category_slugs = forms.MultipleChoiceField(required=False)

    class Meta:
        model = Profile
        fields = ("hidden_category_slugs",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        categories = list(Category.objects.select_related("parent").all())
        self.fields["hidden_category_slugs"].choices = [
            (category.slug, str(category)) for category in categories
        ]
        selected = set(self["hidden_category_slugs"].value() or [])
        self.category_groups = [
            {"parent": parent, "hidden": parent.slug in selected,
             "hidden_count": sum(child.slug in selected or parent.slug in selected
                                 for child in categories if child.parent_id == parent.pk),
             "children": [
                {"category": child, "hidden": child.slug in selected}
                for child in categories if child.parent_id == parent.pk
            ]}
            for parent in categories if parent.parent_id is None
        ]


class ProfileForm(PublicProfileFormMixin, forms.ModelForm):
    def __init__(self, *args, **kwargs):
        user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)
        self.profile_user = user or getattr(self.instance, "user", None)
        if not user_has_premium(self.profile_user):
            self.fields.pop("premium_name_color")
        self.configure_public_profile_fields()

    class Meta:
        model = Profile
        fields = (
            "display_name",
            "bio",
            "profile_image_file",
            "banner_image_file",
            "profile_image",
            "banner_image",
            "location",
            "website",
            "accent_color",
            "premium_name_color",
        )
        labels = {
            "display_name": _("Display name"),
            "bio": _("Bio"),
            "profile_image_file": _("Profile picture"),
            "banner_image_file": _("Profile banner"),
            "profile_image": _("Profile picture link"),
            "banner_image": _("Profile banner link"),
            "location": _("Location"),
            "website": _("Website"),
            "accent_color": _("Accent color"),
            "premium_name_color": _("Name color"),
        }
        help_texts = {
            "premium_name_color": _(
                "Sets your public name color. Gold is the default."
            ),
        }
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 5}),
            "profile_image_file": ProfileImageInput("avatar", 960, 960),
            "banner_image_file": ProfileImageInput("banner", 1600, 400),
            "accent_color": forms.TextInput(attrs={"type": "color"}),
            "premium_name_color": forms.TextInput(attrs={"type": "color"}),
        }

    def clean_accent_color(self):
        color = self.cleaned_data["accent_color"].strip()
        return validate_hex_color(color)

    def clean_premium_name_color(self):
        color = self.cleaned_data["premium_name_color"].strip()
        return validate_hex_color(color)


class AccountSettingsForm(forms.ModelForm):
    email = forms.EmailField(
        label=_("Email"),
        required=True,
        help_text=_("Used for account recovery and important platform notices."),
    )

    current_password = forms.CharField(
        label=_("Current password"),
        strip=False,
        required=False,
        help_text=_("Required to change your email address."),
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    class Meta:
        model = User
        fields = ("email",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Accounts that only sign in through Google or GitHub have no password.
        if not self.instance.has_usable_password():
            del self.fields["current_password"]

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        exists = (
            User.objects.filter(email__iexact=email)
            .exclude(pk=self.instance.pk)
            .exists()
        )
        if exists:
            raise ValidationError(_("A user with this email already exists."))
        return email

    def clean(self):
        cleaned = super().clean()
        # A hijacked session must not be able to redirect password resets.
        if "current_password" in self.fields and "email" in self.changed_data:
            password = cleaned.get("current_password") or ""
            if not self.instance.check_password(password):
                self.add_error(
                    "current_password", _("The password is not correct.")
                )
        return cleaned


class AccountDeletionForm(forms.Form):
    password = forms.CharField(
        label=_("Current password"),
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    confirm_username = forms.CharField(
        label=_("Type your username to confirm"),
    )
    delete_content = forms.BooleanField(
        label=_("Also delete my blogs, comments, and reviews"),
        required=False,
        help_text=_(
            "If you leave this off, your public posts stay in the archive under an anonymous placeholder name."
        ),
    )
    confirm = forms.BooleanField(
        label=_("I understand that this cannot be undone"),
    )

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        if user.has_usable_password():
            del self.fields["confirm_username"]
        else:
            del self.fields["password"]

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise ValidationError(_("The password is not correct."))
        return password

    def clean_confirm_username(self):
        username = self.cleaned_data["confirm_username"].strip().lstrip("@")
        if username != self.user.username:
            raise ValidationError(_("The username does not match."))
        return username


class AppearanceSettingsForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)
        if not user_has_premium(user or getattr(self.instance, "user", None)):
            self.fields.pop("premium_name_color")

    class Meta:
        model = Profile
        fields = ("accent_color", "premium_name_color")
        labels = {
            "accent_color": _("Accent color"),
            "premium_name_color": _("Name color"),
        }
        help_texts = {
            "accent_color": _(
                "Used on your profile and account surfaces where supported."
            ),
            "premium_name_color": _(
                "Sets your public name color. Gold is the default."
            ),
        }
        widgets = {
            "accent_color": forms.TextInput(attrs={"type": "color"}),
            "premium_name_color": forms.TextInput(attrs={"type": "color"}),
        }

    def clean_accent_color(self):
        color = self.cleaned_data["accent_color"].strip()
        return validate_hex_color(color)

    def clean_premium_name_color(self):
        color = self.cleaned_data["premium_name_color"].strip()
        return validate_hex_color(color)


class ProfileBadgeSettingsForm(forms.Form):
    visible_badges = forms.MultipleChoiceField(
        label=_("Badges"),
        help_text=_("Choose which badges appear next to your name across Anbloq."),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, profile, data=None):
        self.profile = profile
        self.badge_kinds = member_badges(profile.user)
        preference = getattr(profile, "badge_preference", None)
        self.hidden_kinds = set(preference.hidden_kinds if preference else ())
        visible_kinds = [kind for kind in self.badge_kinds if kind not in self.hidden_kinds]
        super().__init__(data, initial={"visible_badges": visible_kinds})
        self.fields["visible_badges"].choices = [(kind, badge_label(kind)) for kind in self.badge_kinds]

    def save(self):
        visible_kinds = set(self.cleaned_data["visible_badges"])
        hidden_kinds = (self.hidden_kinds | set(self.badge_kinds)) - visible_kinds
        if hidden_kinds != self.hidden_kinds:
            ProfileBadgePreference.objects.update_or_create(
                profile=self.profile, defaults={"hidden_kinds": sorted(hidden_kinds)}
            )


class ProfileSettingsForm(PublicProfileFormMixin, forms.ModelForm):
    def __init__(self, *args, **kwargs):
        self.profile_user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)
        self.profile_user = self.profile_user or getattr(self.instance, "user", None)
        self.configure_public_profile_fields()

    class Meta:
        model = Profile
        fields = (
            "display_name",
            "bio",
            "profile_image_file",
            "banner_image_file",
            "profile_image",
            "banner_image",
            "location",
            "website",
        )
        labels = {
            "display_name": _("Display name"),
            "bio": _("Bio"),
            "profile_image_file": _("Profile picture"),
            "banner_image_file": _("Profile banner"),
            "profile_image": _("Profile picture link"),
            "banner_image": _("Profile banner link"),
            "location": _("Location"),
            "website": _("Website"),
        }
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 5}),
            "profile_image_file": ProfileImageInput("avatar", 960, 960),
            "banner_image_file": ProfileImageInput("banner", 1600, 400),
        }
