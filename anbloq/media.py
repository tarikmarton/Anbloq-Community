"""Public uploads and their image sizes share the same access checks."""

from pathlib import Path

from django.http import Http404
from django.utils import timezone
from django.views.static import serve

from .image_variants import resized_media_path


_ACTIVE_MEDIA_EXTENSIONS = {
    ".html",
    ".htm",
    ".shtml",
    ".svg",
    ".svgz",
    ".xhtml",
    ".xml",
    ".js",
    ".mjs",
}
_ACTIVE_MEDIA_TYPES = {
    "text/html",
    "application/xhtml+xml",
    "image/svg+xml",
    "text/xml",
    "application/xml",
    "application/javascript",
    "text/javascript",
    "application/x-javascript",
}


def serve_public_media(request, path, document_root=None, show_indexes=False):
    """Serve uploaded media without exposing private library storage."""
    normalized = path.replace("\\", "/").lstrip("/")
    if any(part.startswith(".") for part in normalized.split("/") if part):
        raise Http404()
    first_segment = normalized.split("/", 1)[0].casefold()
    if first_segment.startswith(".") or first_segment in {"library", "premium"}:
        raise Http404()
    suffix = Path(normalized).suffix.lower()
    if suffix in _ACTIVE_MEDIA_EXTENSIONS:
        raise Http404()

    post = None
    if first_segment == "comments":
        from discussions.models import CommentImage
        attachment = CommentImage.objects.select_related("comment__post__category").filter(image=normalized).first()
        if attachment is None or attachment.comment.deleted or attachment.comment.post.deleted:
            raise Http404()
        post = attachment.comment.post
    if first_segment == "posts":
        from django.db.models import Q
        from discussions.models import PostImage
        attachment = PostImage.objects.select_related("post__category").filter(
            Q(image=normalized) | Q(thumbnail=normalized)
        ).first()
        if attachment is None:
            raise Http404()
        post = attachment.post
        if post.deleted and not request.user.is_staff:
            raise Http404()

    private_media = first_segment == "comments"
    if post is not None:
        from discussions.models import Post
        from discussions.views.common import TRACE_LIFETIME, request_shows_nsfw

        is_story = post.post_type == Post.PostType.TRACE
        if is_story and post.created_at < timezone.now() - TRACE_LIFETIME:
            raise Http404()
        if post.requires_adult_access and request.user.pk != post.author_id and not request_shows_nsfw(request):
            raise Http404()
        private_media = private_media or is_story or post.requires_adult_access or post.deleted

    variant = None
    if "w" in request.GET:
        variant = resized_media_path(document_root, normalized, request.GET["w"])
    if variant is not None:
        response = serve(request, variant.name, document_root=variant.parent)
        response["Cache-Control"] = "public, max-age=86400"
    else:
        response = serve(
            request, path, document_root=document_root, show_indexes=show_indexes
        )
    response["X-Content-Type-Options"] = "nosniff"
    if private_media:
        response["Cache-Control"] = "private, no-store"
    elif post is not None:
        # Recheck visibility on each request after moderation or a category change.
        response["Cache-Control"] = "no-cache"

    content_type = (response.get("Content-Type") or "").split(";")[0].strip().lower()
    if content_type in _ACTIVE_MEDIA_TYPES:
        raise Http404()

    return response
