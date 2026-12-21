from logging import getLogger

from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.core.exceptions import PermissionDenied
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.translation import gettext, gettext_lazy as _, ngettext

from .models import (
    BillingCustomer,
    CancellationRequest,
    Subscription,
    SubscriptionRefund,
    WebhookEvent,
    WithdrawalRequest,
)
from .services import RefundUnavailableError, cancel_and_refund_latest_invoice


logger = getLogger(__name__)


@admin.register(BillingCustomer)
class BillingCustomerAdmin(admin.ModelAdmin):
    list_display = ("user", "provider_customer_id", "created_at", "updated_at")
    search_fields = ("user__username", "user__email", "provider_customer_id")
    autocomplete_fields = ("user",)


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = (
        "customer",
        "plan",
        "status",
        "price_id",
        "current_period_end",
        "cancel_at_period_end",
        "updated_at",
    )
    list_filter = ("plan", "status", "cancel_at_period_end")
    search_fields = (
        "customer__user__username",
        "customer__provider_customer_id",
        "provider_subscription_id",
    )
    readonly_fields = ("created_at", "updated_at")
    actions = ("cancel_and_refund_latest_payment",)

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not request.user.has_perm("billing.refund_subscription"):
            actions.pop("cancel_and_refund_latest_payment", None)
        return actions

    @admin.action(description=_("Cancel and fully refund latest paid invoice"))
    def cancel_and_refund_latest_payment(self, request, queryset):
        if not request.user.has_perm("billing.refund_subscription"):
            raise PermissionDenied

        queryset = queryset.select_related("customer", "customer__user")
        if request.POST.get("confirm_refund") != "yes":
            context = {
                **self.admin_site.each_context(request),
                "title": gettext("Confirm subscription refunds"),
                "queryset": queryset,
                "opts": self.model._meta,
                "action_checkbox_name": helpers.ACTION_CHECKBOX_NAME,
                "action_name": "cancel_and_refund_latest_payment",
                "select_across": request.POST.get("select_across", "0"),
                "changelist_url": reverse("admin:billing_subscription_changelist"),
            }
            return TemplateResponse(
                request,
                "admin/billing/subscription/cancel_and_refund_confirmation.html",
                context,
            )

        refunded_subscriptions = 0
        for subscription in queryset:
            try:
                cancel_and_refund_latest_invoice(
                    subscription,
                    initiated_by=request.user,
                )
            except RefundUnavailableError as exc:
                self.message_user(
                    request,
                    gettext("Could not refund %(subscription)s: %(reason)s")
                    % {"subscription": subscription, "reason": exc},
                    level=messages.ERROR,
                )
            except Exception:
                logger.exception(
                    "Stripe refund failed for subscription %s",
                    subscription.provider_subscription_id,
                )
                self.message_user(
                    request,
                    gettext(
                        "Stripe could not complete the refund for %(subscription)s. "
                        "Check the Stripe Dashboard before retrying."
                    )
                    % {"subscription": subscription},
                    level=messages.ERROR,
                )
            else:
                refunded_subscriptions += 1

        if refunded_subscriptions:
            self.message_user(
                request,
                ngettext(
                    "Canceled and refunded %(count)d subscription.",
                    "Canceled and refunded %(count)d subscriptions.",
                    refunded_subscriptions,
                )
                % {"count": refunded_subscriptions},
                level=messages.SUCCESS,
            )


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = ("event_type", "provider_event_id", "livemode", "received_at", "processed_at")
    list_filter = ("event_type", "livemode", "received_at")
    search_fields = ("provider_event_id", "event_type")
    readonly_fields = ("provider_event_id", "event_type", "livemode", "received_at", "processed_at")


@admin.register(SubscriptionRefund)
class SubscriptionRefundAdmin(admin.ModelAdmin):
    list_display = (
        "provider_refund_id",
        "subscription",
        "amount",
        "currency",
        "status",
        "initiated_by",
        "created_at",
    )
    list_filter = ("status", "currency", "created_at")
    search_fields = (
        "provider_refund_id",
        "provider_invoice_id",
        "provider_payment_id",
        "subscription__customer__user__username",
    )
    readonly_fields = (
        "subscription",
        "initiated_by",
        "provider_refund_id",
        "provider_invoice_id",
        "provider_payment_id",
        "amount",
        "currency",
        "status",
        "reason",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CancellationRequest)
class CancellationRequestAdmin(admin.ModelAdmin):
    list_display = ("created_at", "contract", "kind", "email", "user", "confirmation_failed", "processed_at")
    list_filter = ("contract", "kind", "confirmation_failed", "processed_automatically", "processed_at")
    search_fields = ("email", "name", "username")
    readonly_fields = (
        "created_at", "user", "name", "email", "username", "contract", "kind", "reason",
        "timing", "requested_date", "processed_automatically",
    )

    def has_add_permission(self, request):
        return False


@admin.register(WithdrawalRequest)
class WithdrawalRequestAdmin(admin.ModelAdmin):
    list_display = ("created_at", "email", "confirmation_failed", "processed_at")
    list_filter = ("confirmation_failed", "processed_at")
    search_fields = ("email", "name", "contract")
    readonly_fields = ("created_at", "name", "email", "contract")

    def has_add_permission(self, request):
        return False
