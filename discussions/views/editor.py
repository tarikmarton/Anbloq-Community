import re

from django.contrib.auth.decorators import login_required
from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from anbloq.ratelimit import request_is_limited
from billing.entitlements import user_has_premium

from ..forms.common import (
    FREE_COMMENT_LIMIT,
    FREE_POST_LIMIT,
    PREMIUM_COMMENT_LIMIT,
    PREMIUM_POST_LIMIT,
)
from ..editor_media import EMOTE_ID
from ..templatetags.post_formatting import content_links, post_format
from ..link_previews import get_link_preview


@login_required
@require_GET
@never_cache
def editor_media_config(request):
    emote_set = settings.ANBLOQ_7TV_EMOTE_SET
    if emote_set != 'global' and not re.fullmatch(EMOTE_ID, emote_set):
        emote_set = 'global'
    # This is a browser API key, deliberately delivered only to the composer.
    # Provider requests go directly from the browser; GIPHY forbids proxying them.
    return JsonResponse({'giphy_key': settings.GIPHY_API_KEY, 'emote_set': emote_set})


@login_required
@require_POST
@never_cache
def preview_post(request):
    if request_is_limited(request, "editor_preview", extra=f"user:{request.user.pk}"):
        response = JsonResponse({"error": "rate_limit"}, status=429)
        response["Retry-After"] = "60"
        return response
    content = request.POST.get("content", "")
    limits = {
        'post': (FREE_POST_LIMIT, PREMIUM_POST_LIMIT),
        'comment': (FREE_COMMENT_LIMIT, PREMIUM_COMMENT_LIMIT),
    }
    kind = request.POST.get('kind', 'post')
    if kind not in limits:
        return JsonResponse({'error': 'invalid_kind'}, status=400)
    free_limit, premium_limit = limits[kind]
    limit = premium_limit if user_has_premium(request.user) else free_limit
    if len(content) > limit:
        return JsonResponse({"error": "text_limit"}, status=400)
    urls = []
    rendered = post_format(content, link_urls=urls)
    return JsonResponse({"html": str(rendered), "links": list(dict.fromkeys(urls))})


@login_required
@require_POST
@never_cache
def editor_link_preview(request):
    if request_is_limited(request, 'link_preview', extra=f'user:{request.user.pk}'):
        return JsonResponse({'error': 'rate_limit'}, status=429, headers={'Retry-After': '60'})
    url = request.POST.get('url', '')
    if len(url) > 2048 or content_links(url) != [url]:
        return JsonResponse({'error': 'invalid_url'}, status=400)
    return JsonResponse(get_link_preview(url))


@require_GET
@never_cache
def post_link_preview(request, slug):
    from django.http import Http404
    from django.shortcuts import get_object_or_404
    from accounts.category_preferences import post_category_hidden
    from ..models import Post
    from .common import request_shows_nsfw

    posts = Post.objects.select_related('category', 'subcategory').exclude(post_type=Post.PostType.TRACE)
    post = get_object_or_404(posts, slug=slug, deleted=False)
    if (not post.show_link_previews
            or (request.user.pk != post.author_id and (
                post_category_hidden(post, request) or (post.requires_adult_access and not request_shows_nsfw(request))))):
        raise Http404
    url = request.GET.get('url', '')
    if url in post.link_preview_exclusions or url not in content_links(post.content):
        raise Http404
    if request_is_limited(request, 'link_preview'):
        return JsonResponse({'error': 'rate_limit'}, status=429, headers={'Retry-After': '60'})
    return JsonResponse(get_link_preview(url))
