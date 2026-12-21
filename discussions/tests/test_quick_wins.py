import json
from datetime import date, timedelta
from xml.etree import ElementTree

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ..models import Category, Post, Tag
from ..models.taxonomy import ADULT_FORUM_SLUG


class FounderEraTests(TestCase):
    def setUp(self):
        self.member = User.objects.create_user(username="pioneer", password="test-pass-123")

    @override_settings(FOUNDER_ERA_UNTIL=date(2999, 12, 31))
    def test_founder_label_shows_on_profile_names_and_registration(self):
        profile = self.client.get(reverse("profile", args=[self.member.username]))
        register = self.client.get(reverse("register"))

        # The badge beside the name carries the label; no separate pill.
        self.assertNotContains(profile, "profile-role")
        self.assertContains(profile, "member-badge--founder")
        self.assertContains(register, "keep the Founder-Era label permanently")

    @override_settings(FOUNDER_ERA_UNTIL=date(2000, 1, 1))
    def test_members_after_the_founder_era_get_no_label(self):
        profile = self.client.get(reverse("profile", args=[self.member.username]))
        register = self.client.get(reverse("register"))

        self.assertNotContains(profile, "member-badge--founder")
        self.assertNotContains(register, "Founder-Era label")

    @override_settings(FOUNDER_ERA_UNTIL=date(2999, 12, 31))
    def test_early_joiners_keep_the_label_by_join_date(self):
        self.member.date_joined = timezone.now() - timedelta(days=400)
        self.member.save(update_fields=["date_joined"])

        with override_settings(FOUNDER_ERA_UNTIL=timezone.localdate() - timedelta(days=30)):
            profile = self.client.get(reverse("profile", args=[self.member.username]))

        self.assertContains(profile, "member-badge--founder")


class RoleBadgeTests(TestCase):
    def test_admins_and_moderators_get_distinct_badges(self):
        admin = User.objects.create_user(username="root", password="test-pass-123", is_staff=True, is_superuser=True)
        moderator = User.objects.create_user(username="warden", password="test-pass-123", is_staff=True)
        member = User.objects.create_user(username="reader", password="test-pass-123")

        admin_page = self.client.get(reverse("profile", args=[admin.username]))
        moderator_page = self.client.get(reverse("profile", args=[moderator.username]))
        member_page = self.client.get(reverse("profile", args=[member.username]))

        self.assertContains(admin_page, "member-badge--admin")
        self.assertNotContains(admin_page, "member-badge--moderator")
        self.assertContains(admin_page, 'aria-label="Admin"')
        self.assertContains(moderator_page, "member-badge--moderator")
        self.assertNotContains(moderator_page, "member-badge--admin")
        self.assertNotContains(member_page, "member-badge--admin")
        self.assertNotContains(member_page, "member-badge--moderator")

    def test_adult_forum_has_its_own_icon(self):
        response = self.client.get(reverse("category", kwargs={"slug": ADULT_FORUM_SLUG}))

        self.assertContains(response, '<circle cx="14.6" cy="10" r="2" />', html=False)


class FeedTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(username="feeder", password="test-pass-123")
        self.category = Category.objects.create(name="Feeds")
        self.tag = Tag.objects.create(name="Syndication")
        self.public = Post.objects.create(
            title="A public thread for feed readers",
            content="Readable by anyone.",
            author=self.author,
            category=self.category,
        )
        self.public.tags.add(self.tag)
        self.nsfw = Post.objects.create(
            title="An NSFW thread",
            content="Hidden from feeds.",
            author=self.author,
            category=self.category,
            is_nsfw=True,
        )
        self.trace = Post.objects.create(
            title="A trace",
            content="Short form.",
            author=self.author,
            category=self.category,
            post_type=Post.PostType.TRACE,
        )

    def test_latest_feed_lists_only_public_blogs(self):
        response = self.client.get(reverse("feed_latest"))

        self.assertEqual(response["Content-Type"], "application/rss+xml; charset=utf-8")
        titles = [item.findtext("title") for item in ElementTree.fromstring(response.content).iter("item")]
        self.assertIn(self.public.title, titles)
        self.assertNotIn(self.nsfw.title, titles)
        self.assertNotIn(self.trace.title, titles)

    def test_atom_forum_tag_and_member_feeds(self):
        atom = self.client.get(reverse("feed_latest_atom"))
        self.assertEqual(atom["Content-Type"], "application/atom+xml; charset=utf-8")
        self.assertIn(b"/feeds/latest/atom/", atom.content)

        for url in (
            reverse("feed_forum", args=[self.category.slug]),
            reverse("feed_tag", args=[self.tag.slug]),
            reverse("feed_member", args=[self.author.username]),
        ):
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), self.public.title)

    def test_adult_forum_has_no_feed(self):
        self.assertEqual(self.client.get(reverse("feed_forum", args=[ADULT_FORUM_SLUG])).status_code, 404)

    def test_pages_announce_their_feeds(self):
        home = self.client.get(reverse("home"))
        forum = self.client.get(self.category.get_absolute_url())

        self.assertContains(home, f'type="application/rss+xml" title="Anbloq: newest blogs" href="{reverse("feed_latest")}"', html=False)
        self.assertContains(forum, reverse("feed_forum", args=[self.category.slug]))


class InstallableAppTests(TestCase):
    def test_manifest_describes_an_installable_app(self):
        response = self.client.get(reverse("webmanifest"))
        manifest = json.loads(response.content)

        self.assertEqual(response["Content-Type"], "application/manifest+json; charset=utf-8")
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["start_url"], "/")
        self.assertEqual({icon["sizes"] for icon in manifest["icons"]}, {"192x192", "512x512"})
        self.assertIn("maskable", {icon["purpose"] for icon in manifest["icons"]})

    def test_service_worker_and_offline_page(self):
        worker = self.client.get(reverse("service_worker"))
        offline = self.client.get(reverse("offline"))

        self.assertEqual(worker["Content-Type"], "application/javascript; charset=utf-8")
        self.assertEqual(worker["Cache-Control"], "no-cache")
        self.assertContains(worker, f'const OFFLINE_URL = "{reverse("offline")}"', html=False)
        self.assertContains(offline, "You are offline")

    def test_pages_link_the_manifest_and_register_the_worker(self):
        response = self.client.get(reverse("about"))

        self.assertContains(response, f'<link rel="manifest" href="{reverse("webmanifest")}">', html=False)
        self.assertContains(response, "discussions/js/pwa.js")
        self.assertContains(response, "apple-touch-icon.png")
