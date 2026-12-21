import hmac
import json
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.conf import settings
from django.contrib import admin
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.management import CommandError, call_command
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from .entitlements import user_has_badge, user_has_premium
from .models import (
    BillingCustomer,
    Subscription,
    SubscriptionRefund,
    WebhookEvent,
)
from .services import (
    BillingConfigurationError,
    ExistingSubscriptionError,
    RefundUnavailableError,
    cancel_and_refund_latest_invoice,
    create_checkout_session,
    process_webhook_event,
)


class PremiumEntitlementTests(TestCase):
    def test_superuser_has_premium_without_subscription(self):
        superuser = User.objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="test-pass-123",
        )

        self.assertTrue(user_has_premium(superuser))
        self.assertTrue(user_has_badge(superuser))

    def test_regular_user_without_subscription_has_no_premium(self):
        user = User.objects.create_user(username="reader", password="test-pass-123")

        self.assertFalse(user_has_premium(user))
        self.assertFalse(user_has_badge(user))

    def test_badge_plan_does_not_grant_premium_tools(self):
        user = User.objects.create_user(username="verified", password="test-pass-123")
        customer = BillingCustomer.objects.create(user=user, provider_customer_id="cus_verified")
        Subscription.objects.create(
            customer=customer,
            plan=Subscription.Plan.BADGE,
            provider_subscription_id="sub_verified",
            status=Subscription.Status.ACTIVE,
        )

        self.assertTrue(user_has_badge(user))
        self.assertFalse(user_has_premium(user))


class EnsureSuperuserCommandTests(TestCase):
    credentials = {
        "ANBLOQ_SUPERUSER_USERNAME": "beta_admin",
        "ANBLOQ_SUPERUSER_EMAIL": "beta-admin@example.com",
        "ANBLOQ_SUPERUSER_PASSWORD": "Beta-Admin-Password-8347!",
    }

    @patch.dict("os.environ", credentials, clear=False)
    def test_command_creates_superuser_with_configured_credentials(self):
        call_command("ensure_superuser")

        user = User.objects.get(username="beta_admin")
        self.assertTrue(user.is_active)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.check_password(self.credentials["ANBLOQ_SUPERUSER_PASSWORD"]))

    @patch.dict("os.environ", credentials, clear=False)
    def test_command_updates_existing_user_and_password(self):
        user = User.objects.create_user(username="beta_admin", password="old-password-123")

        call_command("ensure_superuser")

        user.refresh_from_db()
        self.assertEqual(user.email, self.credentials["ANBLOQ_SUPERUSER_EMAIL"])
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.check_password(self.credentials["ANBLOQ_SUPERUSER_PASSWORD"]))

    @patch.dict(
        "os.environ",
        {
            "ANBLOQ_SUPERUSER_USERNAME": "beta_admin",
            "ANBLOQ_SUPERUSER_EMAIL": "",
            "ANBLOQ_SUPERUSER_PASSWORD": "",
        },
        clear=False,
    )
    def test_command_rejects_partial_configuration(self):
        with self.assertRaises(CommandError):
            call_command("ensure_superuser")


@override_settings(
    STRIPE_SECRET_KEY="sk_test", STRIPE_WEBHOOK_SECRET="whsec_test",
    STRIPE_PRICE_PREMIUM_MONTHLY="price_premium",
)
class SalesPauseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="reader")

    @patch("billing.views.create_checkout_session")
    def test_no_sales_even_with_stripe_configured(self, checkout):
        for route in ("home", "about", "register", "legal", "imprint"):
            self.assertNotContains(self.client.get(reverse(route)), reverse("billing:premium"))
        self.assertEqual(self.client.get(reverse("billing:premium")).status_code, 404)
        self.client.force_login(self.user)
        for route in ("home", "settings", "edit_profile", "library:index"):
            response = self.client.get(reverse(route))
            self.assertNotContains(response, reverse("billing:premium"))
            self.assertNotContains(response, reverse("billing:checkout"))
            self.assertNotContains(response, "Premium")
        self.assertEqual(self.client.get(reverse("billing:premium")).status_code, 404)
        response = self.client.post(reverse("billing:checkout"), {"plan": "premium"})
        self.assertEqual(response.status_code, 404)
        checkout.assert_not_called()

    @patch("billing.services.get_stripe_client")
    def test_service_cannot_reuse_or_create_sessions(self, stripe):
        request = RequestFactory().post(reverse("billing:checkout"))
        request.user = self.user
        with self.assertRaises(BillingConfigurationError):
            create_checkout_session(request)
        stripe.assert_not_called()

    def test_returning_customer_is_sent_to_management(self):
        BillingCustomer.objects.create(user=self.user, provider_customer_id="cus_returning")
        self.client.force_login(self.user)
        self.assertRedirects(
            self.client.get(reverse("billing:premium") + "?checkout=success"),
            reverse("settings", fragment="subscriptions"),
        )


