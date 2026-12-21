import io
import tempfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, RequestFactory, TestCase, override_settings
from django.contrib.auth.models import AnonymousUser
from django.http import Http404
from django.urls import reverse

from ..models import Category, Comment, CommentImage, Post
from ..post_images import process_post_image


class CommentThreadTests(TestCase):
    def setUp(self):
        cache.clear()
        self.media = tempfile.TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        settings = override_settings(MEDIA_ROOT=self.media.name, ANBLOQ_REQUIRE_EMAIL_VERIFICATION=False)
        settings.enable()
        self.addCleanup(settings.disable)
        self.owner = User.objects.create_user(username="comment-owner")
        self.other = User.objects.create_user(username="comment-reader")
        self.post = Post.objects.create(title="Threaded comment test", content="Original post content.",
            author=self.owner, category=Category.objects.create(name="Thread tests"))
        self.client.force_login(self.owner)

    def upload(self, gif=False):
        buffer = io.BytesIO()
        image = Image.new("RGB", (80, 60), "red")
        if gif:
            image.save(buffer, format="GIF", save_all=True,
                append_images=[Image.new("RGB", (80, 60), "blue")], duration=[80, 160], loop=0)
        else:
            image.save(buffer, format="PNG")
        return SimpleUploadedFile("upload.gif" if gif else "upload.png", buffer.getvalue(),
            content_type="image/gif" if gif else "image/png")

    def comment(self, **kwargs):
        return Comment.objects.create(post=self.post, author=self.owner,
            content="An existing comment.", **kwargs)

    def submit(self, **kwargs):
        return self.client.post(self.post.get_absolute_url(), {"content": "A useful new response.", **kwargs})

    def test_replies_to_replies_are_saved_and_rendered(self):
        root = self.comment()
        response = self.submit(parent_comment_id=root.pk)
        self.assertEqual(response.status_code, 302)
        reply = Comment.objects.latest("pk")
        self.assertEqual(reply.parent_comment, root)
        self.submit(parent_comment_id=reply.pk)
        nested = Comment.objects.latest("pk")
        self.assertEqual(nested.parent_comment, reply)
        detail = self.client.get(self.post.get_absolute_url())
        self.assertContains(detail, f'id="comment-{nested.pk}"', count=1)
        self.assertContains(detail, 'comment-thread-depth-2')

    def test_foreign_or_deleted_parent_is_rejected(self):
        foreign_post = Post.objects.create(title="Other post", content="Another source.",
            author=self.other, category=self.post.category)
        foreign = Comment.objects.create(post=foreign_post, author=self.other, content="Another comment.")
        removed = self.comment(deleted=True)
        for pk in (foreign.pk, removed.pk, 999999):
            with self.subTest(pk=pk):
                response = self.submit(parent_comment_id=pk)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "no longer available")
        self.assertEqual(Comment.objects.count(), 2)

    def test_reply_link_works_without_javascript_and_survives_validation(self):
        parent = self.comment()
        response = self.client.get(self.post.get_absolute_url(), {"reply_to": parent.pk})
        self.assertContains(response, f'name="parent_comment_id" value="{parent.pk}"')
        invalid = self.submit(parent_comment_id=parent.pk, content="")
        self.assertContains(invalid, f'name="parent_comment_id" value="{parent.pk}"')
        self.assertContains(invalid, "comment-replies.js")

    def test_invalid_reply_link_does_not_break_the_page(self):
        for value in ("invalid", "9" * 5000):
            self.assertEqual(self.client.get(self.post.get_absolute_url(), {"reply_to": value}).status_code, 200)

    def test_picture_only_comment_is_sanitized_and_displayed(self):
        response = self.submit(content="", images=self.upload(), image_alt_texts=["A red rectangle"])
        self.assertEqual(response.status_code, 302)
        attachment = CommentImage.objects.get()
        self.assertTrue(attachment.image.name.endswith(".webp"))
        self.assertEqual(attachment.alt_text, "A red rectangle")
        detail = self.client.get(response.url)
        self.assertContains(detail, attachment.image.url)
        self.assertContains(detail, 'alt="A red rectangle"')

    def test_comment_gif_preserves_animation(self):
        self.assertEqual(self.submit(content="", images=self.upload(gif=True)).status_code, 302)
        attachment = CommentImage.objects.get()
        self.assertTrue(attachment.image.name.endswith(".gif"))
        with Image.open(attachment.image.path) as image:
            self.assertEqual(image.n_frames, 2)
            self.assertEqual(image.info["duration"], 80)
            image.seek(1)
            self.assertEqual(image.info["duration"], 160)

    def test_normal_post_accepts_animated_gif_and_feed_thumbnail(self):
        response = self.client.post(reverse("create_post"), {
            "title": "An animated post image", "content": "Enough context for this public post.",
            "category": self.post.category.pk, "images": self.upload(gif=True),
        })
        self.assertEqual(response.status_code, 302)
        post = Post.objects.get(title="An animated post image")
        for field in (post.images.get().image, post.images.get().thumbnail):
            self.assertTrue(field.name.endswith(".gif"))
            with Image.open(field.path) as image:
                self.assertEqual(image.n_frames, 2)

    def test_invalid_or_excessive_attachments_are_rejected(self):
        fake = SimpleUploadedFile("fake.gif", b"<script>alert(1)</script>", content_type="image/gif")
        for uploads in ([fake], [self.upload() for _ in range(4)]):
            response = self.submit(images=uploads)
            self.assertEqual(response.status_code, 200)
            self.assertFalse(Comment.objects.exists())
            self.assertFalse(CommentImage.objects.exists())

    def test_large_and_complex_gifs_are_rejected(self):
        upload = self.upload()
        upload.size = 11 * 1024 * 1024
        with self.assertRaises(ValidationError):
            process_post_image(upload)
        with patch("discussions.post_images.GIF_MAX_FRAMES", 1):
            with self.assertRaises(ValidationError):
                process_post_image(self.upload(gif=True))
        with patch("discussions.post_images.GIF_MAX_DECODED_PIXELS", 100):
            with self.assertRaises(ValidationError):
                process_post_image(self.upload(gif=True))

    def test_empty_comment_is_rejected(self):
        self.assertEqual(self.submit(content="").status_code, 200)
        self.assertFalse(Comment.objects.exists())

    def test_owner_deletes_text_and_files_but_keeps_other_users_replies(self):
        self.submit(images=self.upload(gif=True))
        comment = Comment.objects.get()
        attachment = comment.images.get()
        path, url = attachment.image.path, attachment.image.url
        reply = Comment.objects.create(post=self.post, author=self.other,
            content="My response must remain visible.", parent_comment=comment)
        response = self.client.post(reverse("delete_comment", args=[comment.pk]))
        self.assertEqual(response.status_code, 302)
        comment.refresh_from_db()
        self.assertTrue(comment.deleted)
        self.assertEqual(comment.content, "")
        self.assertFalse(Path(path).exists())
        self.assertFalse(comment.images.exists())
        self.assertTrue(Comment.objects.filter(pk=reply.pk, deleted=False).exists())
        detail = self.client.get(response.url)
        self.assertContains(detail, reply.content)
        self.assertNotContains(detail, url)
        self.assertEqual(self.client.post(reverse("delete_comment", args=[comment.pk])).status_code, 302)

    def test_other_user_cannot_delete_comment(self):
        comment = self.comment()
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(reverse("delete_comment", args=[comment.pk])).status_code, 403)
        comment.refresh_from_db()
        self.assertFalse(comment.deleted)
        detail = self.client.get(self.post.get_absolute_url())
        self.assertNotContains(detail, reverse("delete_comment", args=[comment.pk]))

    def test_delete_requires_post_login_and_csrf(self):
        comment = self.comment()
        url = reverse("delete_comment", args=[comment.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.owner)
        self.assertEqual(csrf_client.post(url).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.post(url).status_code, 302)
        comment.refresh_from_db()
        self.assertFalse(comment.deleted)

    def test_owner_can_delete_when_locked_and_unverified(self):
        comment = self.comment()
        self.post.locked = True
        self.post.save()
        with override_settings(ANBLOQ_REQUIRE_EMAIL_VERIFICATION=True):
            self.assertEqual(self.client.post(reverse("delete_comment", args=[comment.pk])).status_code, 302)
        comment.refresh_from_db()
        self.assertTrue(comment.deleted)

    def test_deleted_quote_is_masked_in_other_comments(self):
        comment = self.comment()
        quote = Comment.objects.create(post=self.post, author=self.other,
            content="A reply with a quotation.", quoted_comment=comment, quoted_text=comment.content)
        self.client.post(reverse("delete_comment", args=[comment.pk]))
        response = self.client.get(self.post.get_absolute_url())
        self.assertContains(response, "quoted source removed")
        self.assertNotContains(response, comment.content)
        self.assertContains(response, quote.content)

    def test_deep_threads_are_paged_and_permalink_finds_correct_page(self):
        parent = None
        for index in range(55):
            parent = self.comment(parent_comment=parent)
        first = self.client.get(self.post.get_absolute_url())
        self.assertEqual(len(first.context["comments"]), 50)
        self.assertNotContains(first, f'id="comment-{parent.pk}"')
        target = self.client.get(self.post.get_absolute_url(), {"comment": parent.pk})
        self.assertEqual(target.context["comment_page"].number, 2)
        self.assertContains(target, f'id="comment-{parent.pk}"', count=1)

    def test_comment_delete_rate_limit_does_not_require_verification(self):
        comment = self.comment()
        with override_settings(ANBLOQ_RATE_LIMITS={"comment_delete": (1, 60)}):
            url = reverse("delete_comment", args=[comment.pk])
            self.assertEqual(self.client.post(url).status_code, 302)
            self.assertEqual(self.client.post(url).status_code, 429)

    def test_files_removed_when_parent_post_is_removed(self):
        self.submit(images=self.upload())
        path = CommentImage.objects.get().image.path
        self.post.deleted = True
        self.post.save()
        self.assertFalse(CommentImage.objects.exists())
        self.assertFalse(Path(path).exists())

    def test_failed_database_save_cleans_up_uploaded_file(self):
        with patch.object(CommentImage, "save", side_effect=RuntimeError("storage test")):
            with self.assertRaises(RuntimeError):
                self.submit(images=self.upload())
        self.assertFalse(Comment.objects.exists())
        self.assertFalse(any(path.is_file() for path in Path(self.media.name).rglob("*")))

    def test_comment_media_checks_deleted_and_adult_status(self):
        from anbloq.urls import serve_public_media

        self.submit(images=self.upload())
        attachment = CommentImage.objects.get()
        request = RequestFactory().get(attachment.image.url)
        request.user = AnonymousUser()
        response = serve_public_media(request, attachment.image.name, document_root=self.media.name)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Cache-Control"], "private, no-store")
        # The view is called directly, so there is no test client to handle request_finished.
        response.file_to_stream.close()
        self.post.is_nsfw = True
        self.post.save()
        with self.assertRaises(Http404):
            serve_public_media(request, attachment.image.name, document_root=self.media.name)
        request.user = self.owner
        response = serve_public_media(request, attachment.image.name, document_root=self.media.name)
        self.assertEqual(response.status_code, 200)
        response.file_to_stream.close()
        attachment.comment.deleted = True
        attachment.comment.save()
        with self.assertRaises(Http404):
            serve_public_media(request, attachment.image.name, document_root=self.media.name)

    def test_attachment_storage_rolls_back_if_parent_comment_fails(self):
        self.post.locked = True
        self.post.save()
        self.assertEqual(self.submit(images=self.upload()).status_code, 302)
        self.assertFalse(CommentImage.objects.exists())
        self.assertFalse(Comment.objects.exists())
