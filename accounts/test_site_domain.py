"""Production-domain defaults, including settings loaded outside DEBUG mode."""

import os
import runpy
from pathlib import Path
from unittest.mock import patch

from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from anbloq.seo import CanonicalHostMiddleware, absolute_url


class SiteDomainSettingsTests(SimpleTestCase):
    def load_settings(self, **overrides):
        environ = {
            "DJANGO_DEBUG": "false",
            "DJANGO_SECRET_KEY": "domain-tests-only-not-used-in-production",
            "DATABASE_URL": "postgresql://test:test@localhost/domain_test",
            **overrides,
        }
        path = Path(__file__).resolve().parent.parent / "anbloq" / "settings.py"
        with patch.dict(os.environ, environ, clear=True):
            return runpy.run_path(str(path))

    def test_production_never_inherits_a_different_operators_domain(self):
        for overrides in ({}, {"ANBLOQ_SITE_URL": "  "}):
            with self.subTest(overrides=overrides):
                config = self.load_settings(**overrides)
                self.assertEqual(config["SITE_URL"], "")
                self.assertTrue(config["CANONICAL_REDIRECT"])
                self.assertEqual(config["ALLOWED_HOSTS"], ["localhost", "127.0.0.1", "[::1]"])
                self.assertEqual(config["CSRF_TRUSTED_ORIGINS"], [])
                self.assertFalse(config["PROVIDER_EMAIL"])
                self.assertFalse(config["PROVIDER_ADDRESS"])

    def test_operator_details_are_loaded_from_environment(self):
        config = self.load_settings(
            ANBLOQ_PROVIDER_NAME="Example Association",
            ANBLOQ_PROVIDER_PHONE="+1 555 0100",
            ANBLOQ_PROVIDER_EMAIL="office@example.org",
            ANBLOQ_PROVIDER_ADDRESS="Main Street 1 | Example City | ",
        )
        self.assertEqual(config["PROVIDER_NAME"], "Example Association")
        self.assertEqual(config["PROVIDER_ADDRESS"], ("Main Street 1", "Example City"))
        self.assertEqual(config["PROVIDER_EMAIL"], "office@example.org")
        self.assertEqual(config["PROVIDER_PHONE"], "+1 555 0100")

    def test_explicit_main_domain_is_not_overridden_by_beta(self):
        config = self.load_settings(ANBLOQ_SITE_URL=" https://forum.example.org/ ")
        self.assertEqual(config["SITE_URL"], "https://forum.example.org")

    def test_isolated_staging_can_still_set_its_own_origin(self):
        config = self.load_settings(ANBLOQ_SITE_URL="https://staging.example.com")
        self.assertEqual(config["SITE_URL"], "https://staging.example.com")
        self.assertIn("staging.example.com", config["ALLOWED_HOSTS"])
        self.assertIn("https://staging.example.com", config["CSRF_TRUSTED_ORIGINS"])

    def test_local_development_keeps_request_based_urls(self):
        config = self.load_settings(DJANGO_DEBUG="true")
        self.assertEqual(config["SITE_URL"], "")
        self.assertFalse(config["CANONICAL_REDIRECT"])


@override_settings(
    SITE_URL="https://forum.example.org",
    CANONICAL_REDIRECT=True,
    ALLOWED_HOSTS=["forum.example.org", "www.forum.example.org", "beta.forum.example.org", "localhost"],
)
class CanonicalDomainTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.middleware = CanonicalHostMiddleware(lambda request: HttpResponse("ok"))

    def test_aliases_preserve_encoded_paths_queries_and_language_on_get_and_head(self):
        path = "/archive/?q=old%20threads&sort=oldest&lang=de"
        for host in ("beta.forum.example.org", "www.forum.example.org"):
            for method in (self.factory.get, self.factory.head):
                with self.subTest(host=host, method=method.__name__):
                    response = self.middleware(method(path, HTTP_HOST=host, secure=True))
                    self.assertEqual(response.status_code, 301)
                    self.assertEqual(response["Location"], f"https://forum.example.org{path}")

    def test_main_domain_does_not_redirect_and_local_health_checks_keep_working(self):
        for host in ("forum.example.org", "localhost"):
            with self.subTest(host=host):
                response = self.middleware(self.factory.get("/about/", HTTP_HOST=host, secure=True))
                self.assertEqual(response.status_code, 200)

    def test_old_host_posts_reach_the_application_without_losing_their_body(self):
        request = self.factory.post("/billing/webhook/", b"signed-event", content_type="application/json", HTTP_HOST="beta.forum.example.org", secure=True)
        response = CanonicalHostMiddleware(lambda req: HttpResponse(req.body))(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"signed-event")

    def test_links_use_main_origin_even_when_request_came_from_beta(self):
        request = self.factory.get("/", HTTP_HOST="beta.forum.example.org", secure=True)
        self.assertEqual(absolute_url(request, "/accounts/reset/token/"), "https://forum.example.org/accounts/reset/token/")
