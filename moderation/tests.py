from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from discussions.models import Category, Post

from .models import Report, SafetyStatus, SitePolicy


class ImprintPageTests(TestCase):
    def test_default_imprint_contains_provider_and_contact_details(self):
        response = self.client.get(reverse("imprint"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<meta name="robots" content="noindex, follow">')
        self.assertContains(response, "Information pursuant to section 5")
        self.assertContains(response, "Example Operator")
        self.assertContains(response, "Example Hosting")
        self.assertContains(response, "Example Street 1")
        self.assertContains(response, "00000 Example City")
        self.assertContains(response, 'href="mailto:contact@example.invalid"')
        self.assertContains(response, 'href="tel:+4900000000000"')
        self.assertContains(response, "neither willing nor obliged")
        self.assertNotContains(response, "imprint__placeholder")
        self.assertNotContains(response, "Draft:")
        self.assertNotContains(response, "VAT identification number")
        self.assertContains(response, "Consumer dispute resolution")

    def test_default_imprint_is_translated_into_german(self):
        response = self.client.get(
            reverse("imprint"),
            HTTP_ACCEPT_LANGUAGE="de",
        )

        self.assertContains(response, "Angaben gemäß § 5")
        self.assertContains(response, "Example Operator")
        self.assertContains(response, "Deutschland")
        self.assertContains(response, "Anschrift wie oben")
        self.assertContains(response, "Wir sind nicht bereit oder verpflichtet")
        self.assertContains(response, "Verbraucherstreitbeilegung")
        self.assertContains(response, '<html lang="de" dir="ltr">')

    def test_published_custom_imprint_replaces_default(self):
        SitePolicy.objects.create(
            key=SitePolicy.PolicyKey.IMPRINT,
            title="Custom legal notice",
            body="Custom operator details",
            published=True,
        )

        response = self.client.get(reverse("imprint"))

        self.assertContains(response, "Custom legal notice")
        self.assertContains(response, '<meta name="robots" content="noindex, follow">')
        self.assertContains(response, "Custom operator details")
        self.assertNotContains(response, "[Full legal name]")


class AboutPageTests(TestCase):
    def test_about_page_explains_anbloq_philosophy(self):
        response = self.client.get(reverse("about"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "About")
        self.assertContains(response, "Anbloq stands for Anarchy Blog.")
        self.assertContains(response, "No opinion is excluded")
        self.assertContains(response, "under the law that applies to Anbloq (Germany and the EU)")
        self.assertNotContains(response, "The internet was once a place where nobody had to ask permission.")

    def test_about_page_is_translated_into_german(self):
        response = self.client.get(reverse("about"), HTTP_ACCEPT_LANGUAGE="de")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Über")
        self.assertContains(response, "Anbloq steht für Anarchy Blog.")
        self.assertContains(response, "Keine Meinung wird ausgeschlossen")
        self.assertContains(response, "nach dem für Anbloq geltenden Recht (Deutschland und EU) legal ist.")
        self.assertContains(response, '<html lang="de" dir="ltr">')

    def test_information_navigation_and_footer_omit_rules(self):
        response = self.client.get(reverse("about"))

        information_nav = response.content.decode().split('<nav class="legal-nav"', 1)[1].split("</nav>", 1)[0]
        footer = response.content.decode().split('<footer class="site-footer"', 1)[1]
        self.assertNotIn("Rules", information_nav)
        self.assertNotIn("Rules", footer)
        self.assertIn(f'href="{reverse("about")}"', footer)
        self.assertIn(f'href="{reverse("imprint")}"', footer)

    def test_rules_page_no_longer_exists(self):
        self.assertEqual(self.client.get("/legal/").status_code, 404)
        self.assertEqual(self.client.get("/legal/safety/").status_code, 404)

    def test_about_page_has_one_emphasized_statement(self):
        response = self.client.get(reverse("about"))

        self.assertContains(response, 'class="about-page__statement"', count=1)

    def test_banned_users_can_read_about_page(self):
        user = User.objects.create_user(
            username="about-reader",
            password="test-pass-123",
        )
        safety_status, _ = SafetyStatus.objects.get_or_create(user=user)
        safety_status.is_banned = True
        safety_status.ban_reason = SafetyStatus.BanReason.PLATFORM_RISK
        safety_status.save(update_fields=["is_banned", "ban_reason", "updated_at"])
        self.client.force_login(user)

        response = self.client.get(reverse("about"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "About")


class PrivacyPageTests(TestCase):
    def test_privacy_policy_is_published_in_german_and_english(self):
        german = self.client.get(reverse("privacy"), HTTP_ACCEPT_LANGUAGE="de", follow=True)
        english = self.client.get(reverse("privacy"), HTTP_ACCEPT_LANGUAGE="en", follow=True)

        self.assertEqual(german.status_code, 200)
        self.assertContains(german, "<h1>", html=False)
        self.assertContains(german, "Datenschutzerklärung")
        self.assertContains(german, "Cookies und lokaler Speicher")
        self.assertContains(german, "§ 25 Abs. 2 Nr. 2 TDDDG")
        self.assertNotContains(german, "Stripe")
        self.assertNotContains(german, "Cookies and local storage")

        self.assertEqual(english.status_code, 200)
        self.assertContains(english, "Privacy policy")
        self.assertContains(english, "Cookies and local storage")
        self.assertContains(english, "the German version prevails")

    def test_privacy_policy_is_linked_from_footer_navigation_and_registration(self):
        about = self.client.get(reverse("about")).content.decode()
        footer = about.split('<footer class="site-footer"', 1)[1]
        information_nav = about.split('<nav class="legal-nav"', 1)[1].split("</nav>", 1)[0]
        register = self.client.get(reverse("register"))

        self.assertIn(f'href="{reverse("legal")}"', footer)
        self.assertIn(f'href="{reverse("legal")}"', information_nav)
        self.assertContains(register, f'href="{reverse("privacy")}"')
        self.assertContains(self.client.get(reverse("sitemap")), reverse("legal"))


class LegalReleasePageTests(TestCase):
    def test_release_documents_have_no_draft_or_provider_placeholders(self):
        for language in ("de", "en"):
            for page in ("terms", "privacy"):
                with self.subTest(language=language, page=page):
                    response = self.client.get(reverse(page), HTTP_ACCEPT_LANGUAGE=language, follow=True)
                    self.assertEqual(response.status_code, 200)
                    self.assertNotContains(response, "imprint__draft-note")
                    self.assertNotContains(response, "imprint__placeholder")
                    if page == "terms":
                        self.assertContains(response, "Example Operator")
                        self.assertContains(response, "Anbloq is free" if language == "en" else "Anbloq ist kostenlos")
                        self.assertContains(response, 'href="mailto:contact@example.invalid"')
                        self.assertNotContains(response, "@gmail.com")
                        self.assertNotContains(response, reverse("billing:cancel"))
                        self.assertNotContains(response, reverse("billing:withdraw"))
                    else:
                        self.assertContains(response, "Railway Corporation")
                        self.assertContains(response, "https://railway.com/legal/dpa")
                        self.assertContains(response, "https://docs.railway.com/observability/logs")

    def test_about_has_no_animated_backdrop(self):
        self.assertNotContains(self.client.get(reverse("about")), "ambient-backdrop")


class ReportRateLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.author = User.objects.create_user(
            username="author", password="test-pass-123"
        )
        self.reporter = User.objects.create_user(
            username="reporter", password="test-pass-123"
        )
        category = Category.objects.create(name="Politics")
        self.post = Post.objects.create(
            title="A durable discussion about elections",
            content="Enough context for a structured political discussion.",
            author=self.author,
            category=category,
        )
        self.client.force_login(self.reporter)

    def test_report_submission_is_rate_limited(self):
        payload = {
            "reason": Report.Reason.SPAM,
            "detail": "Repeated low-quality promotional content.",
            "good_faith": "on",
        }
        with override_settings(ANBLOQ_RATE_LIMITS={"report": (1, 60)}):
            allowed = self.client.post(
                reverse("report_post", args=[self.post.slug]), payload
            )
            blocked = self.client.post(
                reverse("report_post", args=[self.post.slug]), payload
            )
            form_page = self.client.get(reverse("report_post", args=[self.post.slug]))

        self.assertEqual(allowed.status_code, 302)
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(form_page.status_code, 200)
        self.assertEqual(Report.objects.filter(post=self.post).count(), 1)

@override_settings(
    DEBUG=False,
    SITE_URL="https://forum.example.org",
    PROVIDER_NAME="Example Association",
    PROVIDER_ADDRESS=("Main Street 1", "Example City"),
    PROVIDER_EMAIL="office@example.org",
    PROVIDER_PHONE="+1 555 0100",
)
class ConfiguredOperatorTests(TestCase):
    @override_settings(SOURCE_URL="https://example.org/source")
    def test_footer_can_link_to_the_published_source(self):
        self.assertContains(self.client.get(reverse("imprint"), secure=True), 'href="https://example.org/source"')

    def test_legal_pages_use_the_configured_contact(self):
        from .checks import operator_check

        self.assertEqual(operator_check(None), [])
        for route in ("imprint", "legal"):
            page = self.client.get(reverse(route), secure=True)
            self.assertContains(page, "Example Association")
            if route == "imprint":
                self.assertContains(page, "Main Street 1")
            self.assertContains(page, "office@example.org")
            if route == "imprint":
                self.assertContains(page, 'href="tel:+15550100"')
            self.assertNotContains(page, "contact@example.invalid")

    @override_settings(PROVIDER_EMAIL="", PROVIDER_ADDRESS=())
    def test_missing_production_contacts_fail_checks(self):
        from .checks import operator_check

        self.assertEqual(len(operator_check(None)), 2)

    @override_settings(PROVIDER_EMAIL="invalid")
    def test_invalid_provider_email_fails_checks(self):
        from .checks import operator_check

        self.assertEqual(operator_check(None)[0].id, "moderation.E002")
