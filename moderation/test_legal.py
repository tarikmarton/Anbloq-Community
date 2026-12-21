from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree

from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Follow
from billing.models import BillingCustomer, CancellationRequest, Subscription, WithdrawalRequest
from discussions.models import Category, Comment, Post
from discussions.models.content import RemovalReason

from .models import Report, SafetyStatus


class LegalPagesTests(TestCase):
    def test_terms_are_published_in_german_and_english_with_withdrawal_notice(self):
        german = self.client.get(reverse("terms"), HTTP_ACCEPT_LANGUAGE="de", follow=True)
        english = self.client.get(reverse("terms"), HTTP_ACCEPT_LANGUAGE="en", follow=True)

        self.assertContains(german, "Nutzungsbedingungen")
        self.assertContains(german, "Widerrufsbelehrung")
        self.assertContains(german, "Muster-Widerrufsformular")
        self.assertContains(german, 'id="withdrawal"')
        self.assertContains(english, "Terms of use")
        self.assertContains(english, "Model withdrawal form")

    def test_footer_links_combined_legal_page_and_cancellation_page_is_public(self):
        footer = self.client.get(reverse("about")).content.decode().split('<footer class="site-footer"', 1)[1]

        self.assertIn(f'href="{reverse("legal")}"', footer)
        self.assertIn(f'href="{reverse("billing:cancel")}"', footer)
        self.assertIn(f'href="{reverse("billing:withdraw")}"', footer)
        self.assertIn(f'href="{reverse("legal")}#privacy"', footer)
        self.assertNotIn("<details", footer)
        combined = self.client.get(reverse("legal"))
        self.assertContains(combined, 'id="terms"')
        self.assertContains(combined, 'id="privacy"')
        self.assertContains(combined, 'id="withdrawal"')
        self.assertEqual(self.client.get(reverse("billing:cancel")).status_code, 200)

    def test_all_languages_use_current_contact_and_contract_links(self):
        for language, _ in settings.LANGUAGES:
            with self.subTest(language=language):
                legal = self.client.get(reverse("legal"), {"lang": language})
                self.assertContains(legal, 'href="mailto:contact@example.invalid"', count=2)
                self.assertContains(legal, 'href="tel:+4900000000000"')
                self.assertNotContains(legal, "@gmail.com")
                self.assertNotContains(legal, reverse("billing:premium"))
                self.assertNotContains(legal, "€12")
                self.assertNotContains(legal, "12 €")
                self.assertContains(legal, reverse("billing:cancel"), count=2)
                self.assertContains(legal, reverse("billing:withdraw"), count=2)
                self.assertContains(legal, "anbloq-guest-auth-shown")
                self.assertNotContains(legal, "anbloq-seen-traces")
                imprint = self.client.get(reverse("imprint"), {"lang": language})
                self.assertContains(imprint, 'id="imprint-dsa"')
                self.assertContains(imprint, "contact@example.invalid")

    def test_feed_menu_keeps_legal_links_reachable_above_infinite_scroll(self):
        menu = self.client.get(reverse("home")).content.decode().split('class="account-menu__legal"', 1)[1].split("</nav>", 1)[0]
        for route in ("imprint", "legal", "billing:cancel", "billing:withdraw"):
            self.assertIn(f'href="{reverse(route)}"', menu)

    def test_google_script_is_not_loaded_before_a_click(self):
        with override_settings(GOOGLE_IDENTITY_CLIENT_ID="test-client.apps.googleusercontent.com"):
            for route in ("home", "login", "register"):
                with self.subTest(route=route):
                    response = self.client.get(reverse(route))
                    self.assertNotContains(response, '<script src="https://accounts.google.com')
                    self.assertContains(response, 'data-script-src="https://accounts.google.com/gsi/client')
                    self.assertContains(response, "data-google-signin-load")

    def test_katex_is_served_from_our_own_static_files(self):
        response = self.client.get(reverse("knowledge"))

        self.assertNotContains(response, "cdn.jsdelivr.net")
        self.assertContains(response, "knowledge/vendor/katex/katex.min.js")

    @override_settings(PREMIUM_SALES_ENABLED=True)
    def test_premium_page_has_no_ad_free_claim_and_shows_prices_with_vat(self):
        response = self.client.get(reverse("billing:premium"))

        self.assertNotContains(response, "advertising")
        self.assertNotContains(response, "Ad-free")
        self.assertContains(response, "per month incl. VAT")

    def test_age_label_is_generated_from_the_adult_forums(self):
        with TemporaryDirectory() as folder, override_settings(AGE_DE_XML_PATH=Path(folder) / "age-de.xml"):
            response = self.client.get(reverse("age_de_xml"))

        self.assertEqual(response["Content-Type"], "application/xml; charset=utf-8")
        root = ElementTree.fromstring(response.content)
        self.assertEqual(root.findtext("ageblock-labeltype/default-age"), "18")
        adult_scopes = [scope.text for scope in root.iter("scope") if "/categories/" in scope.text]
        self.assertIn("*/categories/18-plus/", adult_scopes)
        self.assertIn("*/categories/true-crime/", adult_scopes)

    def test_an_issued_age_label_file_takes_precedence(self):
        with TemporaryDirectory() as folder:
            label = Path(folder) / "age-de.xml"
            label.write_text("<age-declaration>issued</age-declaration>", encoding="utf-8")
            with override_settings(AGE_DE_XML_PATH=label):
                response = self.client.get(reverse("age_de_xml"))

        self.assertEqual(response.content, b"<age-declaration>issued</age-declaration>")

    def test_pages_carry_age_header_and_meta_label(self):
        regular = self.client.get(reverse("about"))
        adult = self.client.get(reverse("category", kwargs={"slug": "18-plus"}))

        self.assertEqual(regular["X-content-age"], "16")
        self.assertContains(regular, 'name="age-de-meta-label" content="age=16 ', html=False)
        self.assertEqual(adult["X-content-age"], "18")
        self.assertContains(adult, 'name="age-de-meta-label" content="age=18 ', html=False)

    def test_members_who_show_nsfw_get_adult_labels_everywhere(self):
        user = User.objects.create_user(username="grownup", password="test-pass-123")
        user.safety_status.show_nsfw = True
        user.safety_status.save(update_fields=["show_nsfw", "updated_at"])
        self.client.force_login(user)

        self.assertEqual(self.client.get(reverse("about"))["X-content-age"], "18")

    def test_adult_forum_carries_an_adult_rating(self):
        response = self.client.get(reverse("category", kwargs={"slug": "18-plus"}))

        self.assertContains(response, '<meta name="rating" content="adult">', html=False)


class ReportNoticeTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(username="author", email="author@example.com", password="test-pass-123")
        self.category = Category.objects.create(name="Notices")
        self.post = Post.objects.create(
            title="A reported thread",
            content="Content that someone wants reviewed.",
            author=self.author,
            category=self.category,
        )

    def test_anyone_can_report_with_name_email_and_good_faith(self):
        url = reverse("report_post", args=[self.post.slug])

        incomplete = self.client.post(url, {"reason": Report.Reason.ILLEGAL, "detail": "Breaks the law."})
        complete = self.client.post(
            url,
            {
                "reporter_name": "Alex Example",
                "reporter_email": "alex@example.com",
                "reason": Report.Reason.ILLEGAL,
                "detail": "Breaks the law.",
                "good_faith": "on",
            },
        )

        self.assertEqual(incomplete.status_code, 200)
        self.assertEqual(complete.status_code, 302)
        report = Report.objects.get(post=self.post)
        self.assertIsNone(report.reporter)
        self.assertEqual(report.reporter_email, "alex@example.com")
        self.assertTrue(report.good_faith)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["alex@example.com"])

    def test_special_child_safety_notice_needs_no_guest_identity(self):
        url = reverse("report_post", args=[self.post.slug])
        data = {"reason": Report.Reason.CHILD_SAFETY, "good_faith": "on"}
        self.assertEqual(self.client.post(url, data).status_code, 200)
        data["detail"] = "Please review this content."
        self.assertEqual(self.client.post(url, data).status_code, 302)
        report = Report.objects.get()
        self.assertEqual(report.reporter_name, "")
        self.assertEqual(report.reporter_email, "")
        self.assertEqual(len(mail.outbox), 0)
        data["reason"] = Report.Reason.ILLEGAL
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertEqual(Report.objects.count(), 1)

    def test_guest_report_form_does_not_expose_hidden_content(self):
        self.post.is_nsfw = True
        self.post.save()
        response = self.client.get(reverse("report_post", args=[self.post.slug]))
        self.assertNotContains(response, self.post.title)
        self.assertNotContains(response, self.post.content)

    def test_reporter_is_told_the_decision(self):
        report = Report.objects.create(
            target_type=Report.TargetType.POST,
            post=self.post,
            reason=Report.Reason.SPAM,
            reporter_name="Alex",
            reporter_email="alex@example.com",
            good_faith=True,
        )

        report.status = Report.Status.DISMISSED
        report.save()

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("did not remove", mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].reply_to, ["contact@example.invalid"])

    def test_author_receives_a_statement_of_reasons_on_removal(self):
        comment = Comment.objects.create(post=self.post, author=self.author, content="A removable comment.")

        self.post.removed_reason = RemovalReason.SPAM
        self.post.deleted = True
        self.post.save()
        comment.removed_reason = RemovalReason.DOXXING
        comment.save()
        self.post.save()

        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[0].to, ["author@example.com"])
        self.assertIn("Spam", mail.outbox[0].body)
        self.assertIn("Doxxing", mail.outbox[1].body)


class AccountDeletionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="leaving", email="leaving@example.com", password="test-pass-123")
        self.friend = User.objects.create_user(username="friend", password="test-pass-123")
        Follow.objects.create(follower=self.user, following=self.friend)
        self.category = Category.objects.create(name="Deletion")
        self.post = Post.objects.create(
            title="A thread that should survive anonymously",
            content="Archive content.",
            author=self.user,
            category=self.category,
        )
        self.user.profile.bio = "Personal bio"
        self.user.profile.save()
        self.client.force_login(self.user)

    def test_deletion_anonymises_the_account_and_keeps_public_posts(self):
        response = self.client.post(
            reverse("delete_account"),
            {"password": "test-pass-123", "confirm": "on"},
        )

        self.assertRedirects(response, reverse("home"))
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertTrue(self.user.username.startswith("deleted-"))
        self.assertEqual(self.user.email, "")
        self.assertFalse(self.user.has_usable_password())
        self.assertEqual(self.user.profile.bio, "")
        self.assertFalse(Follow.objects.filter(follower=self.user).exists())
        self.post.refresh_from_db()
        self.assertFalse(self.post.deleted)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_deletion_can_remove_public_posts_too(self):
        self.client.post(
            reverse("delete_account"),
            {"password": "test-pass-123", "confirm": "on", "delete_content": "on"},
        )

        self.post.refresh_from_db()
        self.assertTrue(self.post.deleted)

    def test_wrong_password_keeps_the_account(self):
        self.client.post(reverse("delete_account"), {"password": "wrong", "confirm": "on"})

        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)

    def test_running_subscription_must_be_cancelled_first(self):
        customer = BillingCustomer.objects.create(user=self.user, provider_customer_id="cus_leaving")
        Subscription.objects.create(
            customer=customer,
            provider_subscription_id="sub_leaving",
            price_id="price_monthly",
            status=Subscription.Status.ACTIVE,
        )

        self.client.post(reverse("delete_account"), {"password": "test-pass-123", "confirm": "on"})

        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)


