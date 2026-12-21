from datetime import datetime, timezone as datetime_timezone
from logging import getLogger

import stripe
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from .models import BillingCustomer, Subscription, SubscriptionRefund, WebhookEvent


logger = getLogger(__name__)


class BillingConfigurationError(RuntimeError):
    pass


class ExistingSubscriptionError(RuntimeError):
    pass


class InvalidPlanError(ValueError):
    pass


class RefundUnavailableError(RuntimeError):
    pass


PLAN_PRICE_SETTINGS = {
    Subscription.Plan.BADGE: "STRIPE_PRICE_BADGE_MONTHLY",
    Subscription.Plan.PREMIUM: "STRIPE_PRICE_PREMIUM_MONTHLY",
}

PLAN_METADATA = {
    Subscription.Plan.BADGE: "badge_monthly",
    Subscription.Plan.PREMIUM: "premium_monthly",
}


def validate_plan(plan):
    try:
        plan = Subscription.Plan(plan)
    except (TypeError, ValueError) as exc:
        raise InvalidPlanError("Unknown subscription plan.") from exc
    if plan != Subscription.Plan.PREMIUM:
        raise InvalidPlanError("Subscription plan is not available for checkout.")
    return plan


def billing_plan_is_configured(plan):
    try:
        plan = validate_plan(plan)
    except InvalidPlanError:
        return False
    return bool(
        settings.PREMIUM_SALES_ENABLED
        and settings.STRIPE_SECRET_KEY
        and settings.STRIPE_WEBHOOK_SECRET
        and getattr(settings, PLAN_PRICE_SETTINGS[plan], "")
    )


def billing_is_configured():
    return billing_plan_is_configured(Subscription.Plan.PREMIUM)


def get_stripe_client():
    if not settings.STRIPE_SECRET_KEY:
        raise BillingConfigurationError("STRIPE_SECRET_KEY is not configured.")
    return stripe.StripeClient(settings.STRIPE_SECRET_KEY)


def _absolute_url(request, url_name):
    from anbloq.seo import absolute_url
    return absolute_url(request, reverse(url_name))


def get_or_create_billing_customer(user):
    with transaction.atomic():
        locked_user = get_user_model().objects.select_for_update().get(pk=user.pk)
        try:
            return locked_user.billing_customer
        except BillingCustomer.DoesNotExist:
            pass

        params = {
            "metadata": {
                "anbloq_user_id": str(locked_user.pk),
                "anbloq_username": locked_user.get_username(),
            },
        }
        if locked_user.email:
            params["email"] = locked_user.email
        stripe_customer = get_stripe_client().v1.customers.create(params)
        return BillingCustomer.objects.create(
            user=locked_user,
            provider_customer_id=stripe_customer.id,
        )


