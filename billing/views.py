from logging import getLogger

import stripe
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.http import Http404, HttpResponse, HttpResponseBadRequest, HttpResponseRedirect
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from anbloq.ratelimit import ratelimit

from .entitlements import subscription_for_user
from .forms import CancellationForm, WithdrawalForm
from .models import BillingCustomer, CancellationRequest, Subscription
from .services import (
    BillingConfigurationError,
    ExistingSubscriptionError,
    InvalidPlanError,
    billing_plan_is_configured,
    cancel_subscription_at_period_end,
    create_checkout_session,
    create_portal_session,
    process_webhook_event,
    validate_plan,
)


logger = getLogger(__name__)


@require_GET
def premium(request):
    if not settings.PREMIUM_SALES_ENABLED:
        if request.user.is_authenticated and hasattr(request.user, "billing_customer"):
            return redirect(reverse("settings", fragment="subscriptions"))
        raise Http404
    subscription = subscription_for_user(request.user)
    try:
        customer = request.user.billing_customer if request.user.is_authenticated else None
    except BillingCustomer.DoesNotExist:
        customer = None

    return render(
        request,
        "billing/premium.html",
        {
            "premium_billing_configured": billing_plan_is_configured(Subscription.Plan.PREMIUM),
            "checkout_state": request.GET.get("checkout"),
            "customer": customer,
            "subscription": subscription,
        },
    )


@login_required
@require_POST
def checkout(request):
    if not settings.PREMIUM_SALES_ENABLED:
        raise Http404
    try:
        plan = validate_plan(request.POST.get("plan", ""))
    except InvalidPlanError:
        return HttpResponseBadRequest(_("Choose a valid subscription plan."))

    subscription = subscription_for_user(request.user)
    if subscription and subscription.blocks_new_checkout:
        messages.info(request, _("Manage your existing subscription instead of starting another one."))
        return redirect("billing:premium")

    try:
        session = create_checkout_session(request, plan)
    except ExistingSubscriptionError:
        messages.info(request, _("Manage your existing subscription instead of starting another one."))
        return redirect("billing:premium")
    except (BillingConfigurationError, stripe.StripeError):
        logger.exception("Could not create Stripe Checkout session for user %s", request.user.pk)
        messages.error(request, _("Checkout is unavailable right now. Try again later."))
        return redirect("billing:premium")
    return HttpResponseRedirect(session.url)


@login_required
@require_POST
def portal(request):
    try:
        customer = request.user.billing_customer
    except BillingCustomer.DoesNotExist:
        messages.error(request, _("No billing account exists for this account."))
        return redirect(reverse("settings", fragment="subscriptions"))

    try:
        session = create_portal_session(request, customer)
    except (BillingConfigurationError, stripe.StripeError):
        logger.exception("Could not create Stripe portal session for user %s", request.user.pk)
        messages.error(request, _("Subscription management is unavailable right now. Try again later."))
        return redirect(reverse("settings", fragment="subscriptions"))
    return HttpResponseRedirect(session.url)


@csrf_exempt
@require_POST
def webhook(request):
    if not settings.STRIPE_WEBHOOK_SECRET:
        logger.error("Stripe webhook received without STRIPE_WEBHOOK_SECRET configuration.")
        return HttpResponse(status=503)

    signature = request.headers.get("Stripe-Signature", "")
    try:
        event = stripe.Webhook.construct_event(
            request.body,
            signature,
            settings.STRIPE_WEBHOOK_SECRET,
        )
    except (ValueError, stripe.SignatureVerificationError):
        return HttpResponse(status=400)

    try:
        process_webhook_event(event)
    except Exception:
        logger.exception("Stripe webhook processing failed for event %s", getattr(event, "id", "unknown"))
        return HttpResponse(status=500)
    return HttpResponse(status=200)