@override_settings(PREMIUM_SALES_ENABLED=True)
class PremiumPageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="archivist",
            email="archivist@example.com",
            password="test-pass-123",
        )

    def test_premium_page_is_public_and_explains_no_influence(self):
        response = self.client.get(reverse("billing:premium"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Choose your subscription")
        self.assertNotContains(response, "€4")
        self.assertContains(response, "€12")
        self.assertNotContains(response, "Anbloq Badge")
        self.assertContains(response, "Log in to choose Premium")
        self.assertContains(response, "Animated GIF profile picture and banner")
        self.assertContains(response, "Custom name color")
        self.assertNotContains(response, "Premium themes")
        self.assertNotContains(response, "research notes, themes")
        self.assertNotContains(response, 'class="premium-principles"')
        self.assertNotContains(response, "Anbloq AI")

    def test_premium_page_is_translated_to_german(self):
        response = self.client.get(reverse("billing:premium"), HTTP_ACCEPT_LANGUAGE="de")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Wähle dein Abonnement")
        self.assertNotContains(response, "Zum Badge-Abo anmelden")
        self.assertContains(response, "Zum Premium-Abo anmelden")
        self.assertContains(response, "Animiertes GIF als Profilbild und Banner")
        self.assertContains(response, "Eigene Namensfarbe")
        self.assertNotContains(response, "Premium-Themes")

    def test_checkout_requires_login(self):
        response = self.client.post(reverse("billing:checkout"), {"plan": "premium"})

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    @patch("billing.views.create_checkout_session")
    def test_checkout_redirects_to_provider_session(self, create_session):
        create_session.return_value = SimpleNamespace(url="https://checkout.stripe.test/session")
        self.client.force_login(self.user)

        response = self.client.post(reverse("billing:checkout"), {"plan": "premium"})

        self.assertRedirects(response, "https://checkout.stripe.test/session", fetch_redirect_response=False)
        create_session.assert_called_once_with(response.wsgi_request, Subscription.Plan.PREMIUM)

    @patch("billing.views.create_checkout_session")
    def test_checkout_rejects_unknown_plan(self, create_session):
        self.client.force_login(self.user)

        response = self.client.post(reverse("billing:checkout"), {"plan": "price_attacker"})

        self.assertEqual(response.status_code, 400)
        create_session.assert_not_called()

    @override_settings(
        STRIPE_SECRET_KEY="sk_test_key",
        STRIPE_WEBHOOK_SECRET="whsec_test",
        STRIPE_PRICE_BADGE_MONTHLY="price_badge",
        STRIPE_PRICE_PREMIUM_MONTHLY="price_monthly",
    )
    @patch("billing.views.create_checkout_session")
    def test_retired_badge_plan_cannot_start_checkout(self, create_session):
        self.client.force_login(self.user)

        page = self.client.get(reverse("billing:premium"))
        self.assertContains(page, 'name="plan" value="premium"')
        self.assertNotContains(page, 'name="plan" value="badge"')

        response = self.client.post(reverse("billing:checkout"), {"plan": "badge"})

        self.assertEqual(response.status_code, 400)
        create_session.assert_not_called()

    @patch("billing.views.create_checkout_session")
    def test_existing_badge_subscription_can_be_managed_and_blocks_duplicate_checkout(self, create_session):
        customer = BillingCustomer.objects.create(user=self.user, provider_customer_id="cus_active")
        Subscription.objects.create(
            customer=customer,
            provider_subscription_id="sub_active",
            price_id="price_badge",
            plan=Subscription.Plan.BADGE,
            status=Subscription.Status.ACTIVE,
        )
        self.client.force_login(self.user)

        page = self.client.get(reverse("billing:premium"))
        self.assertContains(page, f'action="{reverse("billing:portal")}"')
        self.assertContains(page, "Manage Badge subscription")
        self.assertNotContains(page, "Change to Premium")

        response = self.client.post(reverse("billing:checkout"), {"plan": "premium"})

        self.assertRedirects(response, reverse("billing:premium"))
        create_session.assert_not_called()

    @patch("billing.views.create_portal_session")
    def test_customer_can_open_billing_portal(self, create_session):
        customer = BillingCustomer.objects.create(user=self.user, provider_customer_id="cus_portal")
        create_session.return_value = SimpleNamespace(url="https://billing.stripe.test/session")
        self.client.force_login(self.user)

        response = self.client.post(reverse("billing:portal"))

        self.assertRedirects(response, "https://billing.stripe.test/session", fetch_redirect_response=False)
        create_session.assert_called_once_with(response.wsgi_request, customer)

    def test_unconfigured_billing_is_reported_without_exposing_checkout(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("billing:premium"))

        self.assertContains(response, "The Premium plan is not configured yet.")
        self.assertNotContains(response, reverse("billing:checkout"))


@override_settings(PREMIUM_SALES_ENABLED=True)
class CheckoutServiceTests(TestCase):
    @override_settings(
        STRIPE_SECRET_KEY="sk_test_key",
        STRIPE_WEBHOOK_SECRET="",
        STRIPE_PRICE_PREMIUM_MONTHLY="price_server_controlled",
    )
    def test_checkout_fails_closed_without_webhook_configuration(self):
        user = User.objects.create_user(username="closed", password="test-pass-123")
        request = RequestFactory().post(reverse("billing:checkout"))
        request.user = user

        with self.assertRaises(BillingConfigurationError):
            create_checkout_session(request)

    @override_settings(
        STRIPE_SECRET_KEY="sk_test_key",
        STRIPE_WEBHOOK_SECRET="whsec_test",
        STRIPE_PRICE_PREMIUM_MONTHLY="price_server_controlled",
        STRIPE_AUTOMATIC_TAX=True,
        ALLOWED_HOSTS=["testserver"],
    )
    @patch("billing.services.get_stripe_client")
    @patch("billing.services.get_or_create_billing_customer")
    def test_checkout_uses_server_side_price_and_user_mapping(self, get_customer, get_client):
        user = User.objects.create_user(username="reader", password="test-pass-123")
        customer = BillingCustomer.objects.create(user=user, provider_customer_id="cus_reader")
        get_customer.return_value = customer
        stripe_client = Mock()
        stripe_client.v1.subscriptions.list.return_value = SimpleNamespace(data=[])
        stripe_client.v1.checkout.sessions.list.return_value = SimpleNamespace(data=[])
        stripe_client.v1.checkout.sessions.create.return_value = SimpleNamespace(url="https://checkout.test")
        get_client.return_value = stripe_client
        request = RequestFactory().post(reverse("billing:checkout"), {"price": "price_attacker"})
        request.user = user

        create_checkout_session(request, Subscription.Plan.PREMIUM)

        params = stripe_client.v1.checkout.sessions.create.call_args.args[0]
        self.assertEqual(params["customer"], "cus_reader")
        self.assertEqual(params["line_items"], [{"price": "price_server_controlled", "quantity": 1}])
        self.assertEqual(params["client_reference_id"], str(user.pk))
        self.assertEqual(params["metadata"]["anbloq_plan"], "premium_monthly")
        self.assertEqual(params["subscription_data"]["metadata"]["anbloq_plan"], "premium_monthly")
        self.assertNotIn("terms_accepted_at", params["metadata"])
        self.assertNotIn("terms_accepted_at", params["subscription_data"]["metadata"])
        self.assertEqual(params["automatic_tax"], {"enabled": True})
        self.assertEqual(params["customer_update"], {"address": "auto"})
        self.assertEqual(params["tax_id_collection"], {"enabled": True})

    @override_settings(
        STRIPE_SECRET_KEY="sk_test_key",
        STRIPE_WEBHOOK_SECRET="whsec_test",
        STRIPE_PRICE_PREMIUM_MONTHLY="price_server_controlled",
        STRIPE_AUTOMATIC_TAX=False,
        ALLOWED_HOSTS=["testserver"],
    )
    @patch("billing.services.get_stripe_client")
    @patch("billing.services.get_or_create_billing_customer")
    def test_open_checkout_session_is_reused(self, get_customer, get_client):
        user = User.objects.create_user(username="returning", password="test-pass-123")
        customer = BillingCustomer.objects.create(user=user, provider_customer_id="cus_returning")
        get_customer.return_value = customer
        open_session = SimpleNamespace(
            id="cs_open",
            url="https://checkout.test/existing",
            mode="subscription",
            metadata={"anbloq_plan": "premium_monthly"},
        )
        stripe_client = Mock()
        stripe_client.v1.subscriptions.list.return_value = SimpleNamespace(data=[])
        stripe_client.v1.checkout.sessions.list.return_value = SimpleNamespace(data=[open_session])
        get_client.return_value = stripe_client
        request = RequestFactory().post(reverse("billing:checkout"))
        request.user = user

        session = create_checkout_session(request)

        self.assertIs(session, open_session)
        stripe_client.v1.checkout.sessions.create.assert_not_called()

    @override_settings(
        STRIPE_SECRET_KEY="sk_test_key",
        STRIPE_WEBHOOK_SECRET="whsec_test",
        STRIPE_PRICE_PREMIUM_MONTHLY="price_server_controlled",
        STRIPE_AUTOMATIC_TAX=False,
        ALLOWED_HOSTS=["testserver"],
    )
    @patch("billing.services.get_stripe_client")
    @patch("billing.services.get_or_create_billing_customer")
    def test_remote_active_subscription_blocks_new_checkout(self, get_customer, get_client):
        user = User.objects.create_user(username="remote-active", password="test-pass-123")
        customer = BillingCustomer.objects.create(user=user, provider_customer_id="cus_remote_active")
        get_customer.return_value = customer
        remote_subscription = {
            "id": "sub_remote_active",
            "customer": customer.provider_customer_id,
            "status": "active",
            "items": {"data": [{"price": {"id": "price_server_controlled"}}]},
        }
        stripe_client = Mock()
        stripe_client.v1.subscriptions.list.return_value = SimpleNamespace(data=[remote_subscription])
        get_client.return_value = stripe_client
        request = RequestFactory().post(reverse("billing:checkout"))
        request.user = user

        with self.assertRaises(ExistingSubscriptionError):
            create_checkout_session(request)

        self.assertEqual(Subscription.objects.get(customer=customer).status, Subscription.Status.ACTIVE)
        stripe_client.v1.checkout.sessions.create.assert_not_called()


@override_settings(STRIPE_SECRET_KEY="sk_test_key")
class RefundServiceTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_superuser(
            username="billing-admin",
            email="billing-admin@example.com",
            password="test-pass-123",
        )
        self.user = User.objects.create_user(
            username="refund-reader",
            password="test-pass-123",
        )
        self.customer = BillingCustomer.objects.create(
            user=self.user,
            provider_customer_id="cus_refund_reader",
        )
        self.subscription = Subscription.objects.create(
            customer=self.customer,
            plan=Subscription.Plan.PREMIUM,
            provider_subscription_id="sub_refund_reader",
            price_id="price_monthly",
            status=Subscription.Status.ACTIVE,
        )

    def stripe_subscription(self, status="active"):
        return {
            "id": self.subscription.provider_subscription_id,
            "customer": self.customer.provider_customer_id,
            "status": status,
            "items": {"data": [{"price": {"id": "price_monthly"}}]},
        }

    @patch("billing.services.get_stripe_client")
    def test_latest_paid_invoice_is_canceled_and_fully_refunded(self, get_client):
        stripe_client = Mock()
        stripe_client.v1.subscriptions.retrieve.return_value = self.stripe_subscription()
        stripe_client.v1.subscriptions.cancel.return_value = self.stripe_subscription(
            status="canceled"
        )
        stripe_client.v1.invoices.list.return_value = SimpleNamespace(
            data=[{"id": "in_latest_paid"}]
        )
        stripe_client.v1.invoice_payments.list.return_value = SimpleNamespace(
            data=[
                {
                    "id": "inpay_latest",
                    "payment": {
                        "type": "payment_intent",
                        "payment_intent": "pi_latest_paid",
                    },
                }
            ]
        )
        stripe_client.v1.refunds.create.return_value = {
            "id": "re_latest_paid",
            "payment_intent": "pi_latest_paid",
            "amount": 1200,
            "currency": "eur",
            "status": "succeeded",
            "reason": "requested_by_customer",
        }
        get_client.return_value = stripe_client

        refunds = cancel_and_refund_latest_invoice(
            self.subscription,
            initiated_by=self.staff,
        )

        self.assertEqual(len(refunds), 1)
        refund = SubscriptionRefund.objects.get()
        self.assertEqual(refund.provider_refund_id, "re_latest_paid")
        self.assertEqual(refund.provider_invoice_id, "in_latest_paid")
        self.assertEqual(refund.provider_payment_id, "pi_latest_paid")
        self.assertEqual(refund.amount, 1200)
        self.assertEqual(refund.currency, "eur")
        self.assertEqual(refund.status, SubscriptionRefund.Status.SUCCEEDED)
        self.assertEqual(refund.initiated_by, self.staff)
        self.subscription.refresh_from_db()
        self.assertEqual(self.subscription.status, Subscription.Status.CANCELED)

        cancel_params = stripe_client.v1.subscriptions.cancel.call_args.args[1]
        self.assertFalse(cancel_params["invoice_now"])
        self.assertFalse(cancel_params["prorate"])
        refund_params = stripe_client.v1.refunds.create.call_args.args[0]
        self.assertEqual(refund_params["payment_intent"], "pi_latest_paid")
        self.assertEqual(refund_params["reason"], "requested_by_customer")
        self.assertEqual(
            refund_params["metadata"]["stripe_invoice_id"],
            "in_latest_paid",
        )

    @patch("billing.services.get_stripe_client")
    def test_known_refund_is_not_created_twice(self, get_client):
        SubscriptionRefund.objects.create(
            subscription=self.subscription,
            initiated_by=self.staff,
            provider_refund_id="re_existing",
            provider_invoice_id="in_latest_paid",
            provider_payment_id="pi_latest_paid",
            amount=1200,
            currency="eur",
            status=SubscriptionRefund.Status.SUCCEEDED,
        )
        stripe_client = Mock()
        stripe_client.v1.subscriptions.retrieve.return_value = self.stripe_subscription(
            status="canceled"
        )
        stripe_client.v1.invoices.list.return_value = SimpleNamespace(
            data=[{"id": "in_latest_paid"}]
        )
        stripe_client.v1.invoice_payments.list.return_value = SimpleNamespace(
            data=[
                {
                    "id": "inpay_latest",
                    "payment": {
                        "type": "payment_intent",
                        "payment_intent": "pi_latest_paid",
                    },
                }
            ]
        )
        get_client.return_value = stripe_client

        refunds = cancel_and_refund_latest_invoice(self.subscription)

        self.assertEqual([refund.provider_refund_id for refund in refunds], ["re_existing"])
        stripe_client.v1.subscriptions.cancel.assert_not_called()
        stripe_client.v1.refunds.create.assert_not_called()

    @patch("billing.services.get_stripe_client")
    def test_refund_fails_closed_without_paid_invoice(self, get_client):
        stripe_client = Mock()
        stripe_client.v1.subscriptions.retrieve.return_value = self.stripe_subscription()
        stripe_client.v1.invoices.list.return_value = SimpleNamespace(data=[])
        get_client.return_value = stripe_client

        with self.assertRaises(RefundUnavailableError):
            cancel_and_refund_latest_invoice(self.subscription)

        stripe_client.v1.subscriptions.cancel.assert_not_called()
        stripe_client.v1.refunds.create.assert_not_called()


class RefundAdminActionTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_superuser(
            username="refund-admin",
            email="refund-admin@example.com",
            password="test-pass-123",
        )
        user = User.objects.create_user(
            username="refund-member",
            password="test-pass-123",
        )
        customer = BillingCustomer.objects.create(
            user=user,
            provider_customer_id="cus_refund_member",
        )
        self.subscription = Subscription.objects.create(
            customer=customer,
            provider_subscription_id="sub_refund_member",
            status=Subscription.Status.ACTIVE,
        )
        self.client.force_login(self.staff)
        self.url = reverse("admin:billing_subscription_changelist")

    @patch("billing.admin.cancel_and_refund_latest_invoice")
    def test_refund_action_requires_explicit_confirmation(self, refund):
        response = self.client.post(
            self.url,
            {
                "action": "cancel_and_refund_latest_payment",
                "_selected_action": [self.subscription.pk],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Cancel subscriptions and issue refunds")
        self.assertContains(response, self.subscription.provider_subscription_id)
        refund.assert_not_called()

    @patch("billing.admin.cancel_and_refund_latest_invoice")
    def test_confirmed_refund_action_calls_service(self, refund):
        refund.return_value = [SimpleNamespace(provider_refund_id="re_confirmed")]

        response = self.client.post(
            self.url,
            {
                "action": "cancel_and_refund_latest_payment",
                "_selected_action": [self.subscription.pk],
                "confirm_refund": "yes",
                "select_across": "0",
            },
        )

        self.assertEqual(response.status_code, 302)
        refund.assert_called_once_with(
            self.subscription,
            initiated_by=self.staff,
        )

    def test_refund_action_requires_dedicated_permission(self):
        staff_without_permission = User.objects.create_user(
            username="limited-staff",
            password="test-pass-123",
            is_staff=True,
        )
        request = RequestFactory().post(self.url)
        request.user = staff_without_permission
        model_admin = admin.site._registry[Subscription]

        self.assertNotIn(
            "cancel_and_refund_latest_payment",
            model_admin.get_actions(request),
        )
        with self.assertRaises(PermissionDenied):
            model_admin.cancel_and_refund_latest_payment(
                request,
                Subscription.objects.filter(pk=self.subscription.pk),
            )


@override_settings(
    STRIPE_WEBHOOK_SECRET="whsec_test",
    STRIPE_PRICE_BADGE_MONTHLY="price_badge",
    STRIPE_PRICE_PREMIUM_MONTHLY="price_monthly",
)
class WebhookTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="subscriber", password="test-pass-123")
        self.customer = BillingCustomer.objects.create(user=self.user, provider_customer_id="cus_subscriber")

    def subscription_event(
        self,
        *,
        event_id="evt_subscription",
        status="active",
        event_type="customer.subscription.updated",
        price_id="price_monthly",
    ):
        return {
            "id": event_id,
            "type": event_type,
            "livemode": False,
            "data": {
                "object": {
                    "id": "sub_subscriber",
                    "customer": self.customer.provider_customer_id,
                    "status": status,
                    "cancel_at_period_end": False,
                    "items": {
                        "data": [
                            {
                                "price": {"id": price_id},
                                "current_period_end": 1_893_456_000,
                            }
                        ]
                    },
                }
            },
        }

    def test_signed_subscription_webhook_updates_entitlement(self):
        body = json.dumps({**self.subscription_event(), "object": "event"}).encode()
        timestamp = int(time.time())
        signature = hmac.digest(
            settings.STRIPE_WEBHOOK_SECRET.encode(),
            f"{timestamp}.".encode() + body,
            "sha256",
        ).hex()

        response = self.client.post(
            reverse("billing:webhook"),
            data=body,
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE=f"t={timestamp},v1={signature}",
        )

        self.assertEqual(response.status_code, 200)
        subscription = Subscription.objects.get(customer=self.customer)
        self.assertEqual(subscription.plan, Subscription.Plan.PREMIUM)
        self.assertEqual(subscription.status, Subscription.Status.ACTIVE)
        self.assertEqual(subscription.price_id, "price_monthly")
        self.assertTrue(subscription.grants_premium)
        self.assertIsNotNone(subscription.current_period_end)
        self.assertTrue(WebhookEvent.objects.get(provider_event_id="evt_subscription").processed_at)

    def test_badge_subscription_grants_only_verification(self):
        process_webhook_event(self.subscription_event(price_id="price_badge"))

        subscription = Subscription.objects.get(customer=self.customer)
        self.assertEqual(subscription.plan, Subscription.Plan.BADGE)
        self.assertTrue(subscription.grants_badge)
        self.assertFalse(subscription.grants_premium)

    def test_unknown_price_grants_no_entitlements(self):
        process_webhook_event(self.subscription_event(price_id="price_unknown"))

        subscription = Subscription.objects.get(customer=self.customer)
        self.assertEqual(subscription.plan, Subscription.Plan.UNKNOWN)
        self.assertFalse(subscription.grants_badge)
        self.assertFalse(subscription.grants_premium)

    @patch("billing.views.stripe.Webhook.construct_event", side_effect=ValueError("invalid payload"))
    def test_invalid_webhook_is_rejected(self, _construct_event):
        response = self.client.post(
            reverse("billing:webhook"),
            data=b"invalid",
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE="invalid-signature",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(WebhookEvent.objects.exists())

    def test_duplicate_event_is_idempotent(self):
        process_webhook_event(self.subscription_event(status="active"))
        processed_again = process_webhook_event(self.subscription_event(status="canceled"))

        self.assertFalse(processed_again)
        self.assertEqual(Subscription.objects.get(customer=self.customer).status, Subscription.Status.ACTIVE)
        self.assertEqual(WebhookEvent.objects.count(), 1)

    def test_subscription_deleted_event_removes_premium_access(self):
        process_webhook_event(self.subscription_event(event_id="evt_created", status="active"))

        process_webhook_event(
            self.subscription_event(
                event_id="evt_deleted",
                status="canceled",
                event_type="customer.subscription.deleted",
            )
        )

        subscription = Subscription.objects.get(customer=self.customer)
        self.assertEqual(subscription.status, Subscription.Status.CANCELED)
        self.assertFalse(subscription.grants_premium)

    def test_refund_webhook_updates_tracked_refund(self):
        process_webhook_event(self.subscription_event(event_id="evt_created"))
        subscription = Subscription.objects.get(customer=self.customer)
        refund_event = {
            "id": "evt_refund",
            "type": "refund.created",
            "livemode": False,
            "data": {
                "object": {
                    "id": "re_webhook",
                    "payment_intent": "pi_webhook",
                    "amount": 1200,
                    "currency": "eur",
                    "status": "pending",
                    "reason": "requested_by_customer",
                    "metadata": {
                        "anbloq_subscription_id": str(subscription.pk),
                        "stripe_subscription_id": subscription.provider_subscription_id,
                        "stripe_invoice_id": "in_webhook",
                    },
                }
            },
        }

        process_webhook_event(refund_event)

        refund = SubscriptionRefund.objects.get(provider_refund_id="re_webhook")
        self.assertEqual(refund.subscription, subscription)
        self.assertEqual(refund.provider_invoice_id, "in_webhook")
        self.assertEqual(refund.provider_payment_id, "pi_webhook")
        self.assertEqual(refund.status, SubscriptionRefund.Status.PENDING)

    @override_settings(STRIPE_WEBHOOK_SECRET="")
    def test_webhook_fails_closed_when_secret_is_missing(self):
        response = self.client.post(
            reverse("billing:webhook"),
            data=b"{}",
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 503)
