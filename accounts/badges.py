from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext as _

from billing.entitlements import user_has_badge

from .roles import platform_role


def is_founder(user):
    """Members who joined during the founder era keep a permanent label."""
    joined = getattr(user, "date_joined", None)
    if not joined or not getattr(user, "is_active", False):
        return False
    return timezone.localdate(joined) <= settings.FOUNDER_ERA_UNTIL


def badge_label(kind):
    return {
        "admin": _("Admin"),
        "developer": _("Developer"),
        "moderator": _("Moderator"),
        "founder": _("Founder-Era member"),
        "verified": _("Verified account"),
    }[kind]


def member_badges(user):
    """Return earned badges in display order."""
    kinds = []
    if user_has_badge(user):
        kinds.append("verified")
    role = platform_role(user)
    if role in {"admin", "developer", "moderator"}:
        kinds.append(role)
    if is_founder(user):
        kinds.append("founder")
    return kinds


def visible_member_badges(user):
    kinds = member_badges(user)
    if not kinds:
        return kinds
    preference = getattr(getattr(user, "profile", None), "badge_preference", None)
    if preference is None:
        return kinds
    return [kind for kind in kinds if kind not in preference.hidden_kinds]
