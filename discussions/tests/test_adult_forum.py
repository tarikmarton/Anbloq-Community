from django.contrib.auth.models import User
from django.http import QueryDict
from django.test import TestCase
from django.urls import reverse

from ..forms import PostForm
from ..models import Category, Post
from ..models.taxonomy import ADULT_FORUM_SLUG


class AdultForumTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="adult-reader", password="test-pass-123")
        self.author = User.objects.create_user(username="adult-author", password="test-pass-123")
        self.adult = Category.objects.get(slug=ADULT_FORUM_SLUG)
        self.subforum = self.adult.children.get(slug="true-crime")
        self.adult_post = Post.objects.create(
            title="A closed case revisited after twenty years",
            content="An adult discussion about a real criminal case and how it was covered.",
            author=self.author,
            category=self.adult,
            subcategory=self.subforum,
            is_nsfw=True,
        )

    def enable_nsfw(self):
        safety_status = self.user.safety_status
        safety_status.show_nsfw = True
        safety_status.save(update_fields=["show_nsfw", "updated_at"])

    def test_horror_is_retired_but_its_forum_page_stays_readable(self):
        horror = Category.objects.get(slug="horror")

        self.assertFalse(horror.is_active)
        self.assertFalse(horror.children.filter(is_active=True).exists())
        response = self.client.get(horror.get_absolute_url())
        self.assertContains(response, "This forum is retired.")

    def test_adult_forum_is_active_with_many_subforums(self):
        self.assertTrue(self.adult.is_active)
        self.assertEqual(self.adult.localized_name, "+18")
        self.assertGreaterEqual(self.adult.children.filter(is_active=True).count(), 15)
        self.assertTrue(self.subforum.is_adult)

    def test_blogs_saved_in_the_adult_forum_are_marked_nsfw(self):
        data = QueryDict(mutable=True)
        data.update(
            {
                "title": "Harm reduction at festivals",
                "category": self.adult.pk,
                "subcategory": self.adult.children.get(slug="drugs-and-harm-reduction").pk,
                "content": "What actually works when it comes to safer use at large festivals?",
                "tags_text": "",
                "sources_text": "",
            }
        )
        form = PostForm(data=data, user=self.author)

        self.assertTrue(form.is_valid(), form.errors)
        post = form.save(author=self.author)
        self.assertTrue(post.is_nsfw)
        self.assertEqual(post.nsfw_reason, "18+")

    def test_adult_forum_and_blogs_are_gated_until_nsfw_is_enabled(self):
        anonymous_forum = self.client.get(self.adult.get_absolute_url())
        anonymous_post = self.client.get(self.adult_post.get_absolute_url())

        self.assertContains(anonymous_forum, "18+ content is hidden")
        self.assertNotContains(anonymous_forum, self.adult_post.title)
        self.assertContains(anonymous_forum, '<meta name="robots" content="noindex, follow">', html=False)
        self.assertContains(anonymous_post, "This blog is marked NSFW")
        self.assertNotContains(anonymous_post, self.adult_post.content)

        self.client.force_login(self.user)
        self.enable_nsfw()
        opted_in_forum = self.client.get(self.adult.get_absolute_url())
        opted_in_post = self.client.get(self.adult_post.get_absolute_url())

        self.assertNotContains(opted_in_forum, "18+ content is hidden")
        self.assertContains(opted_in_forum, self.adult_post.title)
        self.assertContains(opted_in_post, self.adult_post.content)

    def test_authors_can_always_read_their_own_nsfw_blog(self):
        self.client.force_login(self.author)

        response = self.client.get(self.adult_post.get_absolute_url())

        self.assertContains(response, self.adult_post.content)

    def test_adult_forum_and_nsfw_blogs_stay_out_of_the_sitemap(self):
        response = self.client.get(reverse("sitemap"))

        self.assertNotContains(response, self.adult.get_absolute_url())
        self.assertNotContains(response, self.subforum.get_absolute_url())
        self.assertNotContains(response, self.adult_post.get_absolute_url())
