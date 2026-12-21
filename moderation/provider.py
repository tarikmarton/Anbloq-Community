"""Operator details used by the imprint, withdrawal form and notices."""

from django.conf import settings


def provider_context():
    address = settings.PROVIDER_ADDRESS
    return {
        "provider_name": settings.PROVIDER_NAME,
        "provider_address_lines": address,
        "provider_address": ", ".join((settings.PROVIDER_NAME, *address)),
        "provider_email": settings.PROVIDER_EMAIL,
        "provider_phone": settings.PROVIDER_PHONE,
        "provider_tel": settings.PROVIDER_PHONE.replace(" ", ""),
    }
