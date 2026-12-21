from accounts.verification import publishing_blocked
from billing.entitlements import user_has_premium
from moderation.models import SafetyStatus


def owner_can_share(user):
    """Expired, unconfirmed, deactivated or banned owners cannot publish files."""
    if not user.is_active or not user_has_premium(user) or publishing_blocked(user):
        return False
    status = SafetyStatus.objects.filter(user=user).first()
    return not status or not status.is_currently_banned
