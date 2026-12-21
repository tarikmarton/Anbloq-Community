"""Platform roles are independent of access to Django's administration site."""
from .models import Profile


def platform_role(user):
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return ""
    if user.is_superuser:
        return "admin"
    profile = getattr(user, "profile", None)
    return getattr(profile, "role", Profile.Role.MEMBER)


def can_manage_posts(user):
    return platform_role(user) in {"admin", Profile.Role.DEVELOPER, Profile.Role.MODERATOR}
