from django.shortcuts import render

from .models import SafetyStatus

EXEMPT_PREFIXES = (
    "/admin/",
    "/i18n/",
    "/static/",
    "/media/",
    "/about/",
    "/legal/",
    "/impressum/",
    "/rechtliches/",
    "/datenschutz/",
    "/nutzungsbedingungen/",
    "/billing/webhook/",
    "/billing/cancel/",
    "/billing/withdraw/",
    "/billing/portal/",
    "/accounts/logout/",
)


def is_exempt_path(path):
    return any(path.startswith(prefix) for prefix in EXEMPT_PREFIXES)


class BannedUserMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if (
            user
            and user.is_authenticated
            and not user.is_staff
            and not is_exempt_path(request.path)
        ):
            safety_status, was_created = SafetyStatus.objects.get_or_create(user=user)
            if safety_status.is_currently_banned:
                return render(
                    request,
                    "moderation/safety_banned.html",
                    {"safety_status": safety_status},
                    status=403,
                )

        return self.get_response(request)
