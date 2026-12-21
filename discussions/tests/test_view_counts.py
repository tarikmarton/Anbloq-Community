from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from ..models import Category, Post, PostViewMark

BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36"


class PostViewCountTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user("writer", password="test-pass-123")
        self.reader = User.objects.create_user("reader", password="test-pass-123")
        category = Category.objects.create(name="View tests")
        self.post = Post.objects.create(
            title="A thread people come back to",
            content="Long-running discussion.",
            author=self.author,
            category=category,
        )
        self.url = self.post.get_absolute_url()

    def open(self, agent=BROWSER, **headers):
        return self.client.get(self.url, HTTP_USER_AGENT=agent, **headers)

    def views(self):
        self.post.refresh_from_db()
        return self.post.view_count

    def test_reader_counts_once_per_day(self):
        self.client.force_login(self.reader)
        self.open()
        self.open()

        self.assertEqual(self.views(), 1)

    def test_next_day_counts_again(self):
        self.client.force_login(self.reader)
        self.open()
        with patch("discussions.view_counts.timezone.now", return_value=timezone.now() + timedelta(days=1)):
            self.open()

        self.assertEqual(self.views(), 2)

    def test_guests_are_told_apart_by_address_without_a_cookie(self):
        self.open(REMOTE_ADDR="203.0.113.5")
        self.open(REMOTE_ADDR="203.0.113.5")
        response = self.open(REMOTE_ADDR="203.0.113.9")

        self.assertEqual(self.views(), 2)
        self.assertNotIn("sessionid", response.cookies)
        stored = "".join(PostViewMark.objects.values_list("key", flat=True))
        self.assertNotIn("203.0.113", stored)

    def test_author_crawlers_and_prefetches_do_not_count(self):
        self.client.force_login(self.author)
        self.open()
        self.client.logout()
        self.open(agent="Mozilla/5.0 (compatible; Googlebot/2.1)")
        self.open(agent="")
        self.open(HTTP_SEC_PURPOSE="prefetch")

        self.assertEqual(self.views(), 0)

    def test_counting_keeps_the_last_edit_date(self):
        updated_at = self.post.updated_at
        self.open()

        self.post.refresh_from_db()
        self.assertEqual(self.post.updated_at, updated_at)

    def test_old_marks_are_removed(self):
        stale = PostViewMark.objects.create(key="stale")
        PostViewMark.objects.filter(pk=stale.pk).update(created_at=timezone.now() - timedelta(days=3))

        self.open()

        self.assertFalse(PostViewMark.objects.filter(key="stale").exists())

    def test_views_show_on_card_and_detail(self):
        Post.objects.filter(pk=self.post.pk).update(view_count=42)

        detail = self.client.get(self.url, HTTP_USER_AGENT="curl/8")
        feed = self.client.get(reverse("home"))

        self.assertContains(detail, "<strong>42</strong>", html=True)
        self.assertContains(feed, "42 views")
