from importlib import import_module

from .common import (
    post_attachment_processed_path,
    post_attachment_upload_path,
    post_image_thumbnail_path,
    post_image_upload_path,
    unique_slug,
    upload_extension,
)
from .content import (
    Comment,
    CommentImage,
    Post,
    PostImage,
    PostSource,
    PostViewMark,
    RemovalReason,
    TraceView,
)
from .interactions import SavedPost
from .polls import Poll, PollOption, PollVote
from .predictions import Prediction, PredictionVerdict
from .taxonomy import Category, Tag

_MOVED_MODELS = {
    "Follow": ("accounts.models", "Follow"),
    "Profile": ("accounts.models", "Profile"),
    "Page": ("knowledge.models", "Page"),
    "Report": ("moderation.models", "Report"),
    "SafetyStatus": ("moderation.models", "SafetyStatus"),
    "SitePolicy": ("moderation.models", "SitePolicy"),
    "PremiumNote": ("premium_tools.models", "PremiumNote"),
    "PremiumUpload": ("premium_tools.models", "PremiumUpload"),
    "premium_upload_path": ("premium_tools.models", "premium_upload_path"),
    "ExternalCommentReference": ("sources.models", "ExternalCommentReference"),
    "ExternalImportRule": ("sources.models", "ExternalImportRule"),
    "ExternalImportRun": ("sources.models", "ExternalImportRun"),
    "ExternalSource": ("sources.models", "ExternalSource"),
    "ExternalThread": ("sources.models", "ExternalThread"),
}


def __getattr__(name):
    target = _MOVED_MODELS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    module_name, attribute_name = target
    value = getattr(import_module(module_name), attribute_name)
    globals()[name] = value
    return value


__all__ = [
    "Category",
    "Comment",
    "CommentImage",
    "ExternalCommentReference",
    "ExternalImportRule",
    "ExternalImportRun",
    "ExternalSource",
    "ExternalThread",
    "Follow",
    "Page",
    "Poll",
    "PollOption",
    "PollVote",
    "Prediction",
    "PredictionVerdict",
    "Post",
    "PostImage",
    "PostSource",
    "PremiumNote",
    "PremiumUpload",
    "Profile",
    "RemovalReason",
    "Report",
    "SafetyStatus",
    "SavedPost",
    "SitePolicy",
    "Tag",
    "TraceView",
    "post_attachment_processed_path",
    "post_attachment_upload_path",
    "post_image_thumbnail_path",
    "post_image_upload_path",
    "premium_upload_path",
    "unique_slug",
    "upload_extension",
]
