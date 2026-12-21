from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from anbloq.ratelimit import client_ip, consume_rate_limit

from .models import GitHubIdentity, GoogleIdentity, RateLimitBucket
from .views import verify_google_identity_token


@override_settings(GOOGLE_IDENTITY_CLIENT_ID="test-client.apps.googleusercontent.com")
class GoogleIdentityTests(TestCase):
    verified_identity = {
        "sub": "google-subject-123",
        "email": "reader@example.com",
        "email_verified": True,
    }

    def confirm_age(self):
        session = self.client.session
        session["age_confirmed"] = True
        session.save()

    def google_post(self, data=None, next_url=""):
        self.client.cookies["g_csrf_token"] = "google-csrf-token"
        payload = {
            "credential": "signed-google-id-token",
            "g_csrf_token": "google-csrf-token",
        }
        payload.update(data or {})
        url = reverse("google_login")
        if next_url:
            url = f"{url}?next={next_url}"
        return self.client.post(url, payload)

    def test_login_page_offers_button_and_one_tap_when_configured(self):
        self.confirm_age()

        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "https://accounts.google.com/gsi/client?hl=en")
        self.assertContains(response, 'id="g_id_onload"')
        self.assertContains(response, 'class="g_id_signin"')
        self.assertContains(response, 'data-auto_prompt="true"')
        self.assertContains(response, 'data-use_fedcm_for_button="true"')
        self.assertContains(response, "test-client.apps.googleusercontent.com")

    @patch("accounts.views.verify_google_identity_token")
    def test_google_button_preserves_return_path_without_changing_callback_uri(self, verify_token):
        return_path = reverse("saved_posts")
        response = self.client.get(reverse("login"), {"next": return_path})
        self.assertContains(response, f'data-state="{return_path}"')
        self.assertContains(response, 'data-auto_prompt="false"')
        self.assertEqual(
            urlparse(response.context["google_identity_login_uri"]).path,
            reverse("google_login"),
        )
        self.assertEqual(urlparse(response.context["google_identity_login_uri"]).query, "")

        verify_token.return_value = self.verified_identity
        response = self.google_post({"state": return_path})
        self.assertRedirects(response, return_path, fetch_redirect_response=False)

    @override_settings(SITE_URL="https://forum.example.org")
    def test_guest_home_offers_google_with_registered_callback_and_no_eager_script(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, "data-guest-auth-dialog")
        self.assertContains(response, f'href="{reverse("login")}"')
        self.assertContains(response, f'href="{reverse("register")}"')
        self.assertContains(response, 'data-login_uri="https://forum.example.org/accounts/google/"')
        self.assertContains(response, 'data-ux_mode="redirect"')
        self.assertContains(response, 'data-auto_prompt="false"')
        self.assertContains(response, "data-google-signin-load")
        self.assertNotContains(response, '<script src="https://accounts.google.com')

        self.client.force_login(User.objects.create_user(username="returning-reader"))
        self.assertNotContains(self.client.get(reverse("home")), "data-guest-auth-dialog")

    @override_settings(GOOGLE_IDENTITY_CLIENT_ID="")
    def test_guest_dialog_remains_available_without_google_configuration(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, "data-guest-auth-dialog")
        self.assertNotContains(response, "data-google-signin-load")

    @patch("accounts.views.google_auth_requests.Request")
    @patch("accounts.views.id_token.verify_oauth2_token")
    def test_backend_verifier_uses_configured_google_audience(
        self, verify_token, request_class
    ):
        verify_token.return_value = self.verified_identity

        result = verify_google_identity_token("signed-google-id-token")

        self.assertEqual(result, self.verified_identity)
        verify_token.assert_called_once_with(
            "signed-google-id-token",
            request_class.return_value,
            "test-client.apps.googleusercontent.com",
        )

    @override_settings(GOOGLE_IDENTITY_CLIENT_ID="")
    def test_login_page_keeps_password_login_without_google_configuration(self):
        self.confirm_age()

        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "accounts.google.com/gsi/client")
        self.assertNotContains(response, 'id="g_id_onload"')
        self.assertContains(response, 'type="password"')

    @patch("accounts.views.verify_google_identity_token")
    def test_google_login_rejects_csrf_mismatch_before_token_verification(
        self, verify_token
    ):
        self.client.cookies["g_csrf_token"] = "cookie-token"

        response = self.client.post(
            reverse("google_login"),
            {
                "credential": "signed-google-id-token",
                "g_csrf_token": "body-token",
            },
        )

        self.assertEqual(response.status_code, 400)
        verify_token.assert_not_called()

    @patch("accounts.views.verify_google_identity_token", side_effect=ValueError)
    def test_google_login_rejects_invalid_id_token(self, verify_token):
        response = self.google_post()

        self.assertRedirects(
            response,
            f"{reverse('login')}?next=%2F",
            fetch_redirect_response=False,
        )
        self.assertFalse(GoogleIdentity.objects.exists())

    @patch("accounts.views.verify_google_identity_token")
    def test_google_login_creates_pseudonymous_account(self, verify_token):
        verify_token.return_value = self.verified_identity

        response = self.google_post()

        self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)
        identity = GoogleIdentity.objects.select_related("user").get(
            subject=self.verified_identity["sub"]
        )
        self.assertEqual(identity.email, self.verified_identity["email"])
        self.assertEqual(identity.user.email, self.verified_identity["email"])
        self.assertTrue(identity.user.username.startswith("member-"))
        self.assertFalse(identity.user.has_usable_password())
        self.assertEqual(
            int(self.client.session["_auth_user_id"]),
            identity.user_id,
        )

    @patch("accounts.views.verify_google_identity_token")
    def test_google_login_reuses_subject_instead_of_email(self, verify_token):
        user = User.objects.create_user(
            username="known-reader",
            email="old-address@example.com",
        )
        GoogleIdentity.objects.create(
            user=user,
            subject=self.verified_identity["sub"],
            email="old-address@example.com",
        )
        verify_token.return_value = self.verified_identity

        response = self.google_post()

        self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)
        self.assertEqual(
            GoogleIdentity.objects.filter(subject=self.verified_identity["sub"]).count(),
            1,
        )
        self.assertFalse(
            User.objects.filter(
                email=self.verified_identity["email"],
            )
            .exclude(pk=user.pk)
            .exists()
        )
        self.assertEqual(
            int(self.client.session["_auth_user_id"]),
            user.pk,
        )
        user.google_identity.refresh_from_db()
        self.assertEqual(user.google_identity.email, self.verified_identity["email"])

    @patch("accounts.views.verify_google_identity_token")
    def test_google_email_never_silently_links_existing_password_account(
        self, verify_token
    ):
        User.objects.create_user(
            username="password-reader",
            email=self.verified_identity["email"],
            password="test-pass-123",
        )
        verify_token.return_value = self.verified_identity

        response = self.google_post()

        self.assertRedirects(
            response,
            f"{reverse('login')}?next=%2F",
            fetch_redirect_response=False,
        )
        self.assertFalse(GoogleIdentity.objects.exists())
        self.assertNotIn("_auth_user_id", self.client.session)

    @patch("accounts.views.verify_google_identity_token")
    def test_google_login_requires_verified_email(self, verify_token):
        verify_token.return_value = {
            **self.verified_identity,
            "email_verified": False,
        }

        response = self.google_post()

        self.assertRedirects(
            response,
            f"{reverse('login')}?next=%2F",
            fetch_redirect_response=False,
        )
        self.assertFalse(
            User.objects.filter(email=self.verified_identity["email"]).exists()
        )

    @patch("accounts.views.verify_google_identity_token")
    def test_google_login_does_not_authenticate_inactive_identity(self, verify_token):
        user = User.objects.create_user(
            username="inactive-reader",
            email=self.verified_identity["email"],
            is_active=False,
        )
        GoogleIdentity.objects.create(
            user=user,
            subject=self.verified_identity["sub"],
            email=self.verified_identity["email"],
        )
        verify_token.return_value = self.verified_identity

        response = self.google_post()

        self.assertRedirects(
            response,
            f"{reverse('login')}?next=%2F",
            fetch_redirect_response=False,
        )
        self.assertNotIn("_auth_user_id", self.client.session)

    @patch("accounts.views.verify_google_identity_token")
    def test_google_login_rejects_external_next_redirect(self, verify_token):
        verify_token.return_value = self.verified_identity

        response = self.google_post({"state": "https://evil.example/phishing"})

        self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)


