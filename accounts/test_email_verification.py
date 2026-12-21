import json
import re
import secrets
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail, signing
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import translation

from anbloq.mail import ResendEmailBackend
from discussions.models import Category, Comment, Post

from .verification import make_verification_token, user_email_verified


REGISTRATION_PASSWORD = secrets.token_urlsafe(24)

REGISTRATION = {
    "username": "fresh_member",
    "display_name": "Fresh Member",
    "email": "Fresh@Example.com",
    "password1": REGISTRATION_PASSWORD,
    "password2": REGISTRATION_PASSWORD,
}


def verification_path(message):
    match = re.search(r"https?://[^/\s]+(/accounts/verify-email/[^\s]+/)", message.body)
    assert match, message.body
    return match.group(1)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    ANBLOQ_REQUIRE_EMAIL_VERIFICATION=True,
)
class RegistrationVerificationTests(TestCase):
    def setUp(self):
        cache.clear()

    def register(self):
        return self.client.post(reverse("register"), REGISTRATION)

    def test_registration_sends_verification_email(self):
        response = self.register()

        self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)
        user = User.objects.get(username="fresh_member")
        self.assertIsNone(user.profile.email_verified_at)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["fresh@example.com"])
        self.assertIn("Confirm your Anbloq email address", message.subject)
        self.assertEqual(message.alternatives[0][1], "text/html")
        self.assertIn(verification_path(message), message.alternatives[0][0])

    def test_verification_email_follows_interface_language(self):
        self.client.cookies["django_language"] = "de"
        with translation.override("de"):
            self.register()

        self.assertIn("Bestätige", mail.outbox[0].subject)

    def test_link_confirms_email_once(self):
        self.register()
        path = verification_path(mail.outbox[0])

        response = self.client.get(path)
        self.assertContains(response, "Email address confirmed")
        user = User.objects.get(username="fresh_member")
        self.assertIsNotNone(user.profile.email_verified_at)

        # A used link no longer matches the stored verification state.
        reused = self.client.get(path)
        self.assertEqual(reused.status_code, 400)

    def test_link_works_without_session(self):
        self.register()
        path = verification_path(mail.outbox[0])
        self.client.logout()

        response = self.client.get(path)

        self.assertContains(response, "Email address confirmed")
        self.assertTrue(
            user_email_verified(User.objects.get(username="fresh_member"))
        )

    def test_tampered_link_is_rejected(self):
        self.register()
        path = verification_path(mail.outbox[0])

        response = self.client.get(path[:-3] + "xx/")

        self.assertContains(response, "This link is not valid", status_code=400)
        self.assertIsNone(
            User.objects.get(username="fresh_member").profile.email_verified_at
        )

    def test_expired_link_is_rejected(self):
        self.register()
        path = verification_path(mail.outbox[0])

        with override_settings(ANBLOQ_EMAIL_VERIFICATION_MAX_AGE=-1):
            response = self.client.get(path)

        self.assertContains(response, "This link has expired", status_code=400)
        self.assertIsNone(
            User.objects.get(username="fresh_member").profile.email_verified_at
        )

    def test_link_dies_when_email_changes(self):
        self.register()
        user = User.objects.get(username="fresh_member")
        token = make_verification_token(user)
        user.email = "other@example.com"
        user.save()

        response = self.client.get(reverse("verify_email", kwargs={"token": token}))

        self.assertEqual(response.status_code, 400)

    def test_token_for_other_salt_is_rejected(self):
        self.register()
        user = User.objects.get(username="fresh_member")
        forged = signing.dumps({"u": user.pk, "s": ""}, salt="something-else")

        response = self.client.get(reverse("verify_email", kwargs={"token": forged}))

        self.assertEqual(response.status_code, 400)

    def test_failed_delivery_sends_user_to_resend_page(self):
        with patch(
            "django.core.mail.EmailMultiAlternatives.send",
            side_effect=OSError("down"),
        ):
            response = self.register()

        self.assertRedirects(
            response, reverse("verify_email_notice"), fetch_redirect_response=False
        )
        self.assertTrue(User.objects.filter(username="fresh_member").exists())


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    ANBLOQ_REQUIRE_EMAIL_VERIFICATION=True,
)
class UnverifiedAccountTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="pending", email="pending@example.com", password="test-pass-123"
        )
        self.user.profile.email_verified_at = None
        self.user.profile.save()
        self.category, _created = Category.objects.get_or_create(
            slug="politics", defaults={"name": "Politics"}
        )
        self.author = User.objects.create_user(username="author", password="test-pass-123")
        self.post = Post.objects.create(
            title="Existing thread",
            content="Body",
            author=self.author,
            category=self.category,
        )
        self.client.login(username="pending", password="test-pass-123")

    def test_new_accounts_require_explicit_email_confirmation(self):
        self.assertFalse(user_email_verified(self.author))

    def test_banner_offers_resend(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, "verification-banner")
        self.assertContains(response, reverse("verify_email_notice"))

    def test_create_post_redirects_to_notice(self):
        response = self.client.get(reverse("create_post"))

        self.assertRedirects(
            response, reverse("verify_email_notice"), fetch_redirect_response=False
        )

    def test_comment_is_blocked(self):
        response = self.client.post(
            self.post.get_absolute_url(),
            {"content": "Unverified comment", "debate_label": "addition"},
        )

        self.assertRedirects(
            response, reverse("verify_email_notice"), fetch_redirect_response=False
        )
        self.assertFalse(Comment.objects.filter(content="Unverified comment").exists())

    def test_resend_sends_new_link(self):
        response = self.client.post(reverse("verify_email_notice"))

        self.assertRedirects(
            response, reverse("verify_email_notice"), fetch_redirect_response=False
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["pending@example.com"])

    def test_resend_is_rate_limited(self):
        with override_settings(ANBLOQ_RATE_LIMITS={"verification_email": (2, 3600)}):
            first = self.client.post(reverse("verify_email_notice"))
            second = self.client.post(reverse("verify_email_notice"))
            blocked = self.client.post(reverse("verify_email_notice"))

        self.assertEqual(first.status_code, 302)
        self.assertEqual(second.status_code, 302)
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(len(mail.outbox), 2)

    def test_resend_requires_login(self):
        self.client.logout()

        response = self.client.post(reverse("verify_email_notice"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])
        self.assertEqual(len(mail.outbox), 0)

    def test_verified_user_can_publish_after_confirming(self):
        self.client.get(
            reverse("verify_email", kwargs={"token": make_verification_token(self.user)})
        )

        response = self.client.get(reverse("create_post"))

        self.assertEqual(response.status_code, 200)

    def test_email_change_requires_new_confirmation(self):
        self.user.profile.email_verified_at = self.user.date_joined
        self.user.profile.save()

        self.client.post(
            reverse("settings"),
            {"section": "account", "email": "moved@example.com", "current_password": "test-pass-123"},
        )

        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "moved@example.com")
        self.assertIsNone(self.user.profile.email_verified_at)
        self.assertEqual(mail.outbox[0].to, ["moved@example.com"])


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    ANBLOQ_REQUIRE_EMAIL_VERIFICATION=False,
)
class VerificationSwitchedOffTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_registration_sends_no_mail_and_allows_publishing(self):
        response = self.client.post(reverse("register"), REGISTRATION)

        self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 0)
        user = User.objects.get(username="fresh_member")
        # The address is still recorded as unconfirmed for when the switch flips.
        self.assertIsNone(user.profile.email_verified_at)

        home = self.client.get(reverse("home"))
        self.assertNotContains(home, "verification-banner")
        self.assertEqual(self.client.get(reverse("create_post")).status_code, 200)

    def test_email_change_sends_no_mail(self):
        User.objects.create_user(
            username="mover", email="mover@example.com", password="test-pass-123"
        )
        self.client.login(username="mover", password="test-pass-123")

        self.client.post(
            reverse("settings"),
            {"section": "account", "email": "moved@example.com", "current_password": "test-pass-123"},
        )

        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(self.client.get(reverse("create_post")).status_code, 200)


