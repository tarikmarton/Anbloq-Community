"""Prevent publishing another operator's contact details by accident."""

from django.conf import settings
from django.core.checks import Error, register
from django.core.exceptions import ValidationError
from django.core.validators import validate_email


@register(deploy=True)
def operator_check(app_configs, **kwargs):
    if settings.DEBUG:
        return []
    errors = []
    for field in ("PROVIDER_NAME", "PROVIDER_ADDRESS", "PROVIDER_EMAIL", "PROVIDER_PHONE", "SITE_URL"):
        if not getattr(settings, field):
            errors.append(Error(f"Set ANBLOQ_{field} before deployment.", id="moderation.E001"))
    if settings.PROVIDER_EMAIL:
        try:
            validate_email(settings.PROVIDER_EMAIL)
        except ValidationError:
            errors.append(Error("Invalid ANBLOQ_PROVIDER_EMAIL.", id="moderation.E002"))
    return errors