@override_settings(
    GOOGLE_IDENTITY_CLIENT_ID="",
    GITHUB_OAUTH_CLIENT_ID="github-client",
    GITHUB_OAUTH_CLIENT_SECRET="github-secret",
)
class GitHubIdentityTests(TestCase):
    identity = {
        "subject": "424242",
        "email": "github-reader@example.com",
        "login": "archive-reader",
    }

    def begin_login(self, next_url=""):
        url = reverse("github_login")
        if next_url:
            url = f"{url}?next={next_url}"
        return self.client.get(url)

    def test_login_page_offers_github_when_configured(self):
        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Continue with GitHub")
        self.assertContains(response, reverse("github_login"))

    def test_start_uses_state_and_pkce(self):
        response = self.begin_login(reverse("saved_posts"))

        self.assertEqual(response.status_code, 302)
        query = parse_qs(urlparse(response["Location"]).query)
        self.assertEqual(query["client_id"], ["github-client"])
        self.assertEqual(query["scope"], ["user:email"])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(query["state"], [self.client.session["github_oauth"]["state"]])
        self.assertEqual(self.client.session["github_oauth"]["next"], reverse("saved_posts"))

    @patch("accounts.views.fetch_github_identity")
    def test_callback_creates_pseudonymous_account(self, fetch_identity):
        fetch_identity.return_value = self.identity
        self.begin_login()
        state = self.client.session["github_oauth"]["state"]

        response = self.client.get(
            reverse("github_callback"),
            {"state": state, "code": "temporary-code"},
        )

        self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)
        identity = GitHubIdentity.objects.select_related("user").get(subject="424242")
        self.assertEqual(identity.login, "archive-reader")
        self.assertTrue(identity.user.username.startswith("member-"))
        self.assertFalse(identity.user.has_usable_password())

    @patch("accounts.views.fetch_github_identity")
    def test_callback_never_silently_links_existing_email(self, fetch_identity):
        User.objects.create_user(
            username="existing-reader",
            email=self.identity["email"],
            password="test-pass-123",
        )
        fetch_identity.return_value = self.identity
        self.begin_login()
        state = self.client.session["github_oauth"]["state"]

        response = self.client.get(
            reverse("github_callback"),
            {"state": state, "code": "temporary-code"},
        )

        self.assertRedirects(
            response,
            f"{reverse('login')}?next=%2F",
            fetch_redirect_response=False,
        )
        self.assertFalse(GitHubIdentity.objects.exists())


class RateLimitHelperTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_consume_rate_limit_blocks_after_limit(self):
        self.assertFalse(consume_rate_limit("test-rl", 1, 60))
        self.assertTrue(consume_rate_limit("test-rl", 1, 60))

    def test_zero_limit_disables_blocking(self):
        self.assertFalse(consume_rate_limit("test-rl-off", 0, 60))
        self.assertFalse(consume_rate_limit("test-rl-off", 0, 60))

    def test_client_ip_ignores_xff_when_untrusted(self):
        request = RequestFactory().post(
            "/",
            REMOTE_ADDR="10.0.0.9",
            HTTP_X_FORWARDED_FOR="203.0.113.1, 10.0.0.9",
        )
        with override_settings(ANBLOQ_TRUST_X_FORWARDED_FOR=False):
            self.assertEqual(client_ip(request), "10.0.0.9")

    def test_client_ip_uses_rightmost_xff_hop_when_trusted(self):
        request = RequestFactory().post(
            "/",
            REMOTE_ADDR="10.0.0.9",
            HTTP_X_FORWARDED_FOR="203.0.113.1, 198.51.100.20",
        )
        with override_settings(ANBLOQ_TRUST_X_FORWARDED_FOR=True):
            self.assertEqual(client_ip(request), "198.51.100.20")

    def test_client_ip_skips_empty_xff_hops(self):
        request = RequestFactory().post(
            "/",
            REMOTE_ADDR="10.0.0.9",
            HTTP_X_FORWARDED_FOR="203.0.113.1, , 198.51.100.20, ",
        )
        with override_settings(ANBLOQ_TRUST_X_FORWARDED_FOR=True):
            self.assertEqual(client_ip(request), "198.51.100.20")


class SensitiveActionRateLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="rate-limited",
            email="rate-limited@example.com",
            password="test-pass-123",
        )

    def test_login_post_is_rate_limited_get_is_not(self):
        with override_settings(ANBLOQ_RATE_LIMITS={"login": (1, 60)}):
            allowed = self.client.post(
                reverse("login"),
                {"username": "rate-limited", "password": "wrong-password"},
            )
            blocked = self.client.post(
                reverse("login"),
                {"username": "rate-limited", "password": "wrong-password"},
            )
            login_page = self.client.get(reverse("login"))

        self.assertNotEqual(allowed.status_code, 429)
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked["Retry-After"], "60")
        self.assertContains(blocked, "Too many attempts", status_code=429)
        self.assertEqual(login_page.status_code, 200)

    def test_register_post_is_rate_limited(self):
        payload = {
            "username": "new-member",
            "email": "not-an-email",
            "password1": "x",
            "password2": "y",
            "safety_check": "",
        }
        with override_settings(ANBLOQ_RATE_LIMITS={"register": (1, 60)}):
            allowed = self.client.post(reverse("register"), payload)
            blocked = self.client.post(reverse("register"), payload)

        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(blocked.status_code, 429)

    def test_register_limit_ignores_spoofed_xff_prefix(self):
        payload = {
            "username": "new-member",
            "email": "not-an-email",
            "password1": "x",
            "password2": "y",
            "safety_check": "",
        }
        with override_settings(
            ANBLOQ_TRUST_X_FORWARDED_FOR=True,
            ANBLOQ_RATE_LIMITS={"register": (1, 60)},
        ):
            allowed = self.client.post(
                reverse("register"),
                payload,
                REMOTE_ADDR="10.0.0.9",
                HTTP_X_FORWARDED_FOR="203.0.113.1, 198.51.100.20",
            )
            blocked = self.client.post(
                reverse("register"),
                payload,
                REMOTE_ADDR="10.0.0.9",
                HTTP_X_FORWARDED_FOR="192.0.2.55, 198.51.100.20",
            )

        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(blocked.status_code, 429)

    def test_password_reset_post_is_rate_limited(self):
        with override_settings(ANBLOQ_RATE_LIMITS={"password_reset": (1, 60)}):
            allowed = self.client.post(
                reverse("password_reset"),
                {"email": "rate-limited@example.com"},
            )
            blocked = self.client.post(
                reverse("password_reset"),
                {"email": "rate-limited@example.com"},
            )

        self.assertIn(allowed.status_code, {200, 302})
        self.assertEqual(blocked.status_code, 429)

    def test_separate_ips_do_not_share_an_ip_login_limit(self):
        with override_settings(ANBLOQ_RATE_LIMITS={"login": (1, 60)}):
            first = self.client.post(
                reverse("login"),
                {"username": "alice", "password": "wrong-password"},
                REMOTE_ADDR="10.0.0.1",
            )
            second = self.client.post(
                reverse("login"),
                {"username": "bob", "password": "wrong-password"},
                REMOTE_ADDR="10.0.0.2",
            )

        self.assertNotEqual(first.status_code, 429)
        self.assertNotEqual(second.status_code, 429)

    def test_login_limit_follows_username_across_ips(self):
        payload = {"username": "rate-limited", "password": "wrong-password"}
        with override_settings(ANBLOQ_RATE_LIMITS={"login": (1, 60)}):
            first = self.client.post(reverse("login"), payload, REMOTE_ADDR="10.0.0.1")
            second = self.client.post(reverse("login"), payload, REMOTE_ADDR="10.0.0.2")

        self.assertNotEqual(first.status_code, 429)
        self.assertEqual(second.status_code, 429)


@override_settings(GOOGLE_IDENTITY_CLIENT_ID="test-client.apps.googleusercontent.com")
class GoogleOAuthRateLimitTests(TestCase):
    def setUp(self):
        cache.clear()

    @patch("accounts.views.verify_google_identity_token", side_effect=ValueError("bad token"))
    def test_google_login_post_is_rate_limited(self, verify_token):
        self.client.cookies["g_csrf_token"] = "google-csrf-token"
        payload = {
            "credential": "signed-google-id-token",
            "g_csrf_token": "google-csrf-token",
        }
        with override_settings(ANBLOQ_RATE_LIMITS={"oauth": (1, 60)}):
            allowed = self.client.post(reverse("google_login"), payload)
            blocked = self.client.post(reverse("google_login"), payload)

        self.assertNotEqual(allowed.status_code, 429)
        self.assertEqual(blocked.status_code, 429)

    @patch("accounts.views.verify_google_identity_token", side_effect=ValueError("bad token"))
    def test_google_login_limit_ignores_spoofed_xff_prefix(self, verify_token):
        self.client.cookies["g_csrf_token"] = "google-csrf-token"
        payload = {
            "credential": "signed-google-id-token",
            "g_csrf_token": "google-csrf-token",
        }
        with override_settings(
            ANBLOQ_TRUST_X_FORWARDED_FOR=True,
            ANBLOQ_RATE_LIMITS={"oauth": (1, 60)},
        ):
            allowed = self.client.post(
                reverse("google_login"),
                payload,
                REMOTE_ADDR="10.0.0.9",
                HTTP_X_FORWARDED_FOR="203.0.113.1, 198.51.100.20",
            )
            blocked = self.client.post(
                reverse("google_login"),
                payload,
                REMOTE_ADDR="10.0.0.9",
                HTTP_X_FORWARDED_FOR="192.0.2.55, 198.51.100.20",
            )

        self.assertNotEqual(allowed.status_code, 429)
        self.assertEqual(blocked.status_code, 429)


