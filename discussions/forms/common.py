import re

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from sources.metadata import source_platform_from_url as source_platform_from_url
from ..editor_media import MEDIA_MARKUP, media_kind
from ..models import Category

SORT_CHOICES = (
    ("newest", _("Newest first")),
    ("oldest", _("Oldest first")),
    ("discussed", _("Most discussed")),
    ("popular", _("Most upvoted")),
    ("revived", _("Recently revived")),
    ("controversial", _("Most controversial")),
)

FEED_SORT_CHOICES = (
    ("newest", _("Newest")),
    ("active", _("Active")),
)

FREE_POST_LIMIT = 12000
PREMIUM_POST_LIMIT = 60000
FREE_COMMENT_LIMIT = 3000
PREMIUM_COMMENT_LIMIT = 12000
PREMIUM_UPLOAD_LIMIT = 25 * 1024 * 1024
SPAM_LINK_RE = re.compile(r"(https?://|www\.)", re.IGNORECASE)
SPAM_REPEATED_CHAR_RE = re.compile(r"(.)\1{24,}")
SPAM_DEFAULT_PHRASES = {
    "buy followers",
    "free crypto",
    "work from home guaranteed",
}

SCOPE_CHOICES = (
    ("all", _("All blogs")),
    ("following", _("Followed users")),
)


def configure_forum_choices(form):
    active = Category.objects.general_forums().filter(is_active=True)
    forums = active.filter(parent__isnull=True)
    sections = active.filter(parent__is_active=True)

    # Keep an existing assignment editable, including retired and knowledge forums.
    if form.instance.pk:
        forums |= Category.objects.filter(pk=form.instance.category_id)
        if form.instance.subcategory_id:
            sections |= Category.objects.filter(pk=form.instance.subcategory_id)

    form.fields["category"].queryset = forums
    form.fields["subcategory"].queryset = sections


def validate_hex_color(color):
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValidationError(_("Use a valid hex color."))
    return color


def validate_spam_text(value, *, allow_emotes=False):
    text = value or ""
    normalized = " ".join(text.lower().split())
    blocked_phrases = {
        phrase.strip().lower()
        for phrase in getattr(settings, "ANBLOQ_SPAM_PHRASES", SPAM_DEFAULT_PHRASES)
        if phrase.strip()
    }

    if SPAM_REPEATED_CHAR_RE.search(text):
        raise ValidationError(_("Reduce repeated characters before posting."))

    link_text = text
    if allow_emotes:
        link_text = MEDIA_MARKUP.sub(
            lambda match: match.group('media_text') if media_kind(match.group('media_url')) == 'emote' else match.group(0),
            text,
        )
    if len(SPAM_LINK_RE.findall(link_text)) > getattr(settings, "ANBLOQ_SPAM_LINK_LIMIT", 6):
        raise ValidationError(
            _(
                "Posts with many links need moderator review. Add fewer links and try again."
            )
        )

    if any(phrase in normalized for phrase in blocked_phrases):
        raise ValidationError(
            _("This looks like spam. Rewrite it with specific context and try again.")
        )

    words = normalized.split()
    if len(words) >= 24 and len(set(words)) / len(words) < 0.18:
        raise ValidationError(
            _(
                "This repeats the same text too often. Add specific context and try again."
            )
        )

    return text


class SpamTrapMixin:
    safety_check = forms.CharField(required=False, widget=forms.HiddenInput)

    def clean_safety_check(self):
        value = self.cleaned_data.get("safety_check", "")
        if value:
            raise ValidationError(_("This submission was blocked by the spam filter."))
        return value


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            return []
        files = data if isinstance(data, (list, tuple)) else [data]
        return [
            super(MultipleFileField, self).clean(item, initial=None) for item in files
        ]
