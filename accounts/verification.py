"""Email verification for self-registered accounts.

Unverified accounts can log in, read, vote, save, follow, and report. Publishing
(blogs, traces, comments, reviews, external sources) waits until the emailed
link is confirmed, so throwaway addresses cannot flood the archive.

The gate and the mails only run while ANBLOQ_REQUIRE_EMAIL_VERIFICATION is on.
The stored verification state is tracked either way.
"""

import logging
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.models import User
from django.core import signing
from django.core.mail import EmailMultiAlternatives
from django.shortcuts import redirect
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.translation import gettext as _

from .models import Profile
from anbloq.seo import absolute_url

logger = logging.getLogger(__name__)

TOKEN_SALT = "accounts.email-verification"


class InvalidVerificationLink(Exception):
    pass


class ExpiredVerificationLink(InvalidVerificationLink):
    pass


def _state_hash(user, profile):
    # Binding the token to the current address and verification state makes a
    # link single-use and void once the email changes.
    verified_at = profile.email_verified_at.isoformat() if profile.email_verified_at else ""
    return salted_hmac(
        TOKEN_SALT, f"{user.pk}|{user.email.lower()}|{verified_at}"
    ).hexdigest()[:24]


def make_verification_token(user):
    # Read the stored state: a cached user.profile can predate the change that
    # cleared or set email_verified_at.
    profile, _created = Profile.objects.get_or_create(user=user)
    return signing.dumps(
        {"u": user.pk, "s": _state_hash(user, profile)}, salt=TOKEN_SALT
    )


def user_for_verification_token(token):
    try:
        data = signing.loads(
            token,
            salt=TOKEN_SALT,
            max_age=settings.ANBLOQ_EMAIL_VERIFICATION_MAX_AGE,
        )
    except signing.SignatureExpired as exc:
        raise ExpiredVerificationLink from exc
    except signing.BadSignature as exc:
        raise InvalidVerificationLink from exc

    user = (
        User.objects.select_related("profile")
        .filter(pk=data.get("u"), is_active=True)
        .first()
        if isinstance(data, dict)
        else None
    )
    if user is None or not constant_time_compare(
        str(data.get("s", "")), _state_hash(user, user.profile)
    ):
        raise InvalidVerificationLink
    return user


def user_email_verified(user):
    if not user.is_authenticated:
        return False
    if user.is_staff:
        return True
    profile, _created = Profile.objects.get_or_create(user=user)
    return profile.email_verified


def verification_enabled():
    return settings.ANBLOQ_REQUIRE_EMAIL_VERIFICATION


def publishing_blocked(user):
    """True when this account must confirm its email before publishing."""
    return (
        verification_enabled()
        and user.is_authenticated
        and not user_email_verified(user)
    )


def mark_email_verified(user):
    profile, _created = Profile.objects.get_or_create(user=user)
    if profile.email_verified_at is None:
        profile.email_verified_at = timezone.now()
        profile.save(update_fields=["email_verified_at", "updated_at"])


def mark_email_unverified(user):
    profile, _created = Profile.objects.get_or_create(user=user)
    profile.email_verified_at = None
    profile.save(update_fields=["email_verified_at", "updated_at"])


def send_verification_email(request, user):
    """Send the confirmation link. Returns False when delivery failed."""
    if not user.email:
        return False
    from anbloq.ratelimit import consume_rate_limit
    if consume_rate_limit(f"verification-delivery:user:{user.pk}", 3, 3600):
        return False
    if consume_rate_limit(f"verification-delivery:email:{user.email.lower()}", 3, 3600):
        return False
    context = {
        "user": user,
        "verification_url": absolute_url(request,
            reverse("verify_email", kwargs={"token": make_verification_token(user)})
        ),
        "valid_days": max(1, settings.ANBLOQ_EMAIL_VERIFICATION_MAX_AGE // 86400),
    }
    subject = " ".join(
        render_to_string("accounts/email/verify_email_subject.txt", context).split()
    )
    message = EmailMultiAlternatives(
        subject=subject,
        body=render_to_string("accounts/email/verify_email.txt", context),
        to=[user.email],
    )
    message.attach_alternative(
        render_to_string("accounts/email/verify_email.html", context), "text/html"
    )
    try:
        message.send()
    except Exception:
        logger.exception("Verification email for user %s could not be sent.", user.pk)
        return False
    return True


def verified_email_required(view_func):
    """Send logged-in but unverified accounts to the verification notice."""

    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if publishing_blocked(request.user):
            messages.info(
                request, _("Confirm your email address before publishing on Anbloq.")
            )
            return redirect("verify_email_notice")
        return view_func(request, *args, **kwargs)

    return wrapped
