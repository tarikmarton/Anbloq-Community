from .verification import publishing_blocked


def email_verification(request):
    user = getattr(request, "user", None)
    pending = bool(user and publishing_blocked(user))
    return {"email_verification_pending": pending}


def notifications(request):
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {"unread_notification_count": 0}
    from .notifications import visible_notifications

    return {"unread_notification_count": visible_notifications(request).filter(read_at__isnull=True).count()}
