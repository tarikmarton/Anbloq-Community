import io
import tempfile
import shutil
import uuid
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image
from django.contrib.auth.models import AnonymousUser, User
from django.http import Http404
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.utils import timezone

from anbloq.image_variants import CACHE_DIRECTORY, image_width_url, resized_media_path
from anbloq.media import serve_public_media
from discussions.models import Category, Comment, CommentImage, Post, PostImage
from discussions.templatetags.responsive_images import feed_image_sizes, feed_image_sources


def read_image_response(response):
    try:
        data = b"".join(response.streaming_content)
        with Image.open(io.BytesIO(data)) as image:
            return image.size, image.format, len(data)
    finally:
        response.file_to_stream.close()


def temporary_media_root(test):
    # Use inherited permissions, including Windows sandbox access. Python's
    # owner-only TemporaryDirectory ACL can exclude a restricted Windows token.
    parent = Path(tempfile.gettempdir()).resolve()
    root = parent / f"anbloq-image-test-{uuid.uuid4().hex}"
    root.mkdir()

    def cleanup():
        assert root.resolve().parent == parent
        shutil.rmtree(root)

    test.addCleanup(cleanup)
    return root


class ImageDeliveryTests(SimpleTestCase):
    def setUp(self):
        self.root = temporary_media_root(self)
        self.source = self.root / "profiles/1/avatar/photo.webp"
        self.source.parent.mkdir(parents=True)
        Image.effect_noise((960, 960), 40).convert("RGB").save(self.source, "WEBP", quality=86)

    def test_existing_avatar_is_delivered_at_requested_size(self):
        request = RequestFactory().get("/media/profiles/1/avatar/photo.webp?w=32")
        response = serve_public_media(request, "profiles/1/avatar/photo.webp", document_root=self.root)
        size, image_format, byte_count = read_image_response(response)
        self.assertEqual(size, (32, 32))
        self.assertEqual(image_format, "WEBP")
        self.assertLess(byte_count, self.source.stat().st_size // 10)
        with Image.open(self.source) as original:
            self.assertEqual(original.size, (960, 960))

    def test_derivatives_are_cached_without_redecoding_source(self):
        relative = "profiles/1/avatar/photo.webp"
        first = resized_media_path(self.root, relative, 64)
        with patch("anbloq.image_variants.Image.open", side_effect=AssertionError("cache miss")):
            self.assertEqual(resized_media_path(self.root, relative, 64), first)

    def test_source_changes_invalidate_the_cached_derivative(self):
        first = resized_media_path(self.root, "profiles/1/avatar/photo.webp", 64)
        Image.new("RGB", (200, 100), "red").save(self.source, "WEBP")
        second = resized_media_path(self.root, "profiles/1/avatar/photo.webp", 64)
        self.assertNotEqual(first, second)
        with Image.open(second) as image:
            self.assertEqual(image.size, (64, 32))

    def test_resizing_preserves_transparency_aspect_ratio_and_small_originals(self):
        source = self.root / "transparent.png"
        Image.new("RGBA", (96, 48), (10, 20, 30, 100)).save(source)
        result = resized_media_path(self.root, "transparent.png", 32)
        with Image.open(result) as image:
            self.assertEqual(image.size, (32, 16))
            self.assertEqual(image.mode, "RGBA")
            self.assertEqual(image.getpixel((0, 0))[3], 100)
        Image.new("RGB", (12, 8), "red").save(source)
        with Image.open(resized_media_path(self.root, "transparent.png", 32)) as image:
            self.assertEqual(image.size, (12, 8))

    def test_gif_and_animated_webp_keep_their_animation(self):
        frames = [Image.new("RGB", (80, 60), color) for color in ("red", "blue")]
        for extension, image_format in (("gif", "GIF"), ("webp", "WEBP")):
            path = self.root / f"animated.{extension}"
            frames[0].save(path, image_format, save_all=True, append_images=frames[1:], duration=100, loop=0)
            self.assertIsNone(resized_media_path(self.root, path.name, 32))

    def test_unsupported_sizes_and_private_cache_paths_cannot_be_requested(self):
        for width in (0, -1, 999999, "invalid"):
            with self.subTest(width=width), self.assertRaises(Http404):
                resized_media_path(self.root, "profiles/1/avatar/photo.webp", width)
        request = RequestFactory().get("/media/")
        for path in (f"{CACHE_DIRECTORY}/cached.webp", "../outside.png"):
            with self.subTest(path=path), self.assertRaises(Http404):
                serve_public_media(request, path, document_root=self.root)

    def test_remote_images_are_never_proxied_or_rewritten(self):
        for url in ("https://cdn.example/avatar.webp", "//cdn.example/avatar.webp", "/media/avatar.gif"):
            self.assertEqual(image_width_url(url, 32), url)
        self.assertEqual(image_width_url("/media/avatar.webp", 64), "/media/avatar.webp?w=64")

    def test_feed_sources_fit_the_rendered_size_and_keep_gif_fallback(self):
        image = SimpleNamespace(image=SimpleNamespace(url="/media/posts/1/image.webp"), width=616, height=353)
        sources = feed_image_sources(image)
        self.assertIn("?w=384 384w", sources)
        self.assertIn("/media/posts/1/image.webp 616w", sources)
        self.assertNotIn("960w", sources)
        self.assertIn("20.94rem", feed_image_sizes(image))
        image.height = 2400
        self.assertIn("?w=64 64w", feed_image_sources(image))
        self.assertIn("3.08rem", feed_image_sizes(image))
        image.image.url = "/media/posts/1/image.gif"
        self.assertEqual(feed_image_sources(image), "")


class ProtectedImageDeliveryTests(TestCase):
    def setUp(self):
        self.root = temporary_media_root(self)
        self.author = User.objects.create_user(username="image-author")
        self.post = Post.objects.create(
            author=self.author, category=Category.objects.get(slug="politics"),
            title="Protected image", content="An adult discussion.", is_nsfw=True,
        )
        self.path = f"posts/{self.post.pk}/images/display/image.webp"
        source = self.root / self.path
        source.parent.mkdir(parents=True)
        Image.new("RGB", (960, 480), "red").save(source, "WEBP")
        self.attachment = PostImage.objects.create(
            post=self.post, image=self.path, thumbnail=self.path,
            width=960, height=480, original_name="image.webp",
        )
        self.request = RequestFactory().get("/media/" + self.path, {"w": 64})
        self.request.user = AnonymousUser()
        self.request.session = {}

    def test_nsfw_check_runs_before_resizing_even_when_cached(self):
        self.request.session["guest_nsfw"] = "show"
        response = serve_public_media(self.request, self.path, document_root=self.root)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(read_image_response(response)[:2], ((64, 32), "WEBP"))
        self.request.session.clear()
        with patch("anbloq.media.resized_media_path", side_effect=AssertionError("access check bypassed")):
            with self.assertRaises(Http404):
                serve_public_media(self.request, self.path, document_root=self.root)

    def test_removed_post_cannot_serve_a_cached_derivative(self):
        self.request.session["guest_nsfw"] = "show"
        read_image_response(serve_public_media(self.request, self.path, document_root=self.root))
        # Update without signals to test the route even if cleanup has not run.
        Post.objects.filter(pk=self.post.pk).update(deleted=True)
        with self.assertRaises(Http404):
            serve_public_media(self.request, self.path, document_root=self.root)

    def test_public_blog_media_must_be_revalidated(self):
        Post.objects.filter(pk=self.post.pk).update(is_nsfw=False)
        response = serve_public_media(self.request, self.path, document_root=self.root)
        self.assertEqual(response["Cache-Control"], "no-cache")
        read_image_response(response)
        Post.objects.filter(pk=self.post.pk).update(is_nsfw=True)
        with self.assertRaises(Http404):
            serve_public_media(self.request, self.path, document_root=self.root)

    def test_story_images_expire_even_when_a_derivative_exists(self):
        Post.objects.filter(pk=self.post.pk).update(post_type=Post.PostType.TRACE, is_nsfw=False)
        response = serve_public_media(self.request, self.path, document_root=self.root)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(read_image_response(response)[:2], ((64, 32), "WEBP"))
        Post.objects.filter(pk=self.post.pk).update(created_at=timezone.now() - timedelta(hours=25))
        for query in ({}, {"w": 64}):
            self.request.GET = query
            with self.subTest(query=query), self.assertRaises(Http404):
                serve_public_media(self.request, self.path, document_root=self.root)

    def test_comment_images_follow_the_same_access_and_removal_rules(self):
        comment = Comment.objects.create(post=self.post, author=self.author, content="Comment")
        path = f"comments/{comment.pk}/image.webp"
        source = self.root / path
        source.parent.mkdir(parents=True)
        Image.new("RGB", (960, 480), "red").save(source, "WEBP")
        CommentImage.objects.create(comment=comment, image=path, original_name="image.webp", width=960, height=480)
        with self.assertRaises(Http404):
            serve_public_media(self.request, path, document_root=self.root)
        self.request.session["guest_nsfw"] = "show"
        response = serve_public_media(self.request, path, document_root=self.root)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        read_image_response(response)
        Comment.objects.filter(pk=comment.pk).update(deleted=True)
        with self.assertRaises(Http404):
            serve_public_media(self.request, path, document_root=self.root)
