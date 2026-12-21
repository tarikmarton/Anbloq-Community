import io
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import QueryDict
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.datastructures import MultiValueDict
from PIL import Image

from ..forms import TraceForm
from ..models import Category, Comment, Post, TraceView


class TraceAndQuoteTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="trace-writer",
            password="test-pass-123",
        )
        self.category = Category.objects.create(
            name="Trace tests",
            slug="trace-tests",
            is_active=True,
        )
        self.post = Post.objects.create(
            title="A source post for durable quotations",
            content="This exact passage should remain linked to its original context.",
            author=self.user,
            category=self.category,
        )
        self.client.force_login(self.user)

    def post_data(self, **overrides):
        data = {
            "title": "A short durable observation",
            "post_type": Post.PostType.TRACE,
            "category": self.category.pk,
            "subcategory": "",
            "content": "A compact trace that remains in the public archive.",
            "sources_text": "",
            "tags_text": "Trace",
        }
        data.update(overrides)
        return data

    def image_upload(self, name="trace.png"):
        buffer = io.BytesIO()
        Image.new("RGB", (720, 1280), "#252525").save(buffer, format="PNG")
        return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")

    def test_trace_route_creates_media_story_and_opens_it_from_home(self):
        response = self.client.post(
            reverse("create_trace"),
            {
                **self.post_data(post_type=Post.PostType.NEWS),
                "images": self.image_upload(),
            },
        )

        self.assertEqual(response.status_code, 302)
        trace = Post.objects.exclude(pk=self.post.pk).get()
        self.assertEqual(trace.post_type, Post.PostType.TRACE)
        self.assertEqual(trace.images.count(), 1)
        self.assertEqual(response.url, f"{reverse('home')}?trace={trace.pk}")

        home = self.client.get(reverse("home"))
        self.assertContains(home, "data-story-viewer")
        self.assertContains(home, 'class="trace-tray"')
        self.assertContains(home, f'data-trace-id="{trace.pk}"')

        archive = self.client.get(reverse("archive_traces"))
        self.assertRedirects(archive, reverse("home"))

    def test_trace_content_is_capped_at_one_thousand_characters(self):
        data = QueryDict(mutable=True)
        data.update(self.post_data(content=("word " * 201).strip()))
        form = TraceForm(
            data=data,
            files=MultiValueDict({"images": [self.image_upload()]}),
            user=self.user,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("1,000", form.errors["content"][0])

    def test_trace_requires_at_least_one_photo(self):
        data = QueryDict(mutable=True)
        data.update(self.post_data())
        form = TraceForm(data=data, user=self.user)

        self.assertFalse(form.is_valid())
        self.assertIn("at least one photo", form.errors["images"][0])

    def test_seen_state_is_saved_for_signed_in_viewer(self):
        viewer = User.objects.create_user(username="viewer", password="pass-123")
        trace = Post.objects.create(
            title="A live trace",
            content="Caption",
            author=self.user,
            category=self.category,
            post_type=Post.PostType.TRACE,
        )
        self.client.force_login(viewer)

        response = self.client.post(reverse("mark_trace_seen", args=[trace.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(TraceView.objects.filter(trace=trace, viewer=viewer).exists())

    def test_owner_can_delete_trace_from_viewer(self):
        trace = Post.objects.create(
            title="A live trace",
            content="Caption",
            author=self.user,
            category=self.category,
            post_type=Post.PostType.TRACE,
        )

        response = self.client.post(
            reverse("delete_trace", args=[trace.pk]),
            HTTP_ACCEPT="application/json",
        )

        self.assertEqual(response.status_code, 200)
        trace.refresh_from_db()
        self.assertTrue(trace.deleted)

    def test_trace_disappears_from_story_tray_after_twenty_four_hours(self):
        trace = Post.objects.create(
            title="An expired trace",
            content="No longer live",
            author=self.user,
            category=self.category,
            post_type=Post.PostType.TRACE,
        )
        Post.objects.filter(pk=trace.pk).update(
            created_at=timezone.now() - timedelta(hours=25)
        )

        response = self.client.get(reverse("home"))

        self.assertNotContains(response, f'data-trace-id="{trace.pk}"')
        self.assertNotContains(response, 'class="trace-tray"')

    def test_trace_creation_plus_moves_from_feed_to_owner_profile(self):
        home = self.client.get(reverse("home"))

        self.assertNotContains(home, "trace-bubble--new")
        self.assertNotContains(home, "trace-tray__new-link")
        self.assertNotContains(home, "trace-bubble__plus")
        self.assertNotContains(home, 'class="trace-tray"')

        owner_profile = self.client.get(
            reverse("profile", args=[self.user.username])
        )

        self.assertContains(owner_profile, 'class="profile-avatar__trace-action"')
        self.assertContains(owner_profile, f'href="{reverse("create_trace")}"')
        self.assertNotContains(owner_profile, "profile-avatar--live")

        trace = Post.objects.create(
            title="A live profile trace",
            content="Visible from the profile avatar",
            author=self.user,
            category=self.category,
            post_type=Post.PostType.TRACE,
        )
        live_home = self.client.get(reverse("home"))
        live_owner_profile = self.client.get(
            reverse("profile", args=[self.user.username])
        )

        self.assertContains(live_home, 'class="trace-tray"')
        self.assertContains(live_owner_profile, "profile-avatar--live")
        self.assertContains(live_owner_profile, "profile-avatar__trace-trigger")
        self.assertContains(live_owner_profile, "data-story-viewer")
        self.assertContains(live_owner_profile, f'data-trace-id="{trace.pk}"')
        self.assertContains(live_owner_profile, "trace-stories.js")

        other_user = User.objects.create_user(
            username="another-writer",
            password="test-pass-123",
        )
        other_profile = self.client.get(
            reverse("profile", args=[other_user.username])
        )

        self.assertNotContains(other_profile, "profile-avatar__trace-action")
        self.assertNotContains(other_profile, "profile-avatar--live")

    def test_comment_quote_keeps_source_reference(self):
        quote = "This exact passage should remain linked"
        response = self.client.post(
            self.post.get_absolute_url(),
            {
                "debate_label": Comment.DebateLabel.ADDITION,
                "content": "This context changes how I read the claim.",
                "quoted_text": quote,
                "quoted_comment_id": "",
            },
        )

        comment = Comment.objects.get(post=self.post)
        self.assertRedirects(response, f"{self.post.get_absolute_url()}?comment={comment.pk}#comment-{comment.pk}")
        self.assertEqual(comment.quoted_text, quote)
        self.assertIsNone(comment.quoted_comment)

        detail = self.client.get(self.post.get_absolute_url())
        self.assertContains(detail, quote)
        self.assertContains(detail, "quote-reply.js")

    def test_changed_quote_is_rejected(self):
        response = self.client.post(
            self.post.get_absolute_url(),
            {
                "debate_label": Comment.DebateLabel.ADDITION,
                "content": "This response is long enough to be accepted.",
                "quoted_text": "A sentence that never appeared in the source.",
                "quoted_comment_id": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "The quote changed")
        self.assertFalse(Comment.objects.exists())
