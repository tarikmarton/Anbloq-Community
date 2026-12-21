from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class BillingCustomer(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="billing_customer",
        verbose_name=_("user"),
    )
    provider_customer_id = models.CharField(_("Stripe customer ID"), max_length=255, unique=True)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("billing customer")
        verbose_name_plural = _("billing customers")

    def __str__(self):
        return f"{self.user.get_username()} ({self.provider_customer_id})"


class Subscription(models.Model):
    class Plan(models.TextChoices):
        UNKNOWN = "unknown", _("Unknown")
        BADGE = "badge", _("Badge")
        PREMIUM = "premium", _("Premium")

    class Status(models.TextChoices):
        INCOMPLETE = "incomplete", _("Incomplete")
        INCOMPLETE_EXPIRED = "incomplete_expired", _("Incomplete and expired")
        TRIALING = "trialing", _("Trialing")
        ACTIVE = "active", _("Active")
        PAST_DUE = "past_due", _("Past due")
        CANCELED = "canceled", _("Canceled")
        UNPAID = "unpaid", _("Unpaid")
        PAUSED = "paused", _("Paused")

    PREMIUM_STATUSES = {Status.ACTIVE, Status.TRIALING}
    CHECKOUT_BLOCKING_STATUSES = {
        Status.INCOMPLETE,
        Status.TRIALING,
        Status.ACTIVE,
        Status.PAST_DUE,
        Status.UNPAID,
        Status.PAUSED,
    }

    customer = models.OneToOneField(
        BillingCustomer,
        on_delete=models.CASCADE,
        related_name="subscription",
        verbose_name=_("customer"),
    )
    plan = models.CharField(_("plan"), max_length=16, choices=Plan.choices, default=Plan.PREMIUM)
    provider_subscription_id = models.CharField(_("Stripe subscription ID"), max_length=255, unique=True)
    price_id = models.CharField(_("Stripe price ID"), max_length=255, blank=True)
    status = models.CharField(_("status"), max_length=32, choices=Status.choices)
    current_period_end = models.DateTimeField(_("current period end"), blank=True, null=True)
    cancel_at_period_end = models.BooleanField(_("cancel at period end"), default=False)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("subscription")
        verbose_name_plural = _("subscriptions")
        permissions = (
            ("refund_subscription", _("Can refund subscription payments")),
        )

    @property
    def grants_premium(self):
        return self.plan == self.Plan.PREMIUM and self.status in self.PREMIUM_STATUSES

    @property
    def grants_badge(self):
        return self.plan in {self.Plan.BADGE, self.Plan.PREMIUM} and self.status in self.PREMIUM_STATUSES

    @property
    def blocks_new_checkout(self):
        return self.status in self.CHECKOUT_BLOCKING_STATUSES

    def __str__(self):
        return f"{self.customer.user.get_username()} ({self.status})"


class SubscriptionRefund(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", _("Pending")
        REQUIRES_ACTION = "requires_action", _("Requires action")
        SUCCEEDED = "succeeded", _("Succeeded")
        FAILED = "failed", _("Failed")
        CANCELED = "canceled", _("Canceled")

    subscription = models.ForeignKey(
        Subscription,
        on_delete=models.PROTECT,
        related_name="refunds",
        verbose_name=_("subscription"),
    )
    initiated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="initiated_subscription_refunds",
        verbose_name=_("initiated by"),
        blank=True,
        null=True,
    )
    provider_refund_id = models.CharField(
        _("Stripe refund ID"),
        max_length=255,
        unique=True,
    )
    provider_invoice_id = models.CharField(
        _("Stripe invoice ID"),
        max_length=255,
        db_index=True,
    )
    provider_payment_id = models.CharField(
        _("Stripe payment ID"),
        max_length=255,
    )
    amount = models.PositiveBigIntegerField(_("amount"))
    currency = models.CharField(_("currency"), max_length=3)
    status = models.CharField(
        _("status"),
        max_length=32,
        choices=Status.choices,
        default=Status.PENDING,
    )
    reason = models.CharField(_("reason"), max_length=64, blank=True)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("subscription refund")
        verbose_name_plural = _("subscription refunds")
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("provider_invoice_id", "provider_payment_id"),
                name="unique_subscription_invoice_payment_refund",
            )
        ]

    def __str__(self):
        return f"{self.provider_refund_id} ({self.status})"


class WebhookEvent(models.Model):
    provider_event_id = models.CharField(_("Stripe event ID"), max_length=255, unique=True)
    event_type = models.CharField(_("event type"), max_length=120)
    livemode = models.BooleanField(_("live mode"), default=False)
    received_at = models.DateTimeField(_("received at"), auto_now_add=True)
    processed_at = models.DateTimeField(_("processed at"), blank=True, null=True)

    class Meta:
        verbose_name = _("webhook event")
        verbose_name_plural = _("webhook events")
        ordering = ("-received_at",)

    def __str__(self):
        return f"{self.event_type}: {self.provider_event_id}"


class CancellationRequest(models.Model):
    """A cancellation declared through "Cancel contracts here" (section 312k BGB)."""

    class Contract(models.TextChoices):
        BADGE = "badge", _("Anbloq Badge")
        PREMIUM = "premium", _("Anbloq Premium")

    class Kind(models.TextChoices):
        ORDINARY = "ordinary", _("Ordinary cancellation")
        EXTRAORDINARY = "extraordinary", _("Extraordinary cancellation for good cause")

    class Timing(models.TextChoices):
        NEXT_POSSIBLE = "next_possible", _("At the next possible date")
        DATE = "date", _("On a specific date")

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="cancellation_requests",
        verbose_name=_("user"),
        blank=True,
        null=True,
    )
    name = models.CharField(_("name"), max_length=160)
    email = models.EmailField(_("email for the confirmation"))
    username = models.CharField(_("Anbloq username"), max_length=150, blank=True)
    contract = models.CharField(_("contract"), max_length=16, choices=Contract.choices)
    kind = models.CharField(_("type of cancellation"), max_length=16, choices=Kind.choices)
    reason = models.TextField(_("reason for extraordinary cancellation"), blank=True)
    timing = models.CharField(_("cancellation date"), max_length=16, choices=Timing.choices)
    requested_date = models.DateField(_("requested date"), blank=True, null=True)
    confirmation_failed = models.BooleanField(_("confirmation failed"), default=False)
    processed_automatically = models.BooleanField(_("processed automatically"), default=False)
    processed_at = models.DateTimeField(_("processed at"), blank=True, null=True)
    note = models.TextField(_("internal note"), blank=True)
    created_at = models.DateTimeField(_("received at"), auto_now_add=True)

    class Meta:
        verbose_name = _("cancellation request")
        verbose_name_plural = _("cancellation requests")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_contract_display()} · {self.email} · {self.created_at:%Y-%m-%d %H:%M}"


class WithdrawalRequest(models.Model):
    """Receipt of a withdrawal declaration. Staff verify the contract before refunding."""

    name = models.CharField(_("name"), max_length=160)
    contract = models.CharField(_("contract"), max_length=500)
    email = models.EmailField(_("email for the confirmation"))
    created_at = models.DateTimeField(_("received at"), auto_now_add=True)
    confirmation_failed = models.BooleanField(_("confirmation failed"), default=False)
    processed_at = models.DateTimeField(_("processed at"), blank=True, null=True)
    note = models.TextField(_("internal note"), blank=True)

    class Meta:
        verbose_name = _("withdrawal request")
        verbose_name_plural = _("withdrawal requests")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.email} · {self.created_at:%Y-%m-%d %H:%M}"
