from django.core.management.base import BaseCommand

from billing.models import Subscription
from billing.services import BillingConfigurationError, get_stripe_client, sync_subscription


class Command(BaseCommand):
    help = (
        "Refetch every stored subscription from Stripe and resync its plan/status. "
        "Use this after changing a STRIPE_PRICE_*_MONTHLY value so subscriptions "
        "created under an older price ID are re-evaluated instead of waiting for "
        "the next Stripe webhook."
    )

    def handle(self, *args, **options):
        try:
            client = get_stripe_client()
        except BillingConfigurationError as exc:
            self.stderr.write(self.style.ERROR(str(exc)))
            return

        subscriptions = Subscription.objects.select_related("customer__user").all()
        if not subscriptions:
            self.stdout.write("No stored subscriptions to resync.")
            return

        updated = 0
        for subscription in subscriptions:
            remote_subscription = client.v1.subscriptions.retrieve(
                subscription.provider_subscription_id
            )
            before_plan, before_status = subscription.plan, subscription.status
            sync_subscription(remote_subscription)
            subscription.refresh_from_db()
            if (subscription.plan, subscription.status) != (before_plan, before_status):
                updated += 1
                self.stdout.write(
                    f"{subscription.customer.user.get_username()}: "
                    f"{before_plan}/{before_status} -> {subscription.plan}/{subscription.status}"
                )

        self.stdout.write(self.style.SUCCESS(f"Resynced {len(subscriptions)} subscription(s), {updated} changed."))