def create_checkout_session(request, plan=Subscription.Plan.PREMIUM):
    if not settings.PREMIUM_SALES_ENABLED:
        raise BillingConfigurationError("New subscription sales are paused.")
    plan = validate_plan(plan)
    if not billing_plan_is_configured(plan):
        raise BillingConfigurationError("Stripe Checkout and webhooks must be configured together.")

    price_id = getattr(settings, PLAN_PRICE_SETTINGS[plan])
    plan_metadata = PLAN_METADATA[plan]
    customer = get_or_create_billing_customer(request.user)
    client = get_stripe_client()
    existing_subscription = False

    with transaction.atomic():
        customer = BillingCustomer.objects.select_for_update().get(pk=customer.pk)
        remote_subscriptions = client.v1.subscriptions.list(
            {"customer": customer.provider_customer_id, "status": "all", "limit": 10}
        )
        for remote_subscription in remote_subscriptions.data:
            if _value(remote_subscription, "status") in Subscription.CHECKOUT_BLOCKING_STATUSES:
                sync_subscription(remote_subscription)
                existing_subscription = True
                break

        if not existing_subscription:
            open_sessions = client.v1.checkout.sessions.list(
                {"customer": customer.provider_customer_id, "status": "open", "limit": 10}
            )
            for open_session in open_sessions.data:
                metadata = _value(open_session, "metadata", {}) or {}
                if _value(open_session, "mode") == "subscription" and _value(metadata, "anbloq_plan") == plan_metadata:
                    return open_session

            params = {
                "mode": "subscription",
                "customer": customer.provider_customer_id,
                "client_reference_id": str(request.user.pk),
                "line_items": [{"price": price_id, "quantity": 1}],
                "success_url": _absolute_url(request, "billing:premium") + "?checkout=success",
                "cancel_url": _absolute_url(request, "billing:premium") + "?checkout=canceled",
                "locale": "auto",
                "metadata": {
                    "anbloq_user_id": str(request.user.pk),
                    "anbloq_plan": plan_metadata,
                },
                "subscription_data": {
                    "metadata": {
                        "anbloq_user_id": str(request.user.pk),
                        "anbloq_plan": plan_metadata,
                    }
                },
                # Stripe's own button reads "Subscribe"; this line states that it is a paid order.
                "custom_text": {
                    "submit": {
                        "message": _(
                            "By clicking the button you place a paid order for a monthly subscription "
                            "(prices include VAT). You can cancel at any time with effect from the end "
                            "of the paid month."
                        )
                    }
                },
            }
            if settings.STRIPE_AUTOMATIC_TAX:
                params["automatic_tax"] = {"enabled": True}
                params["customer_update"] = {"address": "auto"}
                params["tax_id_collection"] = {"enabled": True}

            return client.v1.checkout.sessions.create(params)

    if existing_subscription:
        raise ExistingSubscriptionError


def create_portal_session(request, customer):
    return get_stripe_client().v1.billing_portal.sessions.create(
        {
            "customer": customer.provider_customer_id,
            "return_url": _absolute_url(request, "settings") + "#subscriptions",
        }
    )


def _refund_payment_details(invoice_payment):
    payment = _value(invoice_payment, "payment", {}) or {}
    payment_type = _value(payment, "type", "")
    if payment_type == "payment_intent":
        payment_id = _object_id(_value(payment, "payment_intent"))
        return "payment_intent", payment_id
    if payment_type == "charge":
        payment_id = _object_id(_value(payment, "charge"))
        return "charge", payment_id
    return "", ""


def sync_refund(
    refund_data,
    *,
    subscription=None,
    invoice_id="",
    payment_id="",
    initiated_by=None,
):
    provider_refund_id = _object_id(refund_data)
    if not provider_refund_id:
        logger.warning("Stripe refund event is missing a refund ID.")
        return None

    metadata = _value(refund_data, "metadata", {}) or {}
    existing = SubscriptionRefund.objects.filter(
        provider_refund_id=provider_refund_id
    ).first()
    if subscription is None and existing:
        subscription = existing.subscription
    if subscription is None:
        local_subscription_id = _value(metadata, "anbloq_subscription_id", "")
        provider_subscription_id = _value(metadata, "stripe_subscription_id", "")
        if local_subscription_id:
            subscription = Subscription.objects.filter(
                pk=local_subscription_id
            ).first()
        elif provider_subscription_id:
            subscription = Subscription.objects.filter(
                provider_subscription_id=provider_subscription_id
            ).first()
    if subscription is None:
        logger.info("Ignoring Stripe refund %s for an unknown subscription.", provider_refund_id)
        return None

    invoice_id = invoice_id or _value(metadata, "stripe_invoice_id", "")
    payment_id = (
        payment_id
        or _object_id(_value(refund_data, "payment_intent"))
        or _object_id(_value(refund_data, "charge"))
    )
    if not invoice_id or not payment_id:
        logger.warning(
            "Stripe refund %s is missing its invoice or payment mapping.",
            provider_refund_id,
        )
        return None

    values = {
        "subscription": subscription,
        "provider_invoice_id": invoice_id,
        "provider_payment_id": payment_id,
        "amount": int(_value(refund_data, "amount", 0) or 0),
        "currency": str(_value(refund_data, "currency", "") or "").lower(),
        "status": _value(refund_data, "status", SubscriptionRefund.Status.PENDING),
        "reason": _value(refund_data, "reason", "") or "",
    }
    if initiated_by is not None:
        values["initiated_by"] = initiated_by

    refund, was_created = SubscriptionRefund.objects.update_or_create(
        provider_refund_id=provider_refund_id,
        defaults=values,
    )
    return refund


