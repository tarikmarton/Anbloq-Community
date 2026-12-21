from importlib import import_module

from .common import (
    FEED_SORT_CHOICES,
    FREE_COMMENT_LIMIT,
    FREE_POST_LIMIT,
    PREMIUM_COMMENT_LIMIT,
    PREMIUM_POST_LIMIT,
    PREMIUM_UPLOAD_LIMIT,
    SCOPE_CHOICES,
    SORT_CHOICES,
    MultipleFileField,
    MultipleFileInput,
    SpamTrapMixin,
    validate_hex_color,
    validate_spam_text,
)
from .discovery import ArchiveFilterForm, SearchForm
from .posts import CommentForm, PostForm, TraceForm

_MOVED_FORMS = {
    "AccountSettingsForm": ("accounts.forms", "AccountSettingsForm"),
    "AppearanceSettingsForm": ("accounts.forms", "AppearanceSettingsForm"),
    "ProfileForm": ("accounts.forms", "ProfileForm"),
    "ProfileSettingsForm": ("accounts.forms", "ProfileSettingsForm"),
    "RegistrationForm": ("accounts.forms", "RegistrationForm"),
    "apply_theme_choices": ("accounts.forms", "apply_theme_choices"),
    "validate_theme_access": ("accounts.forms", "validate_theme_access"),
    "BanUserForm": ("moderation.forms", "BanUserForm"),
    "ReportForm": ("moderation.forms", "ReportForm"),
    "SafetySettingsForm": ("moderation.forms", "SafetySettingsForm"),
    "SitePolicyForm": ("moderation.forms", "SitePolicyForm"),
    "PremiumNoteForm": ("premium_tools.forms", "PremiumNoteForm"),
    "PremiumUploadForm": ("premium_tools.forms", "PremiumUploadForm"),
    "ExternalThreadForm": ("sources.forms", "ExternalThreadForm"),
}


def __getattr__(name):
    target = _MOVED_FORMS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attribute_name = target
    value = getattr(import_module(module_name), attribute_name)
    globals()[name] = value
    return value


__all__ = [
    "AccountSettingsForm",
    "AppearanceSettingsForm",
    "ArchiveFilterForm",
    "BanUserForm",
    "CommentForm",
    "ExternalThreadForm",
    "FEED_SORT_CHOICES",
    "FREE_COMMENT_LIMIT",
    "FREE_POST_LIMIT",
    "MultipleFileField",
    "MultipleFileInput",
    "PREMIUM_COMMENT_LIMIT",
    "PREMIUM_POST_LIMIT",
    "PREMIUM_UPLOAD_LIMIT",
    "PostForm",
    "TraceForm",
    "PremiumNoteForm",
    "PremiumUploadForm",
    "ProfileForm",
    "ProfileSettingsForm",
    "RegistrationForm",
    "ReportForm",
    "SCOPE_CHOICES",
    "SORT_CHOICES",
    "SpamTrapMixin",
    "SafetySettingsForm",
    "SearchForm",
    "SitePolicyForm",
    "validate_hex_color",
    "validate_spam_text",
]