def _try_automatic_cancellation(request, cancellation):
    """Stop renewal only for an unambiguous request from the signed-in customer."""
    if not request.user.is_authenticated:
        return False
    if cancellation.username and cancellation.username != request.user.get_username():
        return False
    if cancellation.email.casefold() != request.user.email.casefold():
        return False
    if cancellation.kind != CancellationRequest.Kind.ORDINARY:
        return False
    if cancellation.timing != CancellationRequest.Timing.NEXT_POSSIBLE:
        return False
    subscription = subscription_for_user(request.user)
    if not subscription or subscription.plan != cancellation.contract or not subscription.blocks_new_checkout:
        return False
    try:
        cancel_subscription_at_period_end(subscription)
    except (BillingConfigurationError, stripe.StripeError):
        logger.exception("Automatic cancellation failed for user %s", request.user.pk)
        return False
    cancellation.processed_automatically = True
    cancellation.processed_at = timezone.now()
    cancellation.save(update_fields=["processed_automatically", "processed_at"])
    return subscription.current_period_end


def _confirm_declaration(request, declaration, title, statement, details):
    # Use the same timestamp and complete declaration on screen and in the receipt.
    received = declaration.created_at.isoformat(timespec="seconds")
    fields = [
        (_("Received"), received),
        (_("Name"), declaration.name),
        (_("Email for the confirmation"), declaration.email),
        *details,
    ]
    body = statement + "\n\n" + "\n".join(f"{label}: {value}" for label, value in fields)
    try:
        sent = send_mail(f"Anbloq · {title}", body, settings.DEFAULT_FROM_EMAIL, [declaration.email])
    except Exception:
        logger.exception("Could not send %s receipt %s", declaration._meta.model_name, declaration.pk)
        sent = 0
    if not sent:
        declaration.confirmation_failed = True
        declaration.save(update_fields=["confirmation_failed"])
    return render(request, "billing/cancel_done.html", {
        "title": title, "statement": statement, "details": fields,
        "email": declaration.email, "sent": sent,
    })


def _declaration_identity(request):
    return f"user:{request.user.pk}" if request.user.is_authenticated else ""


# Count requests after CSRF validation so a forged POST cannot exhaust the allowance.
@never_cache
@require_http_methods(["GET", "POST"])
@ratelimit("cancellation", identity=_declaration_identity)
def cancel_contract(request):
    form = CancellationForm(request.POST if request.method == "POST" else None, user=request.user)
    if form.is_valid():
        cancellation = form.save(commit=False)
        if request.user.is_authenticated:
            cancellation.user = request.user
        cancellation.save()
        effective_end = _try_automatic_cancellation(request, cancellation)
        requested = cancellation.get_timing_display()
        if cancellation.requested_date:
            requested = date_format(cancellation.requested_date, "DATE_FORMAT")
        details = [
            (_("Contract"), cancellation.get_contract_display()),
            (_("Type of cancellation"), cancellation.get_kind_display()),
            (_("Requested end date"), requested),
        ]
        if cancellation.username:
            details.append((_("Anbloq username"), cancellation.username))
        if cancellation.reason:
            details.append((_("Reason"), cancellation.reason))
        if effective_end:
            details.append((_("Takes effect"), effective_end.isoformat(timespec="seconds")))
        return _confirm_declaration(
            request, cancellation, _("Cancellation received"),
            _("You submitted the following cancellation using the “Cancel now” button."), details,
        )
    return render(request, "billing/cancel.html", {"form": form})


@never_cache
@require_http_methods(["GET", "POST"])
@ratelimit("withdrawal", identity=_declaration_identity)
def withdraw_contract(request):
    form = WithdrawalForm(request.POST if request.method == "POST" else None, user=request.user)
    if form.is_valid():
        withdrawal = form.save()
        return _confirm_declaration(
            request, withdrawal, _("Withdrawal received"),
            _("You declared your withdrawal from the following contract or part of it."),
            [(_("Contract"), withdrawal.contract)],
        )
    return render(request, "billing/cancel.html", {"form": form, "withdrawal": True})
