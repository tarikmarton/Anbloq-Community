from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from ..models import Category, Post, Tag


class RetiredDiscoveryPageTests(TestCase):
    paths = (
        "/archive/", "/archive/traces/", "/archive/on-this-day/", "/archive/oldest/",
        "/archive/revived/", "/archive/controversial/", "/archive/ruins/",
        "/archive/user-graveyard/", "/search/",
    )

    def test_old_urls_are_unavailable_for_guests_and_members(self):
        for member in (False, True):
            if member:
                self.client.force_login(User.objects.create_user(username="reader"))
            for path in self.paths:
                with self.subTest(path=path, member=member):
                    self.assertEqual(self.client.get(path, {"q": "example"}).status_code, 404)
                    self.assertEqual(self.client.post(path).status_code, 404)

    def test_navigation_and_structured_data_only_link_to_available_pages(self):
        for member in (False, True):
            if member:
                self.client.force_login(User.objects.create_user(username="member"))
            for language, _ in settings.LANGUAGES:
                with self.subTest(language=language, member=member):
                    response = self.client.get(reverse("home"), {"lang": language})
                    for old_link in ('href="/archive/', 'href="/search/', 'action="/search/',
                                     "SearchAction", "header-search-link", "archive-links"):
                        self.assertNotContains(response, old_link)
                    self.assertContains(response, 'href="/knowledge/"')
                    self.assertContains(response, 'href="/sources/"')

    def test_threads_remain_available_through_forums_tags_and_direct_links(self):
        category = Category.objects.get(slug="politics")
        post = Post.objects.create(
            title="A preserved discussion", content="Original content.", locked=True,
            category=category, author=User.objects.create_user(username="author"),
        )
        tag = Tag.objects.create(name="Preservation")
        post.tags.add(tag)
        for item in (category, tag, post):
            self.assertContains(self.client.get(item.get_absolute_url()), post.title)
        self.assertEqual(self.client.get(reverse("external_sources")).status_code, 200)
        self.assertContains(self.client.get(reverse("knowledge")), 'id="knowledge-search"')
