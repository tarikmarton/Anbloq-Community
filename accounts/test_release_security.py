from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth.models import User, AnonymousUser
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, RequestDataTooBig
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, TransactionTestCase, RequestFactory, override_settings
from django.db import connection, connections, close_old_connections
from django.http import Http404
from django.urls import reverse
from django.utils import timezone

from accounts.models import RateLimitBucket
from accounts.verification import send_verification_email
from anbloq.ratelimit import consume_rate_limit
from anbloq.uploads import BoundedUploadHandler
from billing.models import BillingCustomer, Subscription
from discussions.models import Category, Post, PostImage
from library.models import LibraryFile, LibraryFolder, LibraryShare
from library.services import store_uploads


@override_settings(ALLOWED_HOSTS=["testserver", "beta.forum.example.org", "www.forum.example.org", "forum.example.org"])
class ReleaseSecurityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("release-member", "release@example.com", "secure-pass-94831")
        self.client.force_login(self.user)

    def grant_premium(self):
        customer = BillingCustomer.objects.create(user=self.user, provider_customer_id="cus_release")
        return Subscription.objects.create(customer=customer, provider_subscription_id="sub_release", status="active", plan="premium")

    def test_database_rate_limit_survives_a_worker_cache_reset(self):
        self.assertFalse(consume_rate_limit("login:private@example.com", 1, 60))
        cache.clear()
        self.assertTrue(consume_rate_limit("login:private@example.com", 1, 60))
        self.assertNotIn("private", RateLimitBucket.objects.get().key)

    def test_expired_database_bucket_resets(self):
        consume_rate_limit("expiry", 1, 60)
        RateLimitBucket.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertFalse(consume_rate_limit("expiry", 1, 60))
        self.assertTrue(consume_rate_limit("expiry", 1, 60))

    def test_cleanup_preserves_a_bucket_refreshed_after_expiry_scan(self):
        consume_rate_limit("expired", 1, 60)
        RateLimitBucket.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        filter_buckets = RateLimitBucket.objects.filter

        def refresh_before_cleanup(**kwargs):
            if "key__in" in kwargs:
                self.assertFalse(consume_rate_limit("expired", 1, 60))
            return filter_buckets(**kwargs)

        with patch.object(RateLimitBucket.objects, "filter", side_effect=refresh_before_cleanup):
            self.assertFalse(consume_rate_limit("new", 1, 60))
        self.assertTrue(consume_rate_limit("expired", 1, 60))

    def test_byte_budget_is_enforced(self):
        self.assertFalse(consume_rate_limit("bytes", 10, 60, amount=7))
        self.assertTrue(consume_rate_limit("bytes", 10, 60, amount=4))
        self.assertFalse(consume_rate_limit("bytes", 10, 60, amount=3))

    def test_free_and_badge_accounts_cannot_mutate_library(self):
        for plan in (None, "badge"):
            if plan:
                subscription = self.grant_premium()
                subscription.plan = plan
                subscription.save()
                self.user = User.objects.get(pk=self.user.pk)
                self.client.force_login(self.user)
            response = self.client.post(reverse("library:create_folder"), {"name": "Blocked"})
            self.assertRedirects(response, reverse("library:index"))
            self.assertFalse(LibraryFolder.objects.exists())
        self.assertNotContains(self.client.get(reverse("library:index")), "View Premium")

    def test_service_also_rejects_free_uploads(self):
        with self.assertRaises(PermissionDenied):
            store_uploads(self.user, [SimpleUploadedFile("no.txt", b"no")])

    def test_premium_writes_still_require_csrf_protection(self):
        self.grant_premium()
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.post(reverse("library:create_folder"), {"name": "Forged"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(LibraryFolder.objects.exists())

    @override_settings(ANBLOQ_REQUIRE_EMAIL_VERIFICATION=True)
    def test_unverified_premium_cannot_upload(self):
        self.grant_premium()
        response = self.client.post(reverse("library:upload"), {"files": SimpleUploadedFile("no.txt", b"no")})
        self.assertRedirects(response, reverse("verify_email_notice"))
        self.assertFalse(LibraryFile.objects.exists())

    def test_expired_subscription_disables_existing_share_links(self):
        subscription = self.grant_premium()
        folder = LibraryFolder.objects.create(owner=self.user, name="Shared")
        share = LibraryShare.objects.create(owner=self.user, folder=folder, link_token=LibraryShare.new_link_token())
        subscription.status = "canceled"
        subscription.save()
        self.client.logout()
        self.assertEqual(self.client.get(reverse("library:shared", args=[share.link_token])).status_code, 404)

    @override_settings(ANBLOQ_RATE_LIMITS={"publish": (1, 60)})
    def test_legacy_and_current_create_routes_share_the_limit(self):
        first = self.client.post("/blogs/new/", {})
        second = self.client.post("/posts/new/", {})
        self.assertNotEqual(first.status_code, 429)
        self.assertEqual(second.status_code, 429)

    @override_settings(ANBLOQ_LIBRARY_UPLOAD_TOTAL_BYTES=3)
    def test_upload_handler_rejects_bytes_without_a_content_length(self):
        request = RequestFactory().post("/library/upload/")
        handler = BoundedUploadHandler(request)
        handler.receive_data_chunk(b"123", 0)
        with self.assertRaises(RequestDataTooBig):
            handler.receive_data_chunk(b"4", 3)

    @override_settings(ANBLOQ_UPLOAD_TOTAL_BYTES=3, DATA_UPLOAD_MAX_MEMORY_SIZE=1)
    def test_request_size_limit_rejects_before_form_processing(self):
        response = self.client.post(reverse("register"), b"12345", content_type="application/octet-stream")
        self.assertEqual(response.status_code, 413)

    @override_settings(SITE_URL="https://forum.example.org", CANONICAL_REDIRECT=True)
    def test_beta_and_www_permanently_redirect_to_main_with_path_and_query_preserved(self):
        for host in ("beta.forum.example.org", "www.forum.example.org"):
            for method in (self.client.get, self.client.head):
                with self.subTest(host=host, method=method.__name__):
                    response = method("/archive/?sort=oldest&lang=de", HTTP_HOST=host, secure=True)
                    self.assertEqual(response.status_code, 301)
                    self.assertEqual(response["Location"], "https://forum.example.org/archive/?sort=oldest&lang=de")
        self.assertEqual(self.client.get("/about/", HTTP_HOST="forum.example.org", secure=True).status_code, 200)

    @override_settings(SITE_URL="https://forum.example.org", CANONICAL_REDIRECT=True, ANBLOQ_REQUIRE_EMAIL_VERIFICATION=True)
    def test_verification_and_reset_emails_use_the_public_domain(self):
        from django.core import mail
        request = RequestFactory().get("/", HTTP_HOST="beta.forum.example.org", secure=True)
        with override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"):
            self.assertTrue(send_verification_email(request, self.user))
            self.client.post(reverse("password_reset"), {"email": self.user.email}, HTTP_HOST="beta.forum.example.org", secure=True)
        self.assertEqual(len(mail.outbox), 2)
        for message in mail.outbox:
            self.assertIn("https://forum.example.org/accounts/", message.body)
            self.assertNotIn("https://beta.forum.example.org/accounts/", message.body)

    @override_settings(SITE_URL="https://forum.example.org", CANONICAL_REDIRECT=True, STRIPE_WEBHOOK_SECRET="")
    def test_legacy_host_webhook_posts_are_processed_without_redirecting(self):
        response = self.client.post("/billing/webhook/", HTTP_HOST="beta.forum.example.org", secure=True)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("Location", response)

    def test_nsfw_pdf_cannot_bypass_detail_gate(self):
        category = Category.objects.create(name="Adult export check")
        post = Post.objects.create(title="Private adult content", content="Secret", author=self.user, category=category, is_nsfw=True)
        self.client.logout()
        self.assertRedirects(self.client.get(reverse("post_pdf", args=[post.slug])), post.get_absolute_url())

    def test_private_media_cannot_be_reached_through_alternate_paths(self):
        from anbloq.urls import serve_public_media
        request = RequestFactory().get("/media/")
        for path in ("Premium/1/file.pdf", "public/../premium/1/file.pdf", "public/../library/file.txt", "public/.secret"):
            with self.subTest(path=path), self.assertRaises(Http404):
                serve_public_media(request, path)

    def test_direct_nsfw_image_cannot_bypass_detail_gate(self):
        from anbloq.urls import serve_public_media
        category = Category.objects.create(name="Adult media check")
        post = Post.objects.create(title="Adult media", content="Secret", author=self.user, category=category, is_nsfw=True)
        image = PostImage.objects.create(post=post, image="posts/1/display.webp", thumbnail="posts/1/feed.webp", width=1, height=1, original_name="secret.webp")
        request = RequestFactory().get("/media/posts/1/display.webp")
        request.user = AnonymousUser()
        with self.assertRaises(Http404):
            serve_public_media(request, image.image.name)


class AccountTakeoverHardeningTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", "owner@example.com", "secure-pass-94831")
        self.client.force_login(self.user)

    def change_email(self, **extra):
        return self.client.post(
            reverse("settings"),
            {"section": "account", "email": "attacker@example.com", **extra},
        )

    def test_email_change_requires_current_password(self):
        for extra in ({}, {"current_password": "wrong-password"}):
            response = self.change_email(**extra)
            self.assertEqual(response.status_code, 200)
            self.user.refresh_from_db()
            self.assertEqual(self.user.email, "owner@example.com")

        response = self.change_email(current_password="secure-pass-94831")
        self.assertRedirects(response, reverse("settings"), fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "attacker@example.com")

    def test_provider_only_account_changes_email_without_password(self):
        self.user.set_unusable_password()
        self.user.save()
        self.client.force_login(self.user)

        self.change_email()

        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "attacker@example.com")

    def test_profile_image_links_require_https(self):
        from accounts.forms import ProfileSettingsForm

        form = ProfileSettingsForm(
            {"profile_image": "http://tracker.example/pixel.png", "banner_image": "https://cdn.example/b.png"},
            instance=self.user.profile,
            user=self.user,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("profile_image", form.errors)
        self.assertNotIn("banner_image", form.errors)


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locking; exercised in CI.")
class ConcurrentRateLimitTests(TransactionTestCase):
    def test_concurrent_workers_cannot_exceed_the_shared_budget(self):
        def consume(_index):
            close_old_connections()
            try:
                return consume_rate_limit("concurrent-workers", 8, 60)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=4) as workers:
            blocked = list(workers.map(consume, range(32)))
        self.assertEqual(blocked.count(False), 8)