def cancel_and_refund_latest_invoice(subscription, *, initiated_by=None):
    client = get_stripe_client()
    remote_subscription = client.v1.subscriptions.retrieve(
        subscription.provider_subscription_id
    )
    remote_customer_id = _object_id(_value(remote_subscription, "customer"))
    if remote_customer_id != subscription.customer.provider_customer_id:
        raise RefundUnavailableError(_("The Stripe subscription customer does not match."))

    paid_invoices = client.v1.invoices.list(
        {
            "subscription": subscription.provider_subscription_id,
            "status": "paid",
            "limit": 1,
        }
    )
    if not paid_invoices.data:
        raise RefundUnavailableError(
            _("No paid subscription invoice is available to refund.")
        )

    invoice_id = _object_id(paid_invoices.data[0])
    invoice_payments = client.v1.invoice_payments.list(
        {
            "invoice": invoice_id,
            "status": "paid",
            "limit": 100,
        }
    )
    refundable_payments = []
    for invoice_payment in invoice_payments.data:
        payment_param, payment_id = _refund_payment_details(invoice_payment)
        if payment_param and payment_id:
            refundable_payments.append(
                (invoice_payment, payment_param, payment_id)
            )
    if not refundable_payments:
        raise RefundUnavailableError(
            _("The latest paid invoice has no refundable payment.")
        )

    if _value(remote_subscription, "status") != Subscription.Status.CANCELED:
        remote_subscription = client.v1.subscriptions.cancel(
            subscription.provider_subscription_id,
            {
                "invoice_now": False,
                "prorate": False,
                "cancellation_details": {
                    "comment": "Latest paid invoice refunded by Anbloq staff.",
                },
            },
            {
                "idempotency_key": (
                    f"anbloq-cancel-for-refund-{subscription.provider_subscription_id}"
                )
            },
        )
    sync_subscription(remote_subscription)

    refund_records = []
    for invoice_payment, payment_param, payment_id in refundable_payments:
        existing = SubscriptionRefund.objects.filter(
            provider_invoice_id=invoice_id,
            provider_payment_id=payment_id,
        ).exclude(
            status__in={
                SubscriptionRefund.Status.FAILED,
                SubscriptionRefund.Status.CANCELED,
            }
        ).first()
        if existing:
            refund_records.append(existing)
            continue

        invoice_payment_id = _object_id(invoice_payment)
        refund_data = client.v1.refunds.create(
            {
                payment_param: payment_id,
                "reason": "requested_by_customer",
                "metadata": {
                    "anbloq_subscription_id": str(subscription.pk),
                    "anbloq_user_id": str(subscription.customer.user_id),
                    "stripe_subscription_id": subscription.provider_subscription_id,
                    "stripe_invoice_id": invoice_id,
                },
            },
            {
                "idempotency_key": (
                    f"anbloq-full-refund-{invoice_payment_id or payment_id}"
                )
            },
        )
        refund = sync_refund(
            refund_data,
            subscription=subscription,
            invoice_id=invoice_id,
            payment_id=payment_id,
            initiated_by=initiated_by,
        )
        if refund:
            refund_records.append(refund)

    if not refund_records:
        raise RefundUnavailableError(_("Stripe did not return a trackable refund."))
    return refund_records


