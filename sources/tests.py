from django.contrib.auth.models import User
from django.http import QueryDict
from django.test import TestCase
from django.urls import reverse

from discussions.models import Category, Post, PostSource
from discussions.forms import PostForm

from .models import SourceLibraryEntry


class SourceLibraryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="archivist", password="test-pass-123"
        )
        self.other_user = User.objects.create_user(
            username="reader", password="test-pass-123"
        )
        self.category = Category.objects.create(name="Politics")
        self.public_source = SourceLibraryEntry.objects.create(
            owner=self.user,
            title="EU regulation record",
            url="https://example.com/eu-regulation",
            note="Primary policy record.",
            visibility=SourceLibraryEntry.Visibility.PUBLIC,
        )
        self.private_source = SourceLibraryEntry.objects.create(
            owner=self.user,
            title="Private research notes",
            url="https://example.net/private-research",
            visibility=SourceLibraryEntry.Visibility.PRIVATE,
        )

    def source_form(self, data, **kwargs):
        payload = QueryDict(mutable=True)
        payload.update(data)
        return PostForm(payload, user=self.user, **kwargs)

    def test_unified_source_field_keeps_saved_source_links_and_custom_titles(self):
        form = self.source_form({
            "title": "Unified source entry", "category": self.category.pk,
            "content": "A documented argument with useful context.",
            "sources_text": f"{self.public_source.url} | My citation title",
        })
        self.assertTrue(form.is_valid(), form.errors)
        post = form.save(author=self.user)
        source = post.sources.get()
        self.assertEqual(source.library_entry, self.public_source)
        self.assertEqual(source.title, "My citation title")

    def test_edit_shows_all_sources_in_one_field_and_allows_removing_saved_links(self):
        post = Post.objects.create(title="An existing sourced post", content="Original context.",
            author=self.user, category=self.category)
        PostSource.objects.create(post=post, library_entry=self.public_source,
            source_url=self.public_source.url, title="Saved citation")
        PostSource.objects.create(post=post, source_url="https://example.org/other", title="Other citation")
        form = PostForm(instance=post, user=self.user)
        self.assertIn(self.public_source.url, form.initial["sources_text"])
        self.assertIn("https://example.org/other", form.initial["sources_text"])
        edit = self.source_form({"title": post.title, "content": post.content, "category": self.category.pk,
            "sources_text": "https://example.org/other | Other citation"}, instance=post)
        self.assertTrue(edit.is_valid(), edit.errors)
        edit.save()
        self.assertEqual(list(post.sources.values_list("source_url", flat=True)), ["https://example.org/other"])
        self.assertTrue(SourceLibraryEntry.objects.filter(pk=self.public_source.pk).exists())

    def test_manual_url_does_not_attach_another_users_private_library_entry(self):
        foreign = SourceLibraryEntry.objects.create(owner=self.other_user, title="Private source name",
            url="https://example.org/private", visibility=SourceLibraryEntry.Visibility.PRIVATE)
        form = self.source_form({"title": "A manually cited URL", "category": self.category.pk,
            "content": "A citation without access to somebody else's library.",
            "sources_text": foreign.url})
        self.assertTrue(form.is_valid(), form.errors)
        post = form.save(author=self.user)
        self.assertIsNone(post.sources.get().library_entry_id)

    def test_owner_can_create_and_sort_library_sources(self):
        self.client.login(username=self.user.username, password="test-pass-123")

        response = self.client.post(
            reverse("create_library_source"),
            {
                "url": "https://github.com/example/archive",
                "title": "Archive implementation",
                "note": "Technical background.",
                "visibility": SourceLibraryEntry.Visibility.PUBLIC,
            },
        )

        self.assertRedirects(response, reverse("source_library"))
        created = SourceLibraryEntry.objects.get(
            owner=self.user, title="Archive implementation"
        )
        self.assertEqual(created.site_name, "GitHub")

        sorted_response = self.client.get(
            reverse("source_library"), {"sort": "title"}
        )
        content = sorted_response.content.decode()
        self.assertLess(
            content.index("Archive implementation"),
            content.index("EU regulation record"),
        )

    def test_library_page_shows_summary_without_intro_or_external_archive(self):
        self.client.login(username=self.user.username, password="test-pass-123")

        response = self.client.get(reverse("source_library"))

        self.assertContains(response, "Source library")
        self.assertContains(response, "Visible sources")
        self.assertContains(response, "Websites")
        self.assertContains(response, "Used in blogs")
        self.assertContains(response, reverse("create_library_source"))
        self.assertNotContains(response, "External archive")
        self.assertNotContains(response, reverse("external_sources"))
        self.assertNotContains(
            response,
            "Keep useful links in one place, organize them, and attach them when you publish a blog.",
        )

        german = self.client.get(
            reverse("source_library"), HTTP_ACCEPT_LANGUAGE="de"
        )
        self.assertContains(german, "Quellenbibliothek")
        self.assertContains(german, "Sichtbare Quellen")
        self.assertContains(german, "In Beiträgen verwendet")
        self.assertNotContains(german, "Bewahre nützliche")
        self.assertNotContains(german, "Externes Archiv")

    def test_public_library_and_profile_hide_private_sources(self):
        library_response = self.client.get(
            reverse("user_source_library", args=[self.user.username])
        )
        profile_response = self.client.get(
            reverse("profile", args=[self.user.username]), {"tab": "sources"}
        )

        for response in (library_response, profile_response):
            self.assertContains(response, self.public_source.title)
            self.assertNotContains(response, self.private_source.title)

    def test_non_owner_cannot_delete_source(self):
        self.client.login(
            username=self.other_user.username, password="test-pass-123"
        )

        response = self.client.post(
            reverse("delete_library_source", args=[self.public_source.pk])
        )

        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            SourceLibraryEntry.objects.filter(pk=self.public_source.pk).exists()
        )

    def test_deleting_library_entry_keeps_source_on_existing_post(self):
        post = Post.objects.create(
            title="A sourced post",
            content="A durable claim with context.",
            author=self.user,
            category=self.category,
        )
        post_source = PostSource.objects.create(
            post=post,
            library_entry=self.public_source,
            title=self.public_source.title,
            source_url=self.public_source.url,
            source_platform=self.public_source.site_name,
        )
        self.client.login(username=self.user.username, password="test-pass-123")

        response = self.client.post(
            reverse("delete_library_source", args=[self.public_source.pk])
        )

        self.assertRedirects(response, reverse("source_library"))
        post_source.refresh_from_db()
        self.assertIsNone(post_source.library_entry)
        self.assertEqual(post_source.source_url, "https://example.com/eu-regulation")

    def test_create_post_can_select_sources_from_own_library(self):
        self.client.login(username=self.user.username, password="test-pass-123")

        response = self.client.post(
            reverse("create_post"),
            {
                "title": "A blog using saved sources",
                "post_type": Post.PostType.ANALYSIS,
                "category": self.category.pk,
                "subcategory": "",
                "content": "A durable analysis with enough context for discussion.",
                "library_sources": [self.public_source.pk],
                "sources_text": "https://example.org/second | Second source",
                "tags_text": "",
                "safety_check": "",
                "image_order": "",
            },
        )

        post = Post.objects.get(title="A blog using saved sources")
        self.assertRedirects(response, post.get_absolute_url())
        self.assertEqual(post.sources.count(), 2)
        saved_source = post.sources.get(source_url=self.public_source.url)
        self.assertEqual(saved_source.library_entry, self.public_source)

    def test_create_post_rejects_another_users_private_library_source(self):
        foreign_source = SourceLibraryEntry.objects.create(
            owner=self.other_user,
            title="Someone else's private link",
            url="https://other.example/private",
            visibility=SourceLibraryEntry.Visibility.PRIVATE,
        )
        self.client.login(username=self.user.username, password="test-pass-123")

        response = self.client.post(
            reverse("create_post"),
            {
                "title": "Invalid source selection",
                "post_type": Post.PostType.DISCUSSION,
                "category": self.category.pk,
                "subcategory": "",
                "content": "This should not be published with another private source.",
                "library_sources": [foreign_source.pk],
                "sources_text": "",
                "tags_text": "",
                "safety_check": "",
                "image_order": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Select a valid choice")
        self.assertFalse(Post.objects.filter(title="Invalid source selection").exists())
