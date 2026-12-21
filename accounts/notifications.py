"""Persistent notifications and the visibility rules shared by inbox and counter."""

from django.db.models import Q

from discussions.models import Post
from discussions.views.common import request_shows_nsfw

from .models import Notification
from .category_preferences import filter_category_posts


def visible_notifications(request):
    notifications = Notification.objects.filter(
        recipient=request.user, actor__is_active=True,
    ).filter(
        Q(kind=Notification.Kind.FOLLOW, follow__isnull=False)
        | Q(post__deleted=False, comment__deleted=False, comment__removed_reason="",
            post__removed_reason="")
    ).exclude(post__post_type=Post.PostType.TRACE)
    if not request_shows_nsfw(request):
        notifications = notifications.filter(
            Q(post__isnull=True) | Q(post__is_nsfw=False) | Q(post__author=request.user)
        )
    return filter_category_posts(notifications, request, "post__")