def _value(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _object_id(obj):
    if isinstance(obj, str):
        return obj
    return _value(obj, "id", "") or ""


def _subscription_price_id(subscription):
    items = _value(_value(subscription, "items", {}), "data", []) or []
    if not items:
        return ""
    return _object_id(_value(items[0], "price", ""))


def _subscription_period_end(subscription):
    timestamp = _value(subscription, "current_period_end")
    if not timestamp:
        items = _value(_value(subscription, "items", {}), "data", []) or []
        item_ends = [_value(item, "current_period_end") for item in items]
        timestamp = max((value for value in item_ends if value), default=None)
    if not timestamp:
        return None
    return datetime.fromtimestamp(int(timestamp), tz=datetime_timezone.utc)


METADATA_PLAN_LOOKUP = {value: key for key, value in PLAN_METADATA.items()}


def _subscription_plan(subscription, price_id):
    metadata = _value(subscription, "metadata", {}) or {}
    plan_from_metadata = METADATA_PLAN_LOOKUP.get(_value(metadata, "anbloq_plan", ""))
    if plan_from_metadata is not None:
        return plan_from_metadata

    # Fallback for subscriptions created without anbloq_plan metadata (e.g. set
    # up directly in the Stripe dashboard). This breaks if the Stripe price is
    # ever swapped for a new price ID without updating the subscription, so
    # prefer relying on the metadata above whenever possible.
    for plan, setting_name in PLAN_PRICE_SETTINGS.items():
        configured_price_id = getattr(settings, setting_name, "")
        if configured_price_id and price_id == configured_price_id:
            return plan
    return Subscription.Plan.UNKNOWN


def sync_subscription(subscription_data):
    customer_id = _object_id(_value(subscription_data, "customer"))
    provider_subscription_id = _object_id(subscription_data)
    if not customer_id or not provider_subscription_id:
        logger.warning("Stripe subscription event is missing a customer or subscription ID.")
        return False

    try:
        customer = BillingCustomer.objects.get(provider_customer_id=customer_id)
    except BillingCustomer.DoesNotExist:
        logger.info("Ignoring Stripe subscription for unknown customer %s", customer_id)
        return False

    price_id = _subscription_price_id(subscription_data)
    Subscription.objects.update_or_create(
        customer=customer,
        defaults={
            "plan": _subscription_plan(subscription_data, price_id),
            "provider_subscription_id": provider_subscription_id,
            "price_id": price_id,
            "status": _value(subscription_data, "status", Subscription.Status.INCOMPLETE),
            "current_period_end": _subscription_period_end(subscription_data),
            "cancel_at_period_end": bool(_value(subscription_data, "cancel_at_period_end", False)),
        },
    )
    return True


def process_webhook_event(event):
    event_id = _object_id(event)
    event_type = _value(event, "type", "")
    if not event_id or not event_type:
        raise ValueError("Stripe event is missing an ID or type.")

    try:
        with transaction.atomic():
            WebhookEvent.objects.create(
                provider_event_id=event_id,
                event_type=event_type,
                livemode=bool(_value(event, "livemode", False)),
            )
    except IntegrityError:
        pass

    with transaction.atomic():
        stored_event = WebhookEvent.objects.select_for_update().get(provider_event_id=event_id)
        if stored_event.processed_at:
            return False

        if event_type in {
            "customer.subscription.created",
            "customer.subscription.updated",
            "customer.subscription.deleted",
        }:
            event_data = _value(_value(event, "data", {}), "object", {})
            sync_subscription(event_data)
        elif event_type in {
            "refund.created",
            "refund.updated",
            "refund.failed",
        }:
            event_data = _value(_value(event, "data", {}), "object", {})
            sync_refund(event_data)

        stored_event.processed_at = timezone.now()
        stored_event.save(update_fields=("processed_at",))
    return True


def cancel_subscription_at_period_end(subscription):
    """Stop renewal in Stripe; access continues until the paid period ends."""
    get_stripe_client().v1.subscriptions.update(
        subscription.provider_subscription_id,
        {"cancel_at_period_end": True},
    )
    subscription.cancel_at_period_end = True
    subscription.save(update_fields=["cancel_at_period_end", "updated_at"])
