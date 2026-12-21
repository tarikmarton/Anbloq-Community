"""Shared limits for content creation, costly reads and account mutations."""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponse
from django.shortcuts import redirect
from django.utils.deprecation import MiddlewareMixin
from django.utils.translation import gettext as _

from accounts.verification import publishing_blocked
from billing.entitlements import user_has_premium
from .ratelimit import request_is_limited, too_many_requests


WRITE_SCOPES = {
    "create_article": "knowledge_write", "edit_article": "knowledge_write",
    "preview_article": "knowledge_write", "withdraw_article": "knowledge_write",
    "review_article": "moderation_write",
    "create_post": "publish", "create_trace": "publish",
    "post_detail": "comment", "edit_post": "edit",
    "create_review": "publish", "edit_review": "edit",
    "create_library_source": "publish", "edit_library_source": "edit",
    "create_external_source": "publish", "start_external_discussion": "publish",
    "knowledge_article": "publish",
    "toggle_follow": "interaction", "toggle_post_vote": "interaction",
    "toggle_upvote": "interaction", "toggle_downvote": "interaction",
    "toggle_comment_vote": "interaction",
    "toggle_save": "interaction", "post_poll_vote": "interaction",
    "toggle_review_vote": "interaction", "edit_profile": "profile",
    "settings": "profile", "delete_account": "profile",
    "premium_library": "library_upload",
    "delete_comment": "comment_delete",
    "moderate_post": "moderation_write",
    "delete_post": "moderation_write",
    "delete_trace": "moderation_write",
}
VERIFIED_WRITES = {
    name for name, scope in WRITE_SCOPES.items()
    if scope in {"publish", "comment", "edit", "interaction", "library_upload"}
}
VERIFIED_WRITES.update({"create_article", "edit_article"})


class AbuseProtectionMiddleware(MiddlewareMixin):
    def process_request(self, request):
        if request.method not in {"POST", "PUT", "PATCH"}:
            return None
        limit = (
            settings.ANBLOQ_LIBRARY_UPLOAD_TOTAL_BYTES
            if request.path == "/library/upload/"
            else settings.ANBLOQ_UPLOAD_TOTAL_BYTES
        )
        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            return HttpResponse("Invalid content length.", status=400)
        if length < 0:
            return HttpResponse("Invalid content length.", status=400)
        if length > limit + settings.DATA_UPLOAD_MAX_MEMORY_SIZE:
            return HttpResponse(_("This upload is too large."), status=413)
        return None

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = request.resolver_match
        if not match or match.view_name == "billing:webhook":
            return None
        name = match.url_name or view_func.__name__
        scope = None
        verified = False
        if request.method == "POST":
            scope = WRITE_SCOPES.get(name)
            verified = name in VERIFIED_WRITES
            if match.namespace == "user_reviews":
                scope = {"create": "publish", "edit": "edit", "upvote": "interaction", "downvote": "interaction", "delete": "edit"}.get(name)
                verified = name != "delete"
            if match.namespace == "library":
                scope = "library_upload" if name == "upload" else "library_share" if name in {"share", "revoke_link"} else "library_write"
                verified = name not in {"trash", "delete", "revoke_link"}
            elif match.view_name in {"billing:checkout", "billing:portal"}:
                scope = "checkout"
                verified = True
            elif match.view_name == "admin:login":
                scope = "login"
        elif request.method in {"GET", "HEAD"}:
            if match.namespace == "library":
                scope = "library_download" if name in {"stream", "download", "shared_stream", "shared_download"} else "library_read"
            elif name in {"post_pdf", "post_share_image", "download_premium_upload"}:
                scope = "export"
            elif name in {"search", "knowledge_search"}:
                scope = "search"
        if match.namespace == "library" and not name.startswith("shared"):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not user_has_premium(request.user) and name not in {"index", "preview", "stream", "download", "trash", "delete", "revoke_link"}:
                return redirect("library:index")
        if verified and publishing_blocked(request.user):
            messages.info(request, _("Confirm your email address before publishing on Anbloq."))
            return redirect("verify_email_notice")
        if scope:
            identity = f"user:{request.user.pk}" if request.user.is_authenticated else ""
            if request_is_limited(request, scope, extra=identity):
                return too_many_requests(request, scope)
            if scope in {"publish", "comment", "edit", "library_upload"} and request_is_limited(request, "content_burst", extra=identity):
                return too_many_requests(request, "content_burst")
        return None

    def process_response(self, request, response):
        match = getattr(request, "resolver_match", None)
        if match and (match.namespace == "library" or match.url_name in {"premium_library", "download_premium_upload", "settings", "edit_profile", "verify_email_notice", "manage_posts", "moderate_post", "create_article", "edit_article", "my_articles", "article_revision", "preview_article", "withdraw_article", "review_article", "review_articles"}):
            response["Cache-Control"] = "private, no-store"
            response["X-Robots-Tag"] = "noindex, nofollow"
            response["Referrer-Policy"] = "no-referrer"
        return response