@override_settings(
    GOOGLE_IDENTITY_CLIENT_ID="",
    GITHUB_OAUTH_CLIENT_ID="github-client",
    GITHUB_OAUTH_CLIENT_SECRET="github-secret",
)
class GitHubOAuthRateLimitTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_github_login_is_rate_limited(self):
        with override_settings(ANBLOQ_RATE_LIMITS={"oauth": (1, 60)}):
            allowed = self.client.get(reverse("github_login"))
            blocked = self.client.get(reverse("github_login"))

        self.assertEqual(allowed.status_code, 302)
        self.assertEqual(blocked.status_code, 429)

    def test_github_login_limit_ignores_spoofed_xff_prefix(self):
        with override_settings(
            ANBLOQ_TRUST_X_FORWARDED_FOR=True,
            ANBLOQ_RATE_LIMITS={"oauth": (1, 60)},
        ):
            allowed = self.client.get(
                reverse("github_login"),
                REMOTE_ADDR="10.0.0.9",
                HTTP_X_FORWARDED_FOR="203.0.113.1, 198.51.100.20",
            )
            blocked = self.client.get(
                reverse("github_login"),
                REMOTE_ADDR="10.0.0.9",
                HTTP_X_FORWARDED_FOR="192.0.2.55, 198.51.100.20",
            )

        self.assertEqual(allowed.status_code, 302)
        self.assertEqual(blocked.status_code, 429)

    @patch("accounts.views.fetch_github_identity", side_effect=ValueError("denied"))
    def test_github_callback_is_rate_limited(self, fetch_identity):
        self.client.get(reverse("github_login"))
        state = self.client.session["github_oauth"]["state"]
        cache.clear()
        RateLimitBucket.objects.all().delete()
        with override_settings(ANBLOQ_RATE_LIMITS={"oauth": (1, 60)}):
            allowed = self.client.get(
                reverse("github_callback"),
                {"state": state, "code": "temporary-code"},
            )
            blocked = self.client.get(
                reverse("github_callback"),
                {"state": state, "code": "temporary-code"},
            )

        self.assertNotEqual(allowed.status_code, 429)
        self.assertEqual(blocked.status_code, 429)


class ProfileTabsTests(TestCase):
    def setUp(self):
        self.member = User.objects.create_user("tabbed", password="test-pass-123")

    def profile_url(self, **query):
        url = reverse("profile", args=[self.member.username])
        return f"{url}?tab={query['tab']}" if query else url

    def test_sources_tab_lists_public_sources(self):
        from sources.models import SourceLibraryEntry

        SourceLibraryEntry.objects.create(
            owner=self.member, title="Archived treaty text", url="https://example.com/treaty"
        )

        blogs = self.client.get(self.profile_url())
        sources = self.client.get(self.profile_url(tab="sources"))

        self.assertContains(blogs, 'class="profile-tabs"')
        self.assertNotContains(blogs, "Archived treaty text")
        self.assertEqual(sources.context["profile_tab"], "sources")
        self.assertContains(sources, "Archived treaty text")

    def test_sources_tab_is_hidden_from_visitors_without_public_sources(self):
        response = self.client.get(self.profile_url(tab="sources"))

        self.assertEqual(response.context["profile_tab"], "blogs")
        self.assertFalse(response.context["show_sources_tab"])
        self.assertNotContains(response, 'href="?tab=sources')

    def test_owner_always_sees_sources_tab(self):
        self.client.force_login(self.member)

        response = self.client.get(self.profile_url(tab="sources"))

        self.assertEqual(response.context["profile_tab"], "sources")
        self.assertContains(response, reverse("create_library_source"))
