from functools import wraps
from datetime import timedelta
from ipaddress import ip_address

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.shortcuts import render
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext


DEFAULT_LIMITS = {
    # scope: (max requests, window seconds)
    "login": (10, 60),
    "register": (5, 60 * 60),
    "password_reset": (5, 60 * 60),
    "oauth": (20, 60),
    "report": (8, 60 * 60),
    "knowledge_import": (10, 60 * 60),
    "knowledge_write": (600, 60 * 60),
    "verification_email": (3, 60 * 60),
    "publish": (10, 60 * 60),
    "comment": (60, 60 * 60),
    "comment_delete": (120, 60 * 60),
    "moderation_write": (120, 60 * 60),
    "content_burst": (10, 60),
    "edit": (60, 60 * 60),
    "editor_preview": (60, 60),
    "link_preview": (120, 60),
    "interaction": (120, 60),
    "profile": (20, 60 * 60),
    "library_upload": (20, 60 * 60),
    "library_write": (120, 60 * 60),
    "library_share": (20, 60 * 60),
    "library_read": (120, 60),
    "library_download": (60, 60 * 60),
    "checkout": (5, 10 * 60),
    "cancellation": (5, 60 * 60),
    "withdrawal": (5, 60 * 60),
    "export": (30, 60 * 60),
    "search": (60, 60),
}


def limits_for(scope):
    configured = getattr(settings, "ANBLOQ_RATE_LIMITS", {}) or {}
    return configured.get(scope, DEFAULT_LIMITS[scope])


def _rightmost_forwarded_ip(forwarded):
    """Return the hop the reverse proxy appended, not a client-supplied prefix."""
    hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
    return hops[-1] if hops else ""


def client_ip(request):
    remote = (request.META.get("REMOTE_ADDR") or "unknown").split(",")[0].strip()
    def normalized(value):
        try:
            return str(ip_address(value))
        except ValueError:
            return "unknown"
    if not getattr(settings, "ANBLOQ_TRUST_X_FORWARDED_FOR", False):
        return normalized(remote)
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if not forwarded:
        return normalized(remote)
    forwarded_ip = normalized(_rightmost_forwarded_ip(forwarded))
    return forwarded_ip if forwarded_ip != "unknown" else normalized(remote)


def _consume_database_limit(key, limit, window, amount=1):
    from accounts.models import RateLimitBucket

    now = timezone.now()
    expires_at = now + timedelta(seconds=window)
    with transaction.atomic():
        bucket, created = RateLimitBucket.objects.select_for_update().get_or_create(
            key=key, defaults={"expires_at": expires_at}
        )
        if bucket.expires_at <= now:
            bucket.count = 0
            bucket.expires_at = expires_at
        if bucket.count + amount > limit:
            return True
        bucket.count += amount
        bucket.save(update_fields=["count", "expires_at"])
    if created:
        expired = list(RateLimitBucket.objects.filter(expires_at__lte=now).values_list("key", flat=True)[:100])
        RateLimitBucket.objects.filter(key__in=expired, expires_at__lte=now).delete()
    return False


def consume_rate_limit(cache_key, limit, window, *, amount=1):
    """Increment `cache_key` and return True when the caller is over `limit`."""
    if limit <= 0:
        return False
    if amount < 0:
        raise ValueError("Rate-limit cost must not be negative.")
    if amount > limit:
        return True
    # Keep IPs, email addresses and usernames out of cache/database keys.
    cache_key = salted_hmac("anbloq.rate-limit", cache_key).hexdigest()
    if getattr(settings, "ANBLOQ_DATABASE_RATE_LIMITS", False):
        return _consume_database_limit(cache_key, limit, window, amount)
    if cache.add(cache_key, amount, window):
        return False
    try:
        count = cache.incr(cache_key, amount)
    except ValueError:
        cache.set(cache_key, amount, window)
        return False
    return count > limit


def request_is_limited(request, scope, extra=""):
    limit, window = limits_for(scope)
    keys = [f"rl:{scope}:ip:{client_ip(request)}"]
    if extra:
        keys.append(f"rl:{scope}:{extra}")
    for key in keys:
        if consume_rate_limit(key, limit, window):
            return True
    return False


def too_many_requests(request, scope):
    _limit, window = limits_for(scope)
    response = render(
        request,
        "discussions/rate_limited.html",
        {
            "rate_limit_message": gettext(
                "Wait a minute before trying this again."
            ),
        },
        status=429,
    )
    response["Retry-After"] = str(window)
    return response


def ratelimit(scope, methods=("POST",), identity=None):
    """Block repeated requests to sensitive views by IP and optional identity."""

    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if request.method not in methods:
                return view_func(request, *args, **kwargs)
            extra = identity(request) if identity else ""
            if request_is_limited(request, scope, extra=extra):
                return too_many_requests(request, scope)
            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator


class RateLimitMixin:
    ratelimit_scope = ""
    ratelimit_methods = ("POST",)

    def get_ratelimit_identity(self, request):
        return ""

    def dispatch(self, request, *args, **kwargs):
        if self.ratelimit_scope and request.method in self.ratelimit_methods:
            extra = self.get_ratelimit_identity(request)
            if request_is_limited(request, self.ratelimit_scope, extra=extra):
                return too_many_requests(request, self.ratelimit_scope)
        return super().dispatch(request, *args, **kwargs)
