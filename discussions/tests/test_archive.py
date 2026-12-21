from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from ..models import Category, Post, Tag


class ArchiveBrowsingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_user(username="archivist")
        cls.category = Category.objects.create(name="Archive test forum")
        cls.tag = Tag.objects.create(name="Preservation")
        for number in range(27):
            post = Post.objects.create(
                title=f"Persistent discussion {number:02}", content="Community history.",
                author=cls.author, category=cls.category,
            )
            post.tags.add(cls.tag)
        Post.objects.create(
            title="Unrelated topic", content="Something else.", author=cls.author,
            category=Category.objects.create(name="Another forum"),
        )

    def test_pagination_preserves_query_forum_tag_and_sort(self):
        filters = {"q": "Persistent", "category": self.category.pk, "tag": "Preservation", "sort": "oldest"}
        first = self.client.get(reverse("archive"), filters)
        second = self.client.get(reverse("archive"), {**filters, "page": "2"})
        self.assertEqual(first.context["total_posts"], 27)
        self.assertEqual(len(first.context["posts"]), 24)
        self.assertEqual(len(second.context["posts"]), 3)
        self.assertContains(first, "page=2")
        self.assertContains(first, "q=Persistent&amp;category=")
        self.assertContains(first, "tag=Preservation&amp;sort=oldest")
        self.assertNotContains(second, "Unrelated topic")
        self.assertFalse(set(first.context["posts"]) & set(second.context["posts"]))

    def test_preset_sort_survives_search_without_an_explicit_sort(self):
        response = self.client.get(reverse("archive_oldest"), {"q": "Persistent"})
        self.assertEqual(response.context["selected_sort"], "oldest")
        self.assertEqual(response.context["posts"][0].title, "Persistent discussion 00")

    def test_invalid_page_values_still_render_the_archive(self):
        for page in ("invalid", "999"):
            self.assertEqual(self.client.get(reverse("archive"), {"page": page}).status_code, 200)

    def test_ruins_search_does_not_match_removed_post_bodies(self):
        removed = Post.objects.create(
            title="Removed thread", content="Hidden passage",
            author=self.author, category=self.category, deleted=True,
        )
        tag = Tag.objects.create(name="RemovedTag")
        removed.tags.add(tag)
        Post.objects.create(
            title="Locked thread", content="Hidden passage",
            author=self.author, category=self.category, locked=True,
        )
        url = reverse("archive_ruins")
        response = self.client.get(url, {"q": "Hidden passage"})
        self.assertEqual([post.title for post in response.context["posts"]], ["Locked thread"])
        response = self.client.get(url, {"q": removed.title})
        self.assertEqual(list(response.context["posts"]), [removed])
        self.assertNotContains(response, tag.name)
        for field in ("q", "tag"):
            self.assertFalse(self.client.get(url, {field: tag.name}).context["posts"])
