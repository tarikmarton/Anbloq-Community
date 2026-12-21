import tempfile
from pathlib import Path

from django.contrib.auth.models import AnonymousUser, User
from django.core.cache import cache
from django.http import Http404
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from django.utils import translation

from anbloq.urls import serve_public_media
from ..models import Category, Comment, CommentImage, Post, PostImage, Tag
from ..search import _vocabulary
from ..views.common import GUEST_NSFW_SESSION_KEY


class GuestNsfwTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_user(username="friend", password="test-pass-123")
        cls.reader = User.objects.create_user(username="reader", password="test-pass-123")
        cls.category = Category.objects.get(slug="politics")
        cls.adult = Category.objects.get(slug="18-plus")
        cls.post = Post.objects.create(
            title="A marked blog by a friend",
            content="A detailed discussion that requires an explicit adult content choice.",
            category=cls.category,
            author=cls.author,
            is_nsfw=True,
        )
        cls.adult_post = Post.objects.create(
            title="An adult forum discussion",
            content="A discussion in the adult forum.",
            category=cls.adult,
            author=cls.author,
            is_nsfw=True,
        )
        cls.public_post = Post.objects.create(
            title="An ordinary public blog",
            content="A public discussion in the same forum.",
            category=cls.category,
            author=cls.author,
        )
        cls.tag = Tag.objects.create(name="GuestAccess")
        cls.post.tags.add(cls.tag)

    def choose(self, visibility="show", **kwargs):
        return self.client.post(
            reverse("guest_content_settings"),
            {"visibility": visibility, "confirm_adult": "on", **kwargs},
        )

    def test_guests_start_without_a_popup_or_dialog_script(self):
        response = self.client.get(reverse("home"))
        self.assertNotContains(response, self.post.title)
        self.assertContains(response, self.public_post.title)
        self.assertNotContains(response, 'id="guest-nsfw-dialog"')
        self.assertNotContains(response, "guest-nsfw.js")
        self.assertNotContains(response, 'data-auto-open="true"')
        self.assertContains(response, reverse("guest_content_settings"))
        self.assertEqual(response["X-content-age"], "16")
        gate = self.client.get(self.post.get_absolute_url())
        self.assertNotContains(gate, self.post.content)
        self.assertContains(gate, "No account is needed.")

    def test_confirmation_is_required_on_the_server(self):
        response = self.choose(confirm_adult="")
        self.assertEqual(response.status_code, 400)
        self.assertNotIn(GUEST_NSFW_SESSION_KEY, self.client.session)
        self.assertNotContains(self.client.get(reverse("home")), self.post.title)

    def test_guest_choice_unlocks_all_browsing_surfaces_and_preserves_return_url(self):
        return_url = f"{self.post.get_absolute_url()}?lang=de#comments"
        self.assertRedirects(self.choose(next=return_url), return_url, fetch_redirect_response=False)
        self.assertTrue(self.client.session.get_expire_at_browser_close())
        urls = [
            (reverse("home"), {}),
            (reverse("home"), {"feed_fragment": "1"}),
            (reverse("archive"), {}),
            (self.category.get_absolute_url(), {}),
            (self.tag.get_absolute_url(), {}),
            (reverse("profile", args=[self.author.username]), {}),
            (reverse("search"), {"q": "marked", "tab": "blogs"}),
            (self.post.get_absolute_url(), {}),
        ]
        for url, params in urls:
            with self.subTest(url=url, params=params):
                response = self.client.get(url, params)
                self.assertContains(response, self.post.get_absolute_url())
                self.assertEqual(response["X-content-age"], "18")
                self.assertEqual(response["Cache-Control"], "private, no-store")
                self.assertIn("Cookie", response["Vary"])
        self.assertContains(self.client.get(self.adult.get_absolute_url()), self.adult_post.title)
        self.assertContains(self.client.get(self.public_post.get_absolute_url()), self.post.title)
        self.assertContains(self.client.get(self.post.get_absolute_url()), self.post.content)
        self.assertNotContains(self.client.get(reverse("home")), 'data-auto-open="true"')

    def test_declining_and_revoking_hide_content_for_the_session(self):
        self.choose()
        self.assertRedirects(self.choose("hide", confirm_adult=""), reverse("home"))
        response = self.client.get(reverse("home"))
        self.assertNotContains(response, self.post.title)
        self.assertNotContains(response, 'data-auto-open="true"')
        self.assertContains(response, "NSFW content")
        self.assertNotContains(self.client.get(self.post.get_absolute_url()), self.post.content)
        self.assertEqual(response["X-content-age"], "16")

    def test_choice_does_not_affect_another_visitor_or_grant_write_access(self):
        self.choose()
        self.assertNotContains(Client().get(reverse("home")), self.post.title)
        self.assertNotIn("_auth_user_id", self.client.session)
        response = self.client.post(self.post.get_absolute_url(), {"content": "A reply"})
        self.assertRedirects(response, reverse("login"))
        self.assertFalse(self.post.comments.exists())

    def test_account_settings_take_precedence_over_a_guest_choice(self):
        self.choose()
        self.client.force_login(self.reader)
        self.assertNotContains(self.client.get(reverse("home")), self.post.title)
        response = self.choose()
        self.assertRedirects(response, f"{reverse('settings')}#safety")
        self.reader.safety_status.refresh_from_db()
        self.assertFalse(self.reader.safety_status.show_nsfw)
        self.reader.safety_status.show_nsfw = True
        self.reader.safety_status.save(update_fields=["show_nsfw"])
        self.assertContains(self.client.get(reverse("home")), self.post.title)

    def test_preferences_cannot_redirect_to_another_site(self):
        for target in ["https://example.com/", "//example.com/", "javascript:alert(1)"]:
            with self.subTest(target=target):
                self.assertRedirects(self.choose(next=target), reverse("home"))

    def test_get_and_invalid_posts_do_not_enable_content_and_csrf_is_required(self):
        response = self.client.get(reverse("guest_content_settings"), {"visibility": "show"})
        self.assertContains(response, "Show NSFW posts?")
        self.assertNotIn(GUEST_NSFW_SESSION_KEY, self.client.session)
        self.assertEqual(self.choose("invalid").status_code, 400)
        csrf_client = Client(enforce_csrf_checks=True)
        self.assertEqual(csrf_client.post(reverse("guest_content_settings"), {"visibility": "show", "confirm_adult": "on"}).status_code, 403)

    def test_guest_choice_does_not_add_adult_posts_to_sitemaps_or_rss(self):
        self.choose()
        for url in [reverse("sitemap"), reverse("feed_latest")]:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertNotContains(response, self.post.get_absolute_url())
                self.assertNotContains(response, self.adult_post.get_absolute_url())

    def test_adult_forum_protects_legacy_posts_missing_the_flag(self):
        Post.objects.filter(pk=self.adult_post.pk).update(is_nsfw=False)
        url = self.adult_post.get_absolute_url()
        self.assertNotContains(self.client.get(reverse("home")), self.adult_post.title)
        self.assertNotContains(self.client.get(reverse("sitemap")), url)
        self.assertNotContains(self.client.get(url), self.adult_post.content)
        self.assertRedirects(self.client.get(reverse("post_pdf", args=[self.adult_post.slug])), url)
        self.assertEqual(self.client.get(reverse("post_share_image", args=[self.adult_post.slug])).status_code, 404)
        self.choose()
        self.assertContains(self.client.get(url), self.adult_post.content)

    def test_hidden_tags_are_absent_from_public_indexes_and_feeds(self):
        self.adult_post.tags.add(self.tag)
        for path in (self.tag.get_absolute_url(), reverse("feed_tag", args=[self.tag.slug]),
                     reverse("feed_tag_atom", args=[self.tag.slug])):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.choose()
        self.assertNotContains(self.client.get(reverse("sitemap")), self.tag.get_absolute_url())
        response = self.client.get(self.tag.get_absolute_url())
        self.assertContains(response, self.post.title)
        self.assertNotContains(response, reverse("feed_tag", args=[self.tag.slug]))
        self.public_post.tags.add(self.tag)
        self.assertNotContains(self.client.get(reverse("sitemap")), self.tag.get_absolute_url())
        feed = self.client.get(reverse("feed_tag", args=[self.tag.slug]))
        self.assertContains(feed, self.public_post.title)
        self.assertNotContains(feed, self.post.title)

    def test_suggestions_use_only_public_blog_titles_and_tags(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.public_post.tags.add(Tag.objects.create(name="Publicsample"))
        for title, flags in (("Obsoletesample", {"deleted": True}),
                             ("Storysample", {"post_type": Post.PostType.TRACE})):
            post = Post.objects.create(title=title, category=self.category, author=self.author, **flags)
            post.tags.add(Tag.objects.create(name=title + "tag"))
        vocabulary = set(_vocabulary())
        self.assertIn("publicsample", vocabulary)
        self.assertFalse(vocabulary & {
            "guestaccess", "obsoletesample", "storysample", "obsoletesampletag", "storysampletag",
        })

    def test_pdf_requires_confirmation_and_cannot_be_shared_by_caches(self):
        url = reverse("post_pdf", args=[self.post.slug])
        self.assertRedirects(self.client.get(url), self.post.get_absolute_url())
        self.choose()
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertEqual(response["Cache-Control"], "private, no-store")

    def test_adult_post_and_comment_images_require_the_guest_choice(self):
        comment = Comment.objects.create(post=self.post, author=self.author, content="A comment")
        image = PostImage.objects.create(
            post=self.post, image="posts/guest-test.png", thumbnail="posts/guest-thumb.png",
            original_name="guest-test.png", width=1, height=1,
        )
        attachment = CommentImage.objects.create(
            comment=comment, image="comments/guest-test.png", original_name="guest-test.png", width=1, height=1,
        )
        with tempfile.TemporaryDirectory() as root:
            for name in [image.image.name, image.thumbnail.name, attachment.image.name]:
                path = Path(root) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"test-image")
                request = RequestFactory().get("/media/" + name)
                request.user = AnonymousUser()
                request.session = {}
                with self.assertRaises(Http404):
                    serve_public_media(request, name, document_root=root)
                request.session[GUEST_NSFW_SESSION_KEY] = "show"
                response = serve_public_media(request, name, document_root=root)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Cache-Control"], "private, no-store")
                response.file_to_stream.close()

    def test_german_confirmation_is_translated(self):
        with translation.override("de"):
            response = self.client.get(reverse("guest_content_settings"), {"lang": "de"})
            self.assertContains(response, "NSFW-Beiträge anzeigen?")
            self.assertContains(response, "Ich bestätige, dass ich mindestens 18 Jahre alt bin.")