class CancellationTests(TestCase):
    def payload(self, **extra):
        data = {
            "kind": CancellationRequest.Kind.ORDINARY,
            "name": "Alex Example",
            "email": "alex@example.com",
            "contract": CancellationRequest.Contract.PREMIUM,
            "timing": CancellationRequest.Timing.NEXT_POSSIBLE,
        }
        data.update(extra)
        return data

    def test_cancellation_page_works_without_login_and_confirms_by_email(self):
        page = self.client.get(reverse("billing:cancel"), HTTP_ACCEPT_LANGUAGE="de")
        response = self.client.post(reverse("billing:cancel"), self.payload())

        self.assertContains(page, "Verträge hier kündigen")
        self.assertContains(page, "jetzt kündigen")
        self.assertContains(response, "Cancellation received")
        self.assertEqual(CancellationRequest.objects.count(), 1)
        self.assertEqual(mail.outbox[0].to, ["alex@example.com"])

    def test_receipt_records_declaration_and_time_without_premature_confirmation(self):
        response = self.client.post(
            reverse("billing:cancel"),
            self.payload(kind=CancellationRequest.Kind.EXTRAORDINARY, reason="Example reason", username="Alex"),
        )
        receipt = mail.outbox[0].body
        for detail in ("Cancel now", "Example reason", "At the next possible date", "Anbloq username: Alex",
                       CancellationRequest.objects.get().created_at.isoformat(timespec="seconds")):
            self.assertIn(detail, receipt)
        self.assertNotIn("Takes effect", receipt)
        self.assertContains(response, "Example reason")
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_extraordinary_cancellation_needs_a_reason(self):
        response = self.client.post(
            reverse("billing:cancel"), self.payload(kind=CancellationRequest.Kind.EXTRAORDINARY)
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(CancellationRequest.objects.count(), 0)

    @patch("billing.views.cancel_subscription_at_period_end")
    def test_signed_in_member_is_cancelled_in_stripe_right_away(self, cancel):
        user = User.objects.create_user(username="member", email="member@example.com", password="test-pass-123")
        customer = BillingCustomer.objects.create(user=user, provider_customer_id="cus_member")
        Subscription.objects.create(
            customer=customer,
            provider_subscription_id="sub_member",
            price_id="price_monthly",
            plan=Subscription.Plan.PREMIUM,
            status=Subscription.Status.ACTIVE,
            current_period_end=timezone.now() + timedelta(days=12),
        )
        self.client.force_login(user)

        self.client.post(reverse("billing:cancel"), self.payload(email="member@example.com"))

        cancel.assert_called_once()
        self.assertTrue(CancellationRequest.objects.get().processed_automatically)


class WithdrawalTests(TestCase):
    payload = {"name": "Alex Example", "contract": "Service #42", "email": "alex@example.com"}

    def test_guest_can_withdraw_and_receives_a_dated_copy(self):
        url = reverse("billing:withdraw")
        page = self.client.get(url, HTTP_ACCEPT_LANGUAGE="de")
        self.assertContains(page, "Vertrag widerrufen")
        self.assertContains(page, "Widerruf bestätigen")
        response = self.client.post(url, self.payload)
        self.assertContains(response, "Withdrawal received")
        self.assertIn("no-store", response.headers["Cache-Control"])
        withdrawal = WithdrawalRequest.objects.get()
        self.assertIsNone(withdrawal.processed_at)
        self.assertFalse(withdrawal.confirmation_failed)
        self.assertFalse(CancellationRequest.objects.exists())
        self.assertEqual(mail.outbox[0].to, ["alex@example.com"])
        for value in [*self.payload.values(), withdrawal.created_at.isoformat(timespec="seconds")]:
            self.assertIn(value, mail.outbox[0].body)
            self.assertContains(response, value)

    def test_withdrawal_form_is_protected_against_cross_site_submission_and_spam(self):
        url = reverse("billing:withdraw")
        self.assertEqual(Client(enforce_csrf_checks=True).post(url, self.payload).status_code, 403)
        with override_settings(ANBLOQ_RATE_LIMITS={"withdrawal": (1, 60)}):
            self.assertEqual(self.client.post(url, self.payload).status_code, 200)
            self.assertEqual(self.client.post(url, self.payload).status_code, 429)
            self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(WithdrawalRequest.objects.count(), 1)

    def test_incomplete_declaration_is_not_saved(self):
        for field in self.payload:
            self.client.post(reverse("billing:withdraw"), {**self.payload, field: ""})
        self.assertFalse(WithdrawalRequest.objects.exists())
        self.assertFalse(mail.outbox)

    @patch("billing.views.send_mail", return_value=0)
    def test_failed_email_is_flagged_and_receipt_stays_available(self, send):
        response = self.client.post(reverse("billing:withdraw"), {**self.payload, "contract": "<b>42</b>"})
        self.assertTrue(WithdrawalRequest.objects.get().confirmation_failed)
        self.assertContains(response, "email failed")
        self.assertContains(response, "&lt;b&gt;42&lt;/b&gt;")
        self.assertNotContains(response, "We sent a confirmation")

    def test_bans_do_not_block_contract_declarations(self):
        user = User.objects.create_user(username="banned")
        SafetyStatus.objects.update_or_create(user=user, defaults={"is_banned": True})
        self.client.force_login(user)
        for route in ("billing:withdraw", "billing:cancel"):
            self.assertEqual(self.client.get(reverse(route)).status_code, 200)


class SettingsSubscriptionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="subscriber", email="sub@example.com", password="test-pass-123")
        self.client.force_login(self.user)

    def test_members_without_a_plan_see_no_billing_offer(self):
        response = self.client.get(reverse("settings"))

        self.assertNotContains(response, 'id="subscriptions"')
        self.assertNotContains(response, f'href="{reverse("billing:premium")}"')
        self.assertNotContains(response, f'action="{reverse("billing:portal")}"')

    def test_subscribers_can_manage_and_cancel_from_settings(self):
        customer = BillingCustomer.objects.create(user=self.user, provider_customer_id="cus_settings")
        Subscription.objects.create(
            customer=customer,
            provider_subscription_id="sub_settings",
            price_id="price_monthly",
            plan=Subscription.Plan.PREMIUM,
            status=Subscription.Status.ACTIVE,
            current_period_end=timezone.now() + timedelta(days=10),
        )

        response = self.client.get(reverse("settings"))

        self.assertContains(response, "Anbloq Premium")
        self.assertContains(response, f'action="{reverse("billing:portal")}"')
        self.assertContains(response, f'href="{reverse("billing:cancel")}"')

    @override_settings(
        STRIPE_SECRET_KEY="sk_test",
        STRIPE_WEBHOOK_SECRET="whsec_test",
        STRIPE_PRICE_BADGE_MONTHLY="price_badge",
        STRIPE_PRICE_PREMIUM_MONTHLY="price_premium",
    )
    @override_settings(PREMIUM_SALES_ENABLED=True)
    def test_checkout_button_uses_a_short_paid_label(self):
        response = self.client.get(reverse("billing:premium"), HTTP_ACCEPT_LANGUAGE="de")

        self.assertContains(response, "Abonnieren", count=1)
