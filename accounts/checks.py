from django.conf import settings
from django.core.checks import Warning, register


@register()
def email_delivery_check(app_configs, **kwargs):
    if settings.DEBUG:
        return []
    warnings = []
    if not settings.RESEND_API_KEY:
        warnings.append(
            Warning(
                "RESEND_API_KEY is not set; verification and recovery emails cannot be delivered. Publishing remains blocked for unverified accounts.",
                hint="Set RESEND_API_KEY and DEFAULT_FROM_EMAIL for a domain verified in Resend.",
                id="accounts.W001",
            )
        )
    elif settings.DEFAULT_FROM_EMAIL.rstrip(">").endswith("@localhost"):
        warnings.append(
            Warning(
                "DEFAULT_FROM_EMAIL is not set; Resend rejects the localhost sender.",
                hint="Use an address on a domain verified in Resend, e.g. Anbloq <noreply@example.com>.",
                id="accounts.W002",
            )
        )
    return warnings