@override_settings(GOOGLE_IDENTITY_CLIENT_ID="test-client.apps.googleusercontent.com")
class ProviderVerificationTests(TestCase):
    def setUp(self):
        cache.clear()

    @patch("accounts.views.verify_google_identity_token")
    def test_google_account_counts_as_verified(self, verify_token):
        verify_token.return_value = {
            "sub": "google-subject-verified",
            "email": "reader@example.com",
            "email_verified": True,
        }
        self.client.cookies["g_csrf_token"] = "csrf"
        self.client.post(
            reverse("google_login"),
            {"credential": "token", "g_csrf_token": "csrf"},
        )

        user = User.objects.get(email="reader@example.com")
        self.assertTrue(user_email_verified(user))

    @patch("accounts.views.fetch_github_identity")
    @override_settings(
        GITHUB_OAUTH_CLIENT_ID="github-client",
        GITHUB_OAUTH_CLIENT_SECRET="github-secret",
    )
    def test_github_account_counts_as_verified(self, fetch_identity):
        fetch_identity.return_value = {
            "subject": "4242",
            "email": "coder@example.com",
            "login": "coder",
        }
        self.client.get(reverse("github_login"))
        state = self.client.session["github_oauth"]["state"]
        self.client.get(reverse("github_callback"), {"state": state, "code": "abc"})

        user = User.objects.get(email="coder@example.com")
        self.assertTrue(user_email_verified(user))


