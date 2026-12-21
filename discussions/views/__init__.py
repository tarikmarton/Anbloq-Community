from importlib import import_module

from .archive import archive
from .common import (
    account_age_label,
    archive_preset_config,
    archive_presets,
    count_subquery,
    post_queryset,
    safe_post_redirect,
    sorted_posts,
    thread_history,
    user_shows_nsfw,
)
from .feed import category_detail, home, tag_detail
from .preferences import guest_content_settings
from .search import search
from .posts import (
    create_post,
    create_trace,
    delete_trace,
    delete_post,
    delete_comment,
    edit_post,
    post_detail,
    post_pdf,
    post_share_image,
    vote_in_poll,
    post_vote_for_user,
    mark_trace_seen,
    toggle_comment_vote,
    toggle_post_vote,
    toggle_save,
)

_MOVED_VIEWS = {
    "edit_profile": ("accounts.views", "edit_profile"),
    "notifications": ("accounts.views", "notifications"),
    "profile": ("accounts.views", "profile"),
    "register": ("accounts.views", "register"),
    "saved_posts": ("accounts.views", "saved_posts"),
    "settings_view": ("accounts.views", "settings_view"),
    "toggle_follow": ("accounts.views", "toggle_follow"),
    "knowledge": ("knowledge.views", "knowledge"),
    "knowledge_article": ("knowledge.views", "knowledge_article"),
    "page_detail": ("knowledge.views", "page_detail"),
    "page_list": ("knowledge.views", "page_list"),
    "handle_report": ("moderation.views", "handle_report"),
    "legal_page": ("moderation.views", "legal_page"),
    "moderate_user": ("moderation.views", "moderate_user"),
    "report_comment": ("moderation.views", "report_comment"),
    "report_post": ("moderation.views", "report_post"),
    "user_graveyard": ("moderation.views", "user_graveyard"),
    "delete_premium_note": ("premium_tools.views", "delete_premium_note"),
    "delete_premium_upload": ("premium_tools.views", "delete_premium_upload"),
    "premium_library": ("premium_tools.views", "premium_library"),
    "premium_required": ("premium_tools.views", "premium_required"),
    "create_external_source": ("sources.views", "create_external_source"),
    "external_sources": ("sources.views", "external_sources"),
    "matching_external_sources": ("sources.views", "matching_external_sources"),
    "normalize_source_query": ("sources.views", "normalize_source_query"),
    "quick_source_context": ("sources.views", "quick_source_context"),
    "source_platform_from_url": ("sources.views", "source_platform_from_url"),
    "source_title_from_query": ("sources.views", "source_title_from_query"),
    "start_external_discussion": ("sources.views", "start_external_discussion"),
}


def __getattr__(name):
    target = _MOVED_VIEWS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attribute_name = target
    value = getattr(import_module(module_name), attribute_name)
    globals()[name] = value
    return value


__all__ = [
    "account_age_label",
    "archive",
    "archive_preset_config",
    "archive_presets",
    "category_detail",
    "count_subquery",
    "create_external_source",
    "create_post",
    "create_trace",
    "delete_trace",
    "delete_post",
    "delete_comment",
    "delete_premium_note",
    "delete_premium_upload",
    "edit_post",
    "edit_profile",
    "external_sources",
    "handle_report",
    "home",
    "guest_content_settings",
    "knowledge",
    "knowledge_article",
    "legal_page",
    "matching_external_sources",
    "moderate_user",
    "notifications",
    "normalize_source_query",
    "page_detail",
    "page_list",
    "post_detail",
    "post_pdf",
    "post_share_image",
    "vote_in_poll",
    "post_queryset",
    "post_vote_for_user",
    "mark_trace_seen",
    "premium_library",
    "premium_required",
    "profile",
    "quick_source_context",
    "register",
    "report_comment",
    "report_post",
    "safe_post_redirect",
    "saved_posts",
    "search",
    "settings_view",
    "sorted_posts",
    "source_platform_from_url",
    "source_title_from_query",
    "start_external_discussion",
    "tag_detail",
    "thread_history",
    "toggle_follow",
    "toggle_comment_vote",
    "toggle_post_vote",
    "toggle_save",
    "user_graveyard",
    "user_shows_nsfw",
]
