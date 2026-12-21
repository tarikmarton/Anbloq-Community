"""Count how many distinct readers opened a post, at most once per reader and day.

No cookie is set. Signed-in readers are told apart by account, guests by
their IP address; both only enter a keyed hash that is deleted after two days.
Authors, crawlers and browser prefetches are not counted.
"""

import re
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone
from django.utils.crypto import salted_hmac

from anbloq.ratelimit import client_ip

from .models import Post, PostViewMark

MARK_LIFETIME = timedelta(days=2)
NON_READER_AGENTS = re.compile(
    r"bot|crawl|spider|slurp|preview|fetch|monitor|scan|curl|wget|python|java/|go-http|headless",
    re.IGNORECASE,
)


def is_countable_request(request, post):
    if request.method != "GET" or post.deleted:
        return False
    if request.user.is_authenticated and request.user.pk == post.author_id:
        return False
    agent = request.META.get("HTTP_USER_AGENT", "")
    if not agent or NON_READER_AGENTS.search(agent):
        return False
    purpose = f"{request.headers.get('Purpose', '')} {request.headers.get('Sec-Purpose', '')}"
    return "prefetch" not in purpose.lower()


def record_post_view(request, post):
    """Count this request once per reader and day; return True when it counted."""
    if not is_countable_request(request, post):
        return False
    reader = f"user:{request.user.pk}" if request.user.is_authenticated else f"ip:{client_ip(request)}"
    today = timezone.now().date().isoformat()
    key = salted_hmac("anbloq.post-view", f"{post.pk}:{reader}:{today}").hexdigest()
    try:
        with transaction.atomic():
            PostViewMark.objects.create(key=key)
    except IntegrityError:
        return False
    Post.objects.filter(pk=post.pk).update(view_count=F("view_count") + 1)
    post.view_count += 1
    expired = list(
        PostViewMark.objects.filter(created_at__lt=timezone.now() - MARK_LIFETIME)
        .values_list("pk", flat=True)[:100]
    )
    if expired:
        PostViewMark.objects.filter(pk__in=expired).delete()
    return True