class ResendBackendTests(TestCase):
    def test_posts_message_to_resend_api(self):
        captured = {}

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"id": "email-id"}'

        def fake_urlopen(request, timeout):
            captured["request"] = request
            captured["timeout"] = timeout
            return FakeResponse()

        message = mail.EmailMultiAlternatives(
            subject="Subject",
            body="Text body",
            from_email="Anbloq <noreply@example.com>",
            to=["reader@example.com"],
        )
        message.attach_alternative("<p>HTML body</p>", "text/html")

        with patch("anbloq.mail.urlopen", fake_urlopen):
            sent = ResendEmailBackend(api_key="re_test_key", timeout=5).send_messages(
                [message]
            )

        request = captured["request"]
        payload = json.loads(request.data)
        self.assertEqual(sent, 1)
        self.assertEqual(request.full_url, "https://api.resend.com/emails")
        self.assertEqual(request.get_header("Authorization"), "Bearer re_test_key")
        self.assertEqual(payload["to"], ["reader@example.com"])
        self.assertEqual(payload["html"], "<p>HTML body</p>")
        self.assertEqual(payload["text"], "Text body")
        self.assertEqual(captured["timeout"], 5)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    PASSWORD_RESET_TIMEOUT=3600,
)
class PasswordRecoveryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="recoverable", email="recoverable@example.com", password="old-pass-123"
        )

    def request_reset(self, email="recoverable@example.com"):
        return self.client.post(reverse("password_reset"), {"email": email}, secure=True)

    def reset_path(self):
        match = re.search(r"https://testserver(/accounts/reset/[^/]+/[^/]+/)", mail.outbox[0].body)
        self.assertIsNotNone(match)
        return match.group(1)

    def test_login_exposes_recovery_and_reset_pages_use_anbloq_templates(self):
        self.assertContains(self.client.get(reverse("login")), reverse("password_reset"))
        for name, template in (
            ("password_reset", "form"),
            ("password_reset_done", "done"),
            ("password_reset_complete", "complete"),
        ):
            response = self.client.get(reverse(name))
            self.assertTemplateUsed(response, f"accounts/password_reset_{template}.html")
            self.assertContains(response, 'class="auth-layout"')

    def test_sends_https_reset_link_with_html_and_plain_text(self):
        response = self.request_reset()
        self.assertRedirects(response, reverse("password_reset_done"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, [self.user.email])
        self.assertIn("Anbloq", message.subject)
        self.assertIn(self.reset_path(), message.alternatives[0].content)
        self.assertEqual(message.alternatives[0].mimetype, "text/html")
        self.assertNotIn("Django administration", message.alternatives[0].content)

    def test_unknown_address_has_same_response_and_receives_no_mail(self):
        response = self.request_reset("unknown@example.com")
        self.assertRedirects(response, reverse("password_reset_done"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 0)

    def test_link_changes_password_once(self):
        self.request_reset()
        path = self.reset_path()
        response = self.client.get(path, secure=True)
        self.assertEqual(response.status_code, 302)
        form_path = response.url
        self.assertTemplateUsed(self.client.get(form_path), "accounts/password_reset_confirm.html")
        response = self.client.post(form_path, {
            "new_password1": "new-secure-password-987",
            "new_password2": "new-secure-password-987",
        })
        self.assertRedirects(response, reverse("password_reset_complete"), fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("new-secure-password-987"))
        self.assertFalse(self.user.check_password("old-pass-123"))
        self.assertFalse(self.client.get(path).context["validlink"])

    def test_expired_link_is_rejected(self):
        self.request_reset()
        with override_settings(PASSWORD_RESET_TIMEOUT=-1):
            response = self.client.get(self.reset_path())
        self.assertFalse(response.context["validlink"])
        self.assertContains(response, "This reset link is not valid")

    def test_german_recovery_email(self):
        self.client.cookies["django_language"] = "de"
        with translation.override("de"):
            self.request_reset()
        self.assertIn("Passwort", mail.outbox[0].subject)
        self.assertIn("Dein Passwort bleibt", mail.outbox[0].body)


@override_settings(
    EMAIL_BACKEND="anbloq.mail.ResendEmailBackend",
    RESEND_API_KEY="re_test_key",
    DEFAULT_FROM_EMAIL="Anbloq <noreply@forum.example.org>",
    ANBLOQ_REQUIRE_EMAIL_VERIFICATION=True,
)
class ResendAccountFlowTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_registration_and_recovery_both_submit_multipart_mail_to_resend(self):
        payloads = []

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"id":"test-email"}'

        def send(request, timeout):
            payloads.append(json.loads(request.data))
            return Response()

        with patch("anbloq.mail.urlopen", side_effect=send):
            registration = self.client.post(reverse("register"), REGISTRATION, secure=True)
            self.assertEqual(registration.status_code, 302)
            self.client.logout()
            reset = self.client.post(reverse("password_reset"), {"email": REGISTRATION["email"]}, secure=True)
            self.assertEqual(reset.status_code, 302)
        self.assertEqual(len(payloads), 2)
        for payload in payloads:
            self.assertEqual(payload["from"], "Anbloq <noreply@forum.example.org>")
            self.assertEqual(payload["to"], ["fresh@example.com"])
            self.assertIn("https://testserver/accounts/", payload["text"])
            self.assertIn("https://testserver/accounts/", payload["html"])
