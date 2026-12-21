import io
import secrets
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.formats import date_format
from PIL import Image

from billing.models import BillingCustomer, Subscription
from knowledge.wikipedia import IMPORT_VERSION, _article_sections, _wikimedia_image
from sources.importer import SourceCandidate, import_sources_for_rule

from ..forms import ArchiveFilterForm, PostForm
from ..models import (
    Category,
    Comment,
    ExternalImportRule,
    ExternalSource,
    ExternalThread,
    Page,
    Post,
    PostImage,
    RemovalReason,
    Report,
    SafetyStatus,
    SavedPost,
    Tag,
)

REGISTRATION_PASSWORD = secrets.token_urlsafe(24)


class MvpFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="analyst", password="test-pass-123")
        self.category = Category.objects.create(name="Politics", description="Global political discussion.")
        self.post = Post.objects.create(
            title="A test discussion about election systems",
            content="This post has enough context for a useful structured discussion about election systems.",
            author=self.user,
            category=self.category,
            post_type=Post.PostType.DISCUSSION,
        )

    def image_upload(self, name="archive-trace.png", size=(1200, 800), image_format="PNG"):
        buffer = io.BytesIO()
        Image.new("RGB", size, color=(34, 48, 64)).save(buffer, format=image_format)
        content_type = {
            "JPEG": "image/jpeg",
            "PNG": "image/png",
            "WEBP": "image/webp",
        }[image_format]
        return SimpleUploadedFile(name, buffer.getvalue(), content_type=content_type)

    def animated_gif_upload(self, name="archive-trace.gif", size=(320, 180)):
        buffer = io.BytesIO()
        frames = [
            Image.new("RGB", size, color=(34, 48, 64)),
            Image.new("RGB", size, color=(230, 185, 63)),
        ]
        frames[0].save(
            buffer,
            format="GIF",
            save_all=True,
            append_images=frames[1:],
            duration=120,
            loop=0,
        )
        return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/gif")

    def post_form_data(self, title, **overrides):
        data = {
            "title": title,
            "post_type": Post.PostType.DISCUSSION,
            "category": self.category.pk,
            "subcategory": "",
            "content": "A durable post with enough context for the public archive.",
            "sources_text": "",
            "tags_text": "Archive",
        }
        data.update(overrides)
        return data

    def test_home_page_loads(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.post.title)
        self.assertNotContains(response, "What is happening now")
        self.assertNotContains(response, "Public Feed")
        self.assertNotContains(
            response,
            f'<time datetime="{self.post.last_active_at.isoformat()}"><span>Active ',
        )
        self.assertNotContains(response, "site-status")
        self.assertNotContains(response, ">BETA<")

    def test_account_menu_identity_links_to_profile_without_duplicate_item(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("home"))
        profile_url = reverse("profile", args=[self.user.username])

        self.assertContains(
            response,
            f'<a class="account-menu__identity account-menu__identity--link" href="{profile_url}">',
        )
        self.assertNotContains(
            response,
            f'<a class="account-menu__item" href="{profile_url}">',
        )
        self.assertContains(response, reverse("create_trace"))
        self.assertContains(response, "New story")
        self.assertNotContains(response, "account-menu__item-badge")
        self.assertNotContains(response, reverse("billing:premium"))

    def test_feed_loads_the_next_24_posts_as_an_html_fragment(self):
        for number in range(49):
            Post.objects.create(
                title=f"Paginated feed post {number:02d}",
                content="A durable post created to verify bounded feed loading.",
                author=self.user,
                category=self.category,
            )

        first_page = self.client.get(reverse("home"))
        self.assertEqual(first_page.status_code, 200)
        self.assertContains(first_page, '<article class="post-card', count=24)
        self.assertContains(first_page, "discussions/js/infinite-feed.js")
        self.assertContains(first_page, "data-feed-next")
        self.assertTrue(first_page.context["feed_page"]["has_next"])

        second_page = self.client.get(
            reverse("home"),
            {
                "page": 2,
                "feed_fragment": 1,
                "sort": "active",
            },
        )
        self.assertEqual(second_page.status_code, 200)
        self.assertContains(second_page, '<article class="post-card', count=24)
        self.assertContains(second_page, "data-feed-fragment")
        self.assertNotContains(second_page, "Platform activity")
        self.assertContains(second_page, "data-feed-next")
        self.assertIn("page=3", second_page.context["feed_page"]["next_url"])
        self.assertIn("sort=active", second_page.context["feed_page"]["next_url"])
        self.assertNotIn(
            "feed_fragment",
            second_page.context["feed_page"]["next_url"],
        )

        final_page = self.client.get(
            reverse("home"),
            {
                "page": 3,
                "feed_fragment": 1,
                "sort": "active",
            },
        )
        self.assertContains(final_page, '<article class="post-card', count=2)
        self.assertContains(final_page, "data-feed-end")
        self.assertNotContains(final_page, "data-feed-next")

    def test_feed_omits_filters_and_archive_avoids_redundant_filters(self):
        home_response = self.client.get(reverse("home"))
        self.assertNotContains(home_response, "Refine feed")
        self.assertNotContains(home_response, 'filter-bar--feed')
        self.assertNotContains(home_response, '<details class="feed-filter-more">')
        self.assertNotContains(home_response, 'feed-filter-control')
        for field_name in ("category", "type", "sort"):
            self.assertNotContains(home_response, f'name="{field_name}"')
        self.assertNotContains(home_response, 'name="scope"')
        for archival_sort in ("oldest", "discussed", "popular", "revived", "controversial"):
            self.assertNotContains(home_response, f'value="{archival_sort}"')

        filtered_response = self.client.get(
            reverse("home"),
            {
                "scope": "following",
            },
        )
        self.assertTrue(filtered_response.context["has_active_feed_filters"])
        self.assertNotContains(filtered_response, "Clear filters")

        archive_response = self.client.get(reverse("archive"))
        self.assertNotContains(archive_response, "filter-bar archive-filter")
        self.assertNotContains(archive_response, "Adjust the archive filters")

        empty_archive_response = self.client.get(reverse("archive_revived"))
        self.assertContains(empty_archive_response, "No archived blogs match this view")

    def test_active_feed_orders_by_latest_visible_activity(self):
        older_active_post = Post.objects.create(
            title="An older discussion active again",
            content="This older discussion has a new visible reply.",
            author=self.user,
            category=self.category,
        )
        Post.objects.filter(pk=older_active_post.pk).update(
            created_at=timezone.now() - timedelta(days=30)
        )
        recent_comment = Comment.objects.create(
            post=older_active_post,
            author=self.user,
            content="A current reply brings this discussion back into the active feed.",
        )
        Comment.objects.filter(pk=recent_comment.pk).update(
            created_at=timezone.now() + timedelta(minutes=1)
        )

        response = self.client.get(reverse("home"), {"sort": "active"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["posts"][0].pk, older_active_post.pk)

    def test_post_detail_page_loads(self):
        response = self.client.get(self.post.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.post.title)
        self.assertNotContains(response, 'class="thread-history"')
        self.assertContains(response, 'class="action-row__votes"', count=1)
        self.assertContains(response, 'class="post-actions__trigger" aria-label="Blog options"', count=1)
        self.assertContains(response, 'class="post-vote-button__count"', count=2)
        self.assertContains(response, '<span class="sr-only">Upvote</span>', html=True)
        self.assertContains(response, '<span class="sr-only">Downvote</span>', html=True)

    def test_post_detail_uses_compact_thread_metadata(self):
        Comment.objects.create(
            post=self.post,
            author=self.user,
            content="A visible contribution.",
        )

        response = self.client.get(self.post.get_absolute_url())

        self.assertContains(response, 'class="post-card__record post-detail__record"')
        self.assertContains(response, 'class="post-detail__last-active"')
        self.assertContains(response, 'class="discussion-stat"', count=3)
        self.assertContains(
            response,
            f"<strong>{self.post.visible_comment_count}</strong>",
            html=True,
        )
        self.assertContains(
            response,
            f"<strong>{self.post.visible_participant_count}</strong>",
            html=True,
        )
        self.assertNotContains(response, 'class="thread-metadata"')

    def test_post_pdf_includes_images_and_source_links(self):
        with (
            tempfile.TemporaryDirectory() as media_root,
            override_settings(MEDIA_ROOT=media_root),
        ):
            self.client.login(username="analyst", password="test-pass-123")
            self.client.post(
                reverse("create_post"),
                self.post_form_data(
                    "A complete PDF archive",
                    content="# Recorded context\n\nA durable **documented** claim.",
                    sources_text=(
                        "https://example.org/archive/report?edition=2 | Election report"
                    ),
                    images=[self.image_upload(size=(640, 360))],
                    image_alt_texts=["Election posters preserved on an archive wall"],
                    image_order="new",
                ),
            )
            post = Post.objects.get(title="A complete PDF archive")

            response = self.client.get(reverse("post_pdf", args=[post.slug]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn(f'filename="{post.slug}.pdf"', response["Content-Disposition"])
        self.assertTrue(response.content.startswith(b"%PDF-"))
        self.assertIn(b"/Subtype /Image", response.content)
        self.assertIn(
            b"https://example.org/archive/report?edition=2",
            response.content,
        )

    def test_premium_verification_badge_appears_beside_member_names(self):
        customer = BillingCustomer.objects.create(
            user=self.user,
            provider_customer_id="cus_verified_member",
        )
        Subscription.objects.create(
            customer=customer,
            provider_subscription_id="sub_verified_member",
            status=Subscription.Status.ACTIVE,
        )
        comment = Comment.objects.create(
            post=self.post,
            author=self.user,
            content="A verified premium contribution.",
            debate_label=Comment.DebateLabel.ADDITION,
        )

        feed_response = self.client.get(reverse("home"))
        detail_response = self.client.get(self.post.get_absolute_url())
        profile_response = self.client.get(reverse("profile", args=[self.user.username]))
        search_response = self.client.get(reverse("search"), {"q": self.user.username})
        self.client.force_login(self.user)
        report_response = self.client.get(reverse("report_comment", args=[comment.pk]))

        for response in (
            feed_response,
            detail_response,
            profile_response,
            search_response,
            report_response,
        ):
            self.assertContains(response, "premium-verification-badge")
            self.assertContains(response, "/static/discussions/img/verify-20.webp")
            self.assertContains(response, "--premium-name-color: #e6b93f")

    def test_non_premium_member_name_has_no_verification_badge(self):
        for response in (
            self.client.get(reverse("home")),
            self.client.get(self.post.get_absolute_url()),
            self.client.get(reverse("profile", args=[self.user.username])),
        ):
            self.assertNotContains(response, "premium-verification-badge")

    def test_badge_subscription_shows_verification_without_premium_name(self):
        customer = BillingCustomer.objects.create(
            user=self.user,
            provider_customer_id="cus_badge_member",
        )
        Subscription.objects.create(
            customer=customer,
            plan=Subscription.Plan.BADGE,
            provider_subscription_id="sub_badge_member",
            status=Subscription.Status.ACTIVE,
        )

        response = self.client.get(reverse("profile", args=[self.user.username]))

        self.assertContains(response, "premium-verification-badge")
        self.assertContains(response, "Verified account")
        self.assertNotContains(response, "--premium-name-color")

    def test_superuser_premium_verification_badge_appears_beside_member_names(self):
        self.user.is_staff = True
        self.user.is_superuser = True
        self.user.save(update_fields=("is_staff", "is_superuser"))

        for response in (
            self.client.get(reverse("home")),
            self.client.get(self.post.get_absolute_url()),
            self.client.get(reverse("profile", args=[self.user.username])),
        ):
            self.assertContains(response, "premium-verification-badge")
            self.assertContains(response, "/static/discussions/img/verify-20.webp")

    def test_post_age_tracks_creation_date_not_thread_activity(self):
        created_at = timezone.now() - timedelta(days=5)
        self.post.created_at = created_at
        self.post.save(update_fields=["created_at"])

        self.assertEqual(self.post.age_days, 5)
        self.assertEqual(self.post.lifespan_days, 0)

        response = self.client.get(reverse("home"))
        self.assertContains(response, date_format(created_at, "DATE_FORMAT"))
        self.assertNotContains(response, "5 days old")

    def test_german_feed_uses_localized_metadata_and_consistent_terms(self):
        created_at = timezone.make_aware(datetime(2026, 7, 12, 12, 0))
        self.post.created_at = created_at
        self.post.save(update_fields=["created_at"])

        response = self.client.get(reverse("home"), HTTP_ACCEPT_LANGUAGE="de")

        self.assertContains(response, "12. Juli 2026")
        self.assertContains(response, "Beitrag erstellen")
        self.assertContains(response, "0 positive Stimmen")
        self.assertContains(response, "0 negative Stimmen")
        self.assertContains(response, 'class="post-meta-tag post-meta-tag--forum"')
        self.assertNotContains(response, 'class="post-meta-tag post-meta-tag--type"')
        self.assertContains(response, 'class="post-card__record"')
        self.assertContains(response, 'class="post-card__footer-stat"', count=4)
        self.assertNotContains(response, "Tage alt")

    def test_category_names_follow_the_selected_language(self):
        english_response = self.client.get(
            reverse("home"),
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assertContains(english_response, "Politics")
        self.assertContains(english_response, "Technology")
        self.assertContains(english_response, "Music")
        self.assertNotContains(english_response, ">Politik<")
        self.assertNotContains(english_response, ">Technologie<")

        german_response = self.client.get(
            reverse("home"),
            HTTP_ACCEPT_LANGUAGE="de",
        )
        self.assertContains(german_response, "Politik")
        self.assertContains(german_response, "Technologie")
        self.assertContains(german_response, "Musik")
        self.assertContains(german_response, "Filme &amp; Serien")

        with translation.override("de"):
            gaming = Category.objects.get(slug="gaming")
            gaming_response = self.client.get(
                gaming.get_absolute_url(),
                HTTP_ACCEPT_LANGUAGE="de",
            )
            self.assertContains(gaming_response, "Gaming-News")
            self.assertContains(gaming_response, "Minecraft")
            self.assertContains(gaming_response, "Spieleentwicklung")
            self.assertContains(gaming_response, "Spielearchivierung")

            politics = Category.objects.get(slug="politics")
            technology = Category.objects.get(slug="technology")
            music = Category.objects.get(slug="music")
            self.assertEqual(str(politics), "Politik")
            self.assertEqual(str(technology), "Technologie")
            self.assertEqual(str(music), "Musik")

    def test_blog_urls_are_canonical_with_legacy_post_compatibility(self):
        self.assertTrue(self.post.get_absolute_url().startswith("/blogs/"))

        response = self.client.get(f"/posts/{self.post.slug}/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.post.title)

    def test_post_author_can_delete_own_post(self):
        self.client.login(username="analyst", password="test-pass-123")

        detail_response = self.client.get(self.post.get_absolute_url())
        self.assertContains(detail_response, reverse("delete_post", args=[self.post.slug]))
        self.assertContains(detail_response, "Delete this blog?")

        response = self.client.post(reverse("delete_post", args=[self.post.slug]))

        self.assertRedirects(response, reverse("home"))
        self.post.refresh_from_db()
        self.assertTrue(self.post.deleted)

        home_response = self.client.get(reverse("home"))
        self.assertNotContains(home_response, self.post.title)

        ruins_response = self.client.get(reverse("archive_ruins"))
        self.assertContains(ruins_response, self.post.title)
        self.assertContains(ruins_response, "[removed: deleted]")

    def test_user_can_upvote_and_downvote_post(self):
        self.client.login(username="analyst", password="test-pass-123")

        response = self.client.post(reverse("toggle_upvote", args=[self.post.slug]))
        self.assertRedirects(response, self.post.get_absolute_url())
        self.assertTrue(self.post.upvotes.filter(pk=self.user.pk).exists())
        self.assertFalse(self.post.downvotes.filter(pk=self.user.pk).exists())

        response = self.client.post(reverse("toggle_downvote", args=[self.post.slug]))
        self.assertRedirects(response, self.post.get_absolute_url())
        self.assertFalse(self.post.upvotes.filter(pk=self.user.pk).exists())
        self.assertTrue(self.post.downvotes.filter(pk=self.user.pk).exists())

        response = self.client.post(reverse("toggle_downvote", args=[self.post.slug]))
        self.assertRedirects(response, self.post.get_absolute_url())
        self.assertFalse(self.post.downvotes.filter(pk=self.user.pk).exists())

    def test_non_author_cannot_delete_post(self):
        other_user = User.objects.create_user(username="observer", password="test-pass-123")
        self.client.login(username=other_user.username, password="test-pass-123")

        detail_response = self.client.get(self.post.get_absolute_url())
        self.assertNotContains(detail_response, reverse("delete_post", args=[self.post.slug]))

        response = self.client.post(reverse("delete_post", args=[self.post.slug]))

        self.assertEqual(response.status_code, 403)
        self.post.refresh_from_db()
        self.assertFalse(self.post.deleted)

    def test_create_post_requires_login(self):
        response = self.client.get(reverse("create_post"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_create_post_shows_sources_field(self):
        self.client.login(username="analyst", password="test-pass-123")

        response = self.client.get(reverse("create_post"))

        self.assertContains(response, "discussions/js/post-composer.js")
        self.assertContains(response, "post-composer__textarea")
        self.assertContains(response, "Sources")
        self.assertContains(response, "One link per line")
        self.assertContains(response, "data-image-uploader")
        self.assertContains(response, "multiple")
        self.assertContains(response, "multipart/form-data")
        self.assertContains(response, "discussions/js/post-image-upload.js")
        self.assertNotContains(response, "data-media-picker")
        self.assertNotContains(response, 'name="is_nsfw"')
        self.assertNotContains(response, 'name="nsfw_reason"')
        self.assertNotContains(response, "Mark as NSFW")
        self.assertNotContains(response, "NSFW context")

    def test_create_post_links_subcategories_to_their_main_forum(self):
        gaming = Category.objects.create(name="Gaming")
        minecraft = Category.objects.create(name="Minecraft", parent=gaming)

        self.client.force_login(self.user)
        response = self.client.get(reverse("create_post"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "discussions/js/dependent-subcategories.js")
        self.assertContains(
            response,
            f'value="{minecraft.pk}" data-parent-id="{gaming.pk}"',
        )

    def test_create_post_rejects_subcategory_from_another_main_forum(self):
        gaming = Category.objects.create(name="Gaming")
        minecraft = Category.objects.create(name="Minecraft", parent=gaming)

        self.client.force_login(self.user)
        response = self.client.post(
            reverse("create_post"),
            self.post_form_data(
                "A mismatched forum selection",
                subcategory=minecraft.pk,
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("subcategory", response.context["form"].errors)
        self.assertFalse(
            Post.objects.filter(title="A mismatched forum selection").exists()
        )

    def test_create_post_ignores_removed_nsfw_fields(self):
        self.client.login(username="analyst", password="test-pass-123")

        response = self.client.post(
            reverse("create_post"),
            self.post_form_data(
                "A post without an NSFW control",
                is_nsfw="on",
                nsfw_reason="Submitted outside the supported form",
            ),
        )

        post = Post.objects.get(title="A post without an NSFW control")
        self.assertRedirects(response, post.get_absolute_url())
        self.assertFalse(post.is_nsfw)
        self.assertEqual(post.nsfw_reason, "")

    def test_create_post_processes_and_displays_uploaded_image(self):
        self.client.login(username="analyst", password="test-pass-123")

        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            response = self.client.post(
                reverse("create_post"),
                self.post_form_data(
                    "A post with a documented image",
                    images=[self.image_upload()],
                    image_alt_texts=["Election posters preserved on an archive wall"],
                    image_order="new",
                ),
            )

            post = Post.objects.get(title="A post with a documented image")
            post_image = post.images.get()
            self.assertRedirects(response, post.get_absolute_url())
            self.assertTrue(post_image.image.name.endswith(".webp"))
            self.assertTrue(post_image.thumbnail.name.endswith(".webp"))
            self.assertEqual((post_image.width, post_image.height), (1200, 800))
            self.assertEqual(post_image.alt_text, "Election posters preserved on an archive wall")
            with Image.open(post_image.image.path) as stored_image:
                self.assertEqual(stored_image.format, "WEBP")
            with Image.open(post_image.thumbnail.path) as thumbnail:
                self.assertLessEqual(max(thumbnail.size), 960)

            detail_response = self.client.get(post.get_absolute_url())
            self.assertContains(detail_response, f'<img class="post-inline-image" src="{post_image.image.url}"')
            self.assertContains(detail_response, 'alt="Election posters preserved on an archive wall"')
            self.assertNotContains(detail_response, "post-images-title")

            home_response = self.client.get(reverse("home"))
            self.assertContains(home_response, "post-card__media")
            self.assertContains(home_response, post_image.thumbnail.url)
            self.assertNotContains(home_response, "<span>1 image</span>")

    def test_create_post_rejects_file_that_is_not_an_image(self):
        self.client.login(username="analyst", password="test-pass-123")
        fake_image = SimpleUploadedFile("not-an-image.jpg", b"not really a jpeg", content_type="image/jpeg")

        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            response = self.client.post(
                reverse("create_post"),
                self.post_form_data("A post with an invalid upload", images=[fake_image]),
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "not-an-image.jpg is not a readable image.")
        self.assertFalse(Post.objects.filter(title="A post with an invalid upload").exists())

    def test_create_post_enforces_image_count_limit(self):
        self.client.login(username="analyst", password="test-pass-123")
        uploads = [self.image_upload(name=f"trace-{index}.png", size=(32, 32)) for index in range(7)]

        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            response = self.client.post(
                reverse("create_post"),
                self.post_form_data("A post with too many images", images=uploads),
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "A blog can contain up to 6 images.")
        self.assertFalse(Post.objects.filter(title="A post with too many images").exists())

    def test_edit_post_reorders_updates_and_removes_images(self):
        self.client.login(username="analyst", password="test-pass-123")

        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            create_response = self.client.post(
                reverse("create_post"),
                self.post_form_data(
                    "A post with editable images",
                    images=[
                        self.image_upload(name="first.png", size=(80, 60)),
                        self.image_upload(name="second.png", size=(100, 70)),
                    ],
                    image_alt_texts=["First trace", "Second trace"],
                ),
            )
            post = Post.objects.get(title="A post with editable images")
            self.assertRedirects(create_response, post.get_absolute_url())
            first, second = list(post.images.all())
            first_image_path = first.image.path
            first_thumbnail_path = first.thumbnail.path

            response = self.client.post(
                reverse("edit_post", args=[post.slug]),
                self.post_form_data(
                    post.title,
                    remove_image_ids=[str(first.pk)],
                    image_order=f"existing:{second.pk}",
                    **{f"image_alt_{second.pk}": "Updated surviving trace"},
                ),
            )

            self.assertRedirects(response, post.get_absolute_url())
            self.assertFalse(PostImage.objects.filter(pk=first.pk).exists())
            self.assertFalse(Path(first_image_path).exists())
            self.assertFalse(Path(first_thumbnail_path).exists())
            second.refresh_from_db()
            self.assertEqual(second.alt_text, "Updated surviving trace")
            self.assertEqual(second.sort_order, 0)

    def test_post_detail_renders_safe_post_formatting(self):
        self.post.content = (
            "# Archive heading\n\n"
            "A **strong** claim with *context*.\n\n"
            "- first trace\n"
            "- second trace\n\n"
            "> quoted source note\n\n"
            "<script>alert('xss')</script>"
        )
        self.post.save(update_fields=["content"])

        response = self.client.get(self.post.get_absolute_url())

        self.assertContains(response, "<h2>Archive heading</h2>", html=True)
        self.assertContains(response, "<strong>strong</strong>", html=True)
        self.assertContains(response, "<em>context</em>", html=True)
        self.assertContains(response, "<li>first trace</li>", html=True)
        self.assertContains(response, "<blockquote>quoted source note</blockquote>", html=True)
        self.assertContains(response, "&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;")
        self.assertNotContains(response, "<script>alert")

    def test_create_post_saves_sources(self):
        self.client.login(username="analyst", password="test-pass-123")

        response = self.client.post(
            reverse("create_post"),
            {
                "title": "A post with durable source links",
                "post_type": Post.PostType.DISCUSSION,
                "category": self.category.pk,
                "subcategory": "",
                "content": "This post has enough context to cite durable source links.",
                "sources_text": "https://example.org/archive/report | Election report\nnews.ycombinator.com/item?id=42",
                "tags_text": "Archive",
            },
        )

        post = Post.objects.get(title="A post with durable source links")
        sources = list(post.sources.order_by("sort_order"))
        self.assertRedirects(response, post.get_absolute_url())
        self.assertEqual(len(sources), 2)
        self.assertEqual(sources[0].title, "Election report")
        self.assertEqual(sources[0].source_platform, "Example")
        self.assertEqual(sources[1].source_url, "https://news.ycombinator.com/item?id=42")
        self.assertEqual(sources[1].source_platform, "Hacker News")

        detail_response = self.client.get(post.get_absolute_url())
        self.assertNotContains(detail_response, 'class="post-sources"')
        self.assertContains(detail_response, "Election report")
        self.assertContains(detail_response, "https://example.org/archive/report")

        home_response = self.client.get(reverse("home"))
        self.assertContains(home_response, "post-card__sources")
        self.assertContains(home_response, "2 sources")

    def test_create_post_turns_inline_hashtags_into_tags(self):
        self.client.login(username="analyst", password="test-pass-123")
        Tag.objects.create(name="EU")

        response = self.client.post(
            reverse("create_post"),
            {
                "title": "Inline hashtag note",
                "category": self.category.pk,
                "subcategory": "",
                "content": "Talking about #system and #eu, not about issue #1 or &#39;.",
                "tags_text": "Archive, System",
            },
        )

        post = Post.objects.get(title="Inline hashtag note")
        self.assertRedirects(response, post.get_absolute_url())
        self.assertEqual(
            sorted(post.tags.values_list("name", flat=True)),
            ["Archive", "EU", "System"],
        )

        detail_response = self.client.get(post.get_absolute_url())
        system_tag = Tag.objects.get(name="System")
        self.assertContains(
            detail_response,
            f'<a class="hashtag" href="{system_tag.get_absolute_url()}">#system</a>',
            html=True,
        )
        self.assertContains(detail_response, "issue #1")

    def test_create_post_allows_short_content(self):
        self.client.login(username="analyst", password="test-pass-123")

        response = self.client.post(
            reverse("create_post"),
            {
                "title": "Short archive note",
                "post_type": Post.PostType.DISCUSSION,
                "category": self.category.pk,
                "subcategory": "",
                "content": "Short note.",
                "tags_text": "",
            },
        )

        post = Post.objects.get(title="Short archive note")
        self.assertRedirects(response, post.get_absolute_url())
        self.assertEqual(post.content, "Short note.")

    def test_create_post_rejects_invalid_source_url(self):
        self.client.login(username="analyst", password="test-pass-123")

        response = self.client.post(
            reverse("create_post"),
            {
                "title": "A post with broken source",
                "post_type": Post.PostType.DISCUSSION,
                "category": self.category.pk,
                "subcategory": "",
                "content": "This should not publish.",
                "sources_text": "not a url",
                "tags_text": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Enter one valid source URL per line.")
        self.assertFalse(Post.objects.filter(title="A post with broken source").exists())

    def test_registration_creates_profile(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "new_member",
                "display_name": "New Member",
                "email": "new@example.com",
                "password1": REGISTRATION_PASSWORD,
                "password2": REGISTRATION_PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(username="new_member", profile__display_name="New Member").exists())

    def test_settings_page_has_separate_sections(self):
        self.client.login(username="analyst", password="test-pass-123")
        response = self.client.get(reverse("settings"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Interface language")
        self.assertContains(response, "Display preferences")
        self.assertContains(response, "Access details")
        self.assertContains(response, "Profile settings")
        self.assertContains(response, reverse("set_language"))

    def test_profile_image_fields_load_accessible_cropper(self):
        self.client.login(username="analyst", password="test-pass-123")

        for url_name in ("edit_profile", "settings"):
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'data-profile-crop="avatar"')
                self.assertContains(response, 'data-profile-crop="banner"')
                self.assertContains(response, 'data-crop-aspect="4"')
                self.assertContains(response, "profile-image-cropper.js")
                self.assertContains(response, "data-profile-image-cropper")
                self.assertContains(response, "data-crop-viewport")
                self.assertContains(response, 'type="range"')

    def test_settings_page_uses_active_html_language(self):
        self.client.login(username="analyst", password="test-pass-123")

        response = self.client.get(reverse("settings"), HTTP_ACCEPT_LANGUAGE="de")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<html lang="de" dir="ltr">')

    def test_language_form_changes_settings_language(self):
        self.client.login(username="analyst", password="test-pass-123")
        response = self.client.post(
            reverse("set_language"),
            {
                "language": "de",
                "next": reverse("settings"),
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<html lang="de" dir="ltr">')
        self.assertContains(response, "Oberflächensprache")

    def test_account_settings_update_email(self):
        self.client.login(username="analyst", password="test-pass-123")
        response = self.client.post(
            reverse("settings"),
            {
                "section": "account",
                "email": "analyst@example.com",
                "current_password": "test-pass-123",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "analyst@example.com")

    def test_appearance_settings_save_accent_color(self):
        self.client.login(username="analyst", password="test-pass-123")
        response = self.client.post(
            reverse("settings"),
            {
                "section": "appearance",
                "accent_color": "#335577",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.accent_color, "#335577")

    def test_manual_theme_is_unavailable_even_with_a_legacy_preference(self):
        self.assertNotContains(self.client.get(reverse("home")), "data-theme-toggle")
        self.user.profile.theme_preference = "dark"
        self.user.profile.save(update_fields=["theme_preference"])
        self.client.force_login(self.user)
        settings_url = reverse("settings")
        for url in (settings_url, reverse("edit_profile")):
            response = self.client.get(url)
            self.assertNotContains(response, 'name="theme_preference"')
            self.assertNotContains(response, 'data-theme="dark"')
            self.assertNotContains(response, "theme-choice")

        response = self.client.post(
            settings_url,
            {
                "section": "appearance",
                "theme_preference": "system",
                "accent_color": "#335577",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.theme_preference, "dark")

    def test_non_premium_account_sees_default_and_cannot_change_name_color(self):
        self.user.profile.premium_name_color = "#112233"
        self.user.profile.save(update_fields=["premium_name_color"])
        self.client.login(username="analyst", password="test-pass-123")
        settings = self.client.get(reverse("settings"), {"lang": "en"})
        self.assertContains(settings, "<dt>Name color</dt>")
        self.assertContains(settings, "<dd>Default</dd>")
        self.assertNotContains(settings, 'name="premium_name_color"')
        self.assertNotContains(self.client.get(reverse("edit_profile")), 'name="premium_name_color"')
        self.assertNotContains(self.client.get(reverse("profile", args=[self.user.username])), "--premium-name-color:")
        response = self.client.post(
            reverse("settings"),
            {
                "section": "appearance",
                "accent_color": "#335577",
                "premium_name_color": "#ff0000",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.premium_name_color, "#112233")

    def test_premium_account_can_save_name_color(self):
        customer = BillingCustomer.objects.create(user=self.user, provider_customer_id="cus_name_color")
        Subscription.objects.create(
            customer=customer,
            provider_subscription_id="sub_name_color",
            status=Subscription.Status.ACTIVE,
        )
        self.client.login(username="analyst", password="test-pass-123")
        settings = self.client.get(reverse("settings"))
        self.assertContains(settings, 'name="premium_name_color"')
        self.assertNotContains(settings, 'name="theme_preference"')

        response = self.client.post(
            reverse("settings"),
            {
                "section": "appearance",
                "theme_preference": "signal",
                "accent_color": "#335577",
                "premium_name_color": "#f2f2f2",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.theme_preference, "system")
        self.assertEqual(self.user.profile.premium_name_color, "#f2f2f2")

        profile_response = self.client.get(reverse("profile", args=[self.user.username]))
        self.assertContains(profile_response, "--premium-name-color: #f2f2f2")

    def test_profile_settings_update_public_profile_fields(self):
        self.client.login(username="analyst", password="test-pass-123")
        response = self.client.post(
            reverse("settings"),
            {
                "section": "profile",
                "display_name": "Archive Analyst",
                "bio": "Long-running archive participant.",
                "profile_image": "",
                "banner_image": "",
                "location": "EU",
                "website": "",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.display_name, "Archive Analyst")
        self.assertEqual(self.user.profile.location, "EU")

    def test_profile_supports_uploaded_banner_avatar_and_bio(self):
        self.client.login(username="analyst", password="test-pass-123")

        with tempfile.TemporaryDirectory() as media_root, override_settings(
            MEDIA_ROOT=media_root
        ):
            response = self.client.post(
                reverse("settings"),
                {
                    "section": "profile",
                    "display_name": "Archive Analyst",
                    "bio": "Long-running notes on institutions and public memory.",
                    "profile_image_file": self.image_upload(
                        name="avatar.png", size=(640, 640)
                    ),
                    "banner_image_file": self.image_upload(
                        name="banner.png", size=(1600, 400)
                    ),
                    "profile_image": "",
                    "banner_image": "",
                    "location": "EU",
                    "website": "",
                },
            )

            self.assertEqual(response.status_code, 302)
            self.user.profile.refresh_from_db()
            self.assertTrue(self.user.profile.profile_image_file.name.endswith(".webp"))
            self.assertTrue(self.user.profile.banner_image_file.name.endswith(".webp"))

            profile_response = self.client.get(
                reverse("profile", args=[self.user.username])
            )
            self.assertContains(
                profile_response,
                "Long-running notes on institutions and public memory.",
            )
            self.assertContains(profile_response, "profile-cover__image")
            self.assertContains(
                profile_response, self.user.profile.profile_image_file.url
            )
            self.assertContains(
                profile_response, self.user.profile.banner_image_file.url
            )
            self.assertNotContains(profile_response, "Longevity")

    def test_regular_account_cannot_upload_profile_gifs(self):
        self.client.login(username="analyst", password="test-pass-123")

        with tempfile.TemporaryDirectory() as media_root, override_settings(
            MEDIA_ROOT=media_root
        ):
            response = self.client.post(
                reverse("settings"),
                {
                    "section": "profile",
                    "display_name": "Archive Analyst",
                    "bio": "",
                    "profile_image_file": self.animated_gif_upload(),
                    "profile_image": "",
                    "banner_image": "",
                    "location": "",
                    "website": "",
                },
            )

            self.assertEqual(response.status_code, 200)
            self.assertContains(
                response,
                "Choose a still image for this account.",
            )
            self.user.profile.refresh_from_db()
            self.assertFalse(self.user.profile.profile_image_file)

    def test_premium_account_keeps_animated_avatar_and_banner_gifs(self):
        customer = BillingCustomer.objects.create(
            user=self.user,
            provider_customer_id="cus_profile_gif",
        )
        subscription = Subscription.objects.create(
            customer=customer,
            provider_subscription_id="sub_profile_gif",
            status=Subscription.Status.ACTIVE,
        )
        self.client.login(username="analyst", password="test-pass-123")

        with tempfile.TemporaryDirectory() as media_root, override_settings(
            MEDIA_ROOT=media_root
        ):
            response = self.client.post(
                reverse("settings"),
                {
                    "section": "profile",
                    "display_name": "Archive Analyst",
                    "bio": "",
                    "profile_image_file": self.animated_gif_upload(
                        name="avatar.gif", size=(320, 320)
                    ),
                    "banner_image_file": self.animated_gif_upload(
                        name="banner.gif", size=(800, 200)
                    ),
                    "profile_image": "",
                    "banner_image": "",
                    "location": "",
                    "website": "",
                },
            )

            self.assertEqual(response.status_code, 302)
            self.user.profile.refresh_from_db()
            self.assertTrue(self.user.profile.profile_image_file.name.endswith(".gif"))
            self.assertTrue(self.user.profile.banner_image_file.name.endswith(".gif"))

            for image_field in (
                self.user.profile.profile_image_file,
                self.user.profile.banner_image_file,
            ):
                with Image.open(image_field.path) as saved_gif:
                    self.assertEqual(saved_gif.format, "GIF")
                    self.assertEqual(saved_gif.n_frames, 2)

            profile_response = self.client.get(
                reverse("profile", args=[self.user.username])
            )
            self.assertContains(profile_response, self.user.profile.profile_image_file.url)
            self.assertContains(profile_response, self.user.profile.banner_image_file.url)

            subscription.status = Subscription.Status.CANCELED
            subscription.save(update_fields=["status", "updated_at"])
            self.user.refresh_from_db()
            self.assertEqual(self.user.profile.profile_image_src, "")
            self.assertEqual(self.user.profile.banner_image_src, "")

    def test_profile_upload_accepts_gif_only_for_premium_accounts(self):
        self.client.login(username="analyst", password="test-pass-123")

        regular_response = self.client.get(reverse("edit_profile"))
        self.assertNotContains(regular_response, "image/gif")
        self.assertNotContains(regular_response, "Premium adds animated GIFs.")

        customer = BillingCustomer.objects.create(
            user=self.user,
            provider_customer_id="cus_profile_gif_accept",
        )
        Subscription.objects.create(
            customer=customer,
            provider_subscription_id="sub_profile_gif_accept",
            status=Subscription.Status.ACTIVE,
        )
        premium_response = self.client.get(reverse("edit_profile"))

        self.assertContains(premium_response, "image/gif")
        self.assertContains(premium_response, "GIFs use the full frame.")

    def test_archive_page_loads_with_sorting(self):
        response = self.client.get(reverse("archive"), {"sort": "discussed"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.post.title)
        self.assertContains(response, "Most discussed")

    def test_archive_uses_one_navigation_filters_and_standard_post_list(self):
        response = self.client.get(reverse("archive"))
        self.assertContains(response, 'class="archive-layout"', count=1)
        self.assertContains(response, 'class="side-panel forum-panel"', count=1)
        self.assertContains(response, 'class="side-panel insight-panel"', count=1)
        self.assertContains(response, 'class="archive-navigation"', count=1)
        self.assertContains(response, 'class="archive-filters"', count=1)
        self.assertContains(response, reverse("archive_ruins"))
        self.assertNotContains(response, reverse("user_graveyard"))
        self.assertNotContains(response, "/predictions/")
        self.assertNotContains(response, 'class="archive-timeline"')
        self.assertContains(response, self.post.title)

    def test_archive_ranked_sort_is_selected_in_filter(self):
        response = self.client.get(reverse("archive_controversial"))
        self.assertEqual(response.context["form"]["sort"].value(), "controversial")
        self.assertContains(response, 'value="controversial" selected')
        self.assertContains(response, self.post.title)

    def test_archive_view_switch_preserves_subject_and_uses_its_default_order(self):
        tag = Tag.objects.create(name="Democracy")
        self.post.tags.add(tag)
        response = self.client.get(reverse("archive"), {
            "q": "election", "category": self.category.pk, "tag": "Democracy",
            "sort": "popular", "page": "2", "lang": "en",
        })
        view_query = response.context["archive_view_query"]
        self.assertNotIn("sort=", view_query)
        self.assertNotIn("page=", view_query)
        selected = self.client.get(reverse("archive_oldest") + "?" + view_query)
        self.assertEqual(selected.context["selected_sort"], "oldest")
        self.assertContains(selected, self.post.title)
        self.assertEqual(selected.context["form"]["category"].value(), str(self.category.pk))
        self.assertEqual(selected.context["form"]["tag"].value(), "Democracy")
        self.assertEqual(selected.context["query"], "election")
        self.assertIn("lang=en", selected.context["archive_reset_url"])

    def test_archive_preset_pages_load(self):
        self.post.locked = True
        self.post.save(update_fields=["locked"])

        for url_name, title in [
            ("archive_on_this_day", "On This Day"),
            ("archive_oldest", "Oldest Threads"),
            ("archive_revived", "Recently Revived"),
            ("archive_controversial", "Most Controversial"),
            ("archive_ruins", "Hall of Ruins"),
            ("user_graveyard", "User Graveyard"),
        ]:
            response = self.client.get(reverse(url_name))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, title)

    def test_hall_of_ruins_shows_removed_thread_placeholder(self):
        self.post.deleted = True
        self.post.removed_reason = RemovalReason.SPAM
        self.post.save(update_fields=["deleted", "removed_reason"])

        response = self.client.get(reverse("archive_ruins"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.post.title)
        self.assertContains(response, "[removed: Spam]")

    def test_tag_page_loads(self):
        tag = Tag.objects.create(name="Democracy")
        self.post.tags.add(tag)

        response = self.client.get(reverse("tag_detail", args=[tag.slug]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.post.title)
        self.assertContains(response, "Democracy")

    def test_external_sources_page_lists_source_cards(self):
        source = ExternalSource.objects.get(slug="bluesky")
        thread = ExternalThread.objects.create(
            source=source,
            platform=source.name,
            author_handle="@analyst.example",
            source_url="https://bsky.app/profile/analyst.example/post/1",
            title="A public debate about platform archives",
            short_excerpt="A short public excerpt used as source context.",
            category=self.category,
            license_note=source.default_license_note,
        )

        response = self.client.get(reverse("external_sources"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, thread.title)
        self.assertContains(response, "External discussion")
        self.assertContains(response, "Original source")
        self.assertContains(response, "Start Anbloq discussion")

    def test_external_source_form_creates_source_card(self):
        source = ExternalSource.objects.get(slug="stack-exchange")
        self.client.login(username="analyst", password="test-pass-123")

        response = self.client.post(
            reverse("create_external_source"),
            {
                "source": source.pk,
                "external_id": "question-123",
                "author_handle": "archive-user",
                "source_url": "https://stackoverflow.com/questions/123/example",
                "title": "How should old technical knowledge be preserved?",
                "short_excerpt": "A short excerpt from a public technical discussion.",
                "status": ExternalThread.Status.AVAILABLE,
                "license_note": "CC BY-SA with attribution required.",
                "import_method": ExternalThread.ImportMethod.MANUAL,
                "category": self.category.pk,
                "subcategory": "",
                "tags_text": "Technology, Archive",
            },
        )

        self.assertRedirects(response, reverse("external_sources"))
        thread = ExternalThread.objects.get(external_id="question-123")
        self.assertEqual(thread.platform, "Stack Exchange")
        self.assertEqual(thread.created_by, self.user)
        self.assertTrue(thread.tags.filter(name="Archive").exists())

    def test_external_source_quick_search_can_create_source_card(self):
        source = ExternalSource.objects.get(slug="hacker-news")
        self.client.login(username="analyst", password="test-pass-123")

        search_response = self.client.get(
            reverse("create_external_source"),
            {"q": "https://news.ycombinator.com/item?id=42"},
        )

        self.assertEqual(search_response.status_code, 200)
        self.assertContains(search_response, "Find the original source")
        self.assertContains(search_response, "Save source card")
        self.assertContains(search_response, source.name)

        response = self.client.post(
            reverse("create_external_source"),
            {
                "source": source.pk,
                "source_url": "https://news.ycombinator.com/item?id=42",
                "title": "Item",
                "short_excerpt": "",
                "status": ExternalThread.Status.AVAILABLE,
                "license_note": "Link-only reference; original platform remains the source of record.",
                "import_method": ExternalThread.ImportMethod.MANUAL,
                "tags_text": "",
            },
        )

        self.assertRedirects(response, reverse("external_sources"))
        thread = ExternalThread.objects.get(source_url="https://news.ycombinator.com/item?id=42")
        self.assertEqual(thread.source, source)
        self.assertEqual(thread.created_by, self.user)

    def test_external_sources_page_searches_saved_source_cards(self):
        source = ExternalSource.objects.get(slug="hacker-news")
        matched = ExternalThread.objects.create(
            source=source,
            platform=source.name,
            source_url="https://news.ycombinator.com/item?id=84",
            title="EU AI Act debate on durable platform records",
            short_excerpt="Policy arguments about transparent archives.",
            category=self.category,
            license_note=source.default_license_note,
        )
        ExternalThread.objects.create(
            source=source,
            platform=source.name,
            source_url="https://news.ycombinator.com/item?id=85",
            title="Unrelated release notes",
            short_excerpt="A separate technical discussion.",
            category=self.category,
            license_note=source.default_license_note,
        )

        response = self.client.get(reverse("external_sources"), {"q": "EU AI Act"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, matched.title)
        self.assertContains(response, 'value="EU AI Act"')
        self.assertContains(response, "Search Wikipedia")
        self.assertNotContains(response, "Unrelated release notes")

    def test_external_sources_page_link_can_create_source_card(self):
        source = ExternalSource.objects.get(slug="hacker-news")
        self.client.login(username="analyst", password="test-pass-123")

        search_response = self.client.get(
            reverse("external_sources"),
            {"q": "https://news.ycombinator.com/item?id=86"},
        )

        self.assertEqual(search_response.status_code, 200)
        self.assertContains(search_response, "Save source card")
        self.assertContains(search_response, source.name)

        response = self.client.post(
            reverse("create_external_source"),
            {
                "source": source.pk,
                "source_url": "https://news.ycombinator.com/item?id=86",
                "title": "Item",
                "short_excerpt": "",
                "status": ExternalThread.Status.AVAILABLE,
                "license_note": "Link-only reference; original platform remains the source of record.",
                "import_method": ExternalThread.ImportMethod.MANUAL,
                "tags_text": "",
            },
        )

        self.assertRedirects(response, reverse("external_sources"))
        thread = ExternalThread.objects.get(source_url="https://news.ycombinator.com/item?id=86")
        self.assertEqual(thread.source, source)
        self.assertEqual(thread.created_by, self.user)

    def test_automatic_source_import_creates_approved_source_card(self):
        source = ExternalSource.objects.get(slug="hacker-news")
        rule = ExternalImportRule.objects.create(
            name="Daily test sources",
            source=source,
            query="AI regulation",
            search_terms=["AI regulation"],
            category=self.category,
            min_external_score=10,
            min_comment_count=5,
            daily_limit=20,
        )
        candidate = SourceCandidate(
            external_id="424242",
            author_handle="hn-user",
            source_url="https://news.ycombinator.com/item?id=424242",
            title="AI regulation becomes a platform governance debate",
            short_excerpt="Hacker News discussion with 40 comments and 80 points.",
            published_at=timezone.now(),
            external_score=80,
            external_comment_count=40,
            external_last_activity_at=timezone.now(),
            matched_terms=["AI regulation"],
        )

        with patch("sources.importer.fetch_candidates", return_value=[candidate]):
            result = import_sources_for_rule(rule, limit=20)

        self.assertEqual(result["created"], 1)
        thread = ExternalThread.objects.get(external_id="424242")
        self.assertEqual(thread.import_method, ExternalThread.ImportMethod.API)
        self.assertEqual(thread.review_status, ExternalThread.ReviewStatus.APPROVED)
        self.assertEqual(thread.import_rule, rule)
        self.assertGreater(thread.archive_score, 0)
        self.assertEqual(thread.external_comment_count, 40)

    def test_external_sources_page_hides_pending_review_cards(self):
        source = ExternalSource.objects.get(slug="hacker-news")
        ExternalThread.objects.create(
            source=source,
            platform=source.name,
            source_url="https://news.ycombinator.com/item?id=1",
            title="Visible approved source",
            category=self.category,
            review_status=ExternalThread.ReviewStatus.APPROVED,
        )
        ExternalThread.objects.create(
            source=source,
            platform=source.name,
            source_url="https://news.ycombinator.com/item?id=2",
            title="Hidden pending source",
            category=self.category,
            review_status=ExternalThread.ReviewStatus.PENDING_REVIEW,
        )

        response = self.client.get(reverse("external_sources"))

        self.assertContains(response, "Visible approved source")
        self.assertNotContains(response, "Hidden pending source")

    def test_unreviewed_sources_are_not_suggested_or_republished(self):
        thread = ExternalThread.objects.create(
            source=ExternalSource.objects.get(slug="hacker-news"),
            source_url="https://example.org/reference",
            title="Unpublished source title",
            category=self.category,
        )
        submit = reverse("start_external_discussion", args=[thread.pk])
        for status in (ExternalThread.ReviewStatus.PENDING_REVIEW, ExternalThread.ReviewStatus.REJECTED):
            thread.review_status = status
            thread.save()
            self.client.logout()
            response = self.client.get(reverse("external_sources"), {"q": thread.source_url})
            self.assertNotContains(response, thread.title)
            self.client.force_login(self.user)
            self.assertEqual(self.client.post(submit).status_code, 404)
        thread.review_status = ExternalThread.ReviewStatus.ARCHIVED_ONLY
        thread.save()
        response = self.client.get(reverse("external_sources"))
        self.assertContains(response, thread.title)
        self.assertNotContains(response, submit)
        self.assertEqual(self.client.post(submit).status_code, 404)
        self.assertFalse(Post.objects.filter(title=thread.title).exists())

    def test_adult_sources_require_opt_in_and_keep_the_adult_label(self):
        thread = ExternalThread.objects.create(
            source=ExternalSource.objects.get(slug="mastodon"),
            source_url="https://example.org/adult",
            title="Adult forum reference",
            category=Category.objects.get(slug="18-plus"),
        )
        response = self.client.get(reverse("external_sources"), {"q": thread.source_url})
        self.assertNotContains(response, thread.title)
        self.client.force_login(self.user)
        submit = reverse("start_external_discussion", args=[thread.pk])
        self.assertEqual(self.client.post(submit).status_code, 404)
        self.user.safety_status.show_nsfw = True
        self.user.safety_status.save()
        self.assertContains(self.client.get(reverse("external_sources")), thread.title)
        self.assertEqual(self.client.post(submit).status_code, 302)
        thread.refresh_from_db()
        self.assertTrue(thread.discussion_post.is_nsfw)
        self.assertEqual(thread.discussion_post.nsfw_reason, "18+")

    def test_hidden_source_excerpt_is_not_copied_into_a_discussion(self):
        thread = ExternalThread.objects.create(
            source=ExternalSource.objects.get(slug="mastodon"),
            source_url="https://example.org/no-longer-public",
            title="An archived source",
            category=self.category,
            status=ExternalThread.Status.PRIVATE,
            short_excerpt="This excerpt is no longer public.",
        )
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(reverse("start_external_discussion", args=[thread.pk])).status_code, 302)
        thread.refresh_from_db()
        self.assertNotIn(thread.short_excerpt, thread.discussion_post.content)

    def test_external_source_discussion_creates_native_post(self):
        source = ExternalSource.objects.get(slug="mastodon")
        thread = ExternalThread.objects.create(
            source=source,
            platform=source.name,
            author_handle="@public@example.social",
            source_url="https://example.social/@public/1",
            title="A federated thread about moderation traces",
            short_excerpt="A short excerpt for context, not a full copied thread.",
            category=self.category,
            license_note="Check instance terms before reuse.",
        )
        self.client.login(username="analyst", password="test-pass-123")

        response = self.client.post(reverse("start_external_discussion", args=[thread.pk]))

        thread.refresh_from_db()
        self.assertRedirects(response, thread.discussion_post.get_absolute_url())
        self.assertEqual(thread.discussion_post.author, self.user)
        self.assertIn("External source reference", thread.discussion_post.content)
        self.assertIn(thread.source_url, thread.discussion_post.content)
        self.assertIn("Check instance terms before reuse.", thread.discussion_post.content)
    def test_pages_index_and_java_detail_load(self):
        java_page = Page.objects.get(slug="java")
        self.assertEqual(len(java_page.sections), 12)
        self.assertTrue(all(len(section["body"]) > 700 for section in java_page.sections))

        index_response = self.client.get(reverse("pages"))
        self.assertEqual(index_response.status_code, 200)
        self.assertContains(index_response, "Reference pages")
        self.assertContains(index_response, java_page.title)

        detail_response = self.client.get(java_page.get_absolute_url())
        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(detail_response, "What Java is")
        self.assertContains(detail_response, "The JVM and runtime model")
        self.assertContains(detail_response, "Framework ecosystem")
        self.assertContains(detail_response, "Backend, enterprise, and institutional software")
        self.assertContains(detail_response, "Strengths, criticism, and tradeoffs")
        self.assertContains(detail_response, "Anbloq discussion context")

    def test_feed_sidebar_avoids_duplicate_reference_links(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Sources & records")
        self.assertNotContains(response, "Reference pages")
        self.assertNotContains(response, "Saved links and external records")
        self.assertContains(response, reverse("knowledge"))
        self.assertContains(response, reverse("source_library"))
        self.assertContains(response, "Anbloq Library")
        self.assertContains(response, reverse("library:index"))
        self.assertNotContains(response, "Media archive")
        self.assertNotContains(response, "/pages/java/")

    def test_social_navigation_keeps_sources_and_excludes_library(self):
        response = self.client.get(reverse("archive"))

        self.assertContains(
            response,
            f'<a href="{reverse("source_library")}"',
        )
        self.assertContains(response, "<span>Sources</span>", count=2)
        self.assertNotContains(response, f'href="{reverse("library:index")}"')

    def test_account_menu_does_not_duplicate_sources_navigation(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("home"))

        self.assertContains(
            response,
            f'<a href="{reverse("source_library")}"',
            count=2,
        )
        self.assertNotContains(response, "<span>Source library</span>")

    def test_knowledge_page_exposes_accessible_search(self):
        java_page = Page.objects.get(slug="java")

        response = self.client.get(reverse("knowledge"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<search>')
        self.assertContains(response, 'type="search"', count=1)
        self.assertContains(response, 'data-knowledge-input')
        self.assertNotContains(response, "Find a Wikipedia reference")
        self.assertContains(response, 'data-language="en"')
        self.assertContains(response, reverse("knowledge_forum", args=["advanced-mathematics"]))
        self.assertContains(response, reverse("knowledge_article"))
        self.assertContains(response, "knowledge/js/knowledge-search.js")
        self.assertContains(response, "All knowledge articles")
        self.assertContains(response, java_page.title)
        self.assertContains(response, java_page.get_absolute_url())
        self.assertNotContains(response, "Knowledge database")
        self.assertNotContains(response, "Reference articles")
        self.assertNotContains(response, "Recently opened")
        self.assertNotContains(response, 'class="knowledge-methods"')

        filtered = self.client.get(reverse("knowledge"), {"q": "Java"})
        self.assertContains(filtered, 'value="Java"')
        self.assertContains(filtered, java_page.get_absolute_url())
        self.assertContains(filtered, "Results on Anbloq")

    def test_knowledge_search_uses_selected_interface_language(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "de"

        response = self.client.get(reverse("knowledge"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-language="de"')
        self.assertContains(response, "Anbloq und Wikipedia durchsuchen")
        self.assertNotContains(response, "Wikipedia-Sprache")
        self.assertNotContains(response, "?language=")

    def test_knowledge_language_query_cannot_override_interface_language(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "de"
        german_page = Page.objects.create(
            title="Deutscher Wissenseintrag",
            wikipedia_title="Deutscher Wissenseintrag",
            wikipedia_language="de",
        )
        english_page = Page.objects.create(
            title="English knowledge entry",
            wikipedia_title="English knowledge entry",
            wikipedia_language="en",
        )

        response = self.client.get(
            reverse("knowledge"),
            {"language": "en"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-language="de"')
        self.assertContains(response, german_page.title)
        self.assertNotContains(response, english_page.title)
        self.assertNotContains(response, '<div class="knowledge-language"')

    @patch("knowledge.views.fetch_wikipedia_summary")
    def test_knowledge_import_uses_interface_language(self, fetch_summary):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "de"
        fetch_summary.return_value = {
            "title": "Europäische Union",
            "summary": "Politischer und wirtschaftlicher Staatenverbund.",
            "extract": "Die Europäische Union ist ein Staatenverbund.",
            "sections": [],
            "source_url": "https://de.wikipedia.org/wiki/Europäische_Union",
            "image_url": "",
            "image_width": None,
            "image_height": None,
            "language": "de",
            "import_version": IMPORT_VERSION,
        }

        self.client.force_login(self.user)
        response = self.client.post(
            reverse("knowledge_article"),
            {"title": "Europäische Union", "language": "en"},
        )

        page = Page.objects.get(
            wikipedia_title="Europäische Union",
            wikipedia_language="de",
        )
        self.assertRedirects(response, page.get_absolute_url())
        fetch_summary.assert_called_once_with("Europäische Union", "de")

    @patch("knowledge.views.fetch_wikipedia_summary")
    def test_knowledge_article_click_creates_page_and_redirects(self, fetch_summary):
        fetch_summary.return_value = {
            "title": "European Union",
            "summary": "Political and economic union.",
            "extract": "The European Union is a political and economic union.",
            "sections": [
                {"heading": "Introduction", "body": "The European Union is a political and economic union."},
                {"heading": "History", "body": "Its institutional history spans several decades."},
            ],
            "source_url": "https://en.wikipedia.org/wiki/European_Union",
            "image_url": "https://upload.wikimedia.org/european-union.jpg",
            "image_width": 1200,
            "image_height": 800,
            "language": "en",
            "import_version": IMPORT_VERSION,
        }

        self.client.force_login(self.user)
        response = self.client.post(
            reverse("knowledge_article"),
            {"title": "European Union", "language": "en"},
        )

        page = Page.objects.get(wikipedia_title="European Union", wikipedia_language="en")
        self.assertRedirects(response, page.get_absolute_url())
        self.assertEqual(len(page.sections), 2)
        self.assertEqual(page.sections[1]["heading"], "History")
        self.assertEqual(page.image_url, "https://upload.wikimedia.org/european-union.jpg")
        self.assertEqual(page.image_width, 1200)

        detail_response = self.client.get(page.get_absolute_url())
        self.assertContains(detail_response, page.image_url)
        self.assertContains(detail_response, 'id="chapter-2"')
        self.assertContains(detail_response, 'href="#chapter-2"')
        self.assertContains(detail_response, "02")

    @patch("knowledge.views.fetch_wikipedia_summary")
    def test_existing_wikipedia_page_is_reused_without_refetching(self, fetch_summary):
        page = Page.objects.create(
            title="European Union",
            wikipedia_title="European Union",
            wikipedia_language="en",
            wikipedia_import_version=IMPORT_VERSION,
            source_url="https://en.wikipedia.org/wiki/European_Union",
        )

        response = self.client.get(
            reverse("knowledge_article"),
            {"title": "European Union", "language": "en"},
        )

        self.assertRedirects(response, page.get_absolute_url())
        fetch_summary.assert_not_called()

    def test_full_wikipedia_extract_is_split_into_article_sections(self):
        extract = (
            "A detailed introduction with several useful facts.\n\n"
            "History\nThe first historical paragraph.\n\nThe second historical paragraph.\n\n"
            "Technology\nTechnical background and implementation details.\n\n"
            "References\nA reference list that should not become an article section."
        )
        metadata = [
            {"line": "History", "level": "2"},
            {"line": "Technology", "level": "2"},
            {"line": "References", "level": "2"},
        ]

        sections = _article_sections(extract, metadata, "en")

        self.assertEqual([section["heading"] for section in sections], ["Introduction", "History", "Technology"])
        self.assertIn("second historical paragraph", sections[1]["body"])

    def test_wikipedia_images_are_limited_to_https_wikimedia_hosts(self):
        image = _wikimedia_image(
            {
                "source": "https://upload.wikimedia.org/example.jpg",
                "width": "1200",
                "height": 800,
            }
        )

        self.assertEqual(image["url"], "https://upload.wikimedia.org/example.jpg")
        self.assertEqual(image["width"], 1200)
        self.assertEqual(
            _wikimedia_image({"source": "https://example.com/tracker.jpg"})["url"],
            "",
        )

    def test_page_sitemap_contains_published_page_urls(self):
        page = Page.objects.create(title="Sitemap topic")

        response = self.client.get(reverse("page_sitemap"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/xml")
        self.assertContains(response, page.get_absolute_url())

    def test_report_post_creates_report(self):
        reporter = User.objects.create_user(
            username="reporter",
            password="test-pass-123",
        )
        self.client.force_login(reporter)
        response = self.client.post(
            reverse("report_post", args=[self.post.slug]),
            {
                "reason": Report.Reason.SPAM,
                "detail": "Repeated low-quality promotional content.",
                "good_faith": "on",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            Report.objects.filter(
                post=self.post,
                reporter=reporter,
                reason=Report.Reason.SPAM,
            ).exists()
        )

    def test_report_page_loads(self):
        reporter = User.objects.create_user(
            username="reporter",
            password="test-pass-123",
        )
        self.client.force_login(reporter)
        response = self.client.get(reverse("report_post", args=[self.post.slug]))
        detail_response = self.client.get(self.post.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Report")
        self.assertContains(
            detail_response,
            reverse("report_post", args=[self.post.slug]),
        )

    def test_post_author_cannot_report_own_post(self):
        self.client.force_login(self.user)
        report_url = reverse("report_post", args=[self.post.slug])

        detail_response = self.client.get(self.post.get_absolute_url())
        get_response = self.client.get(report_url)
        post_response = self.client.post(
            report_url,
            {
                "reason": Report.Reason.SPAM,
                "detail": "An invalid self-report.",
            },
        )

        self.assertNotContains(detail_response, f'href="{report_url}"')
        self.assertEqual(get_response.status_code, 403)
        self.assertEqual(post_response.status_code, 403)
        self.assertFalse(Report.objects.filter(post=self.post).exists())

    def test_toggle_save_rejects_external_next_redirect(self):
        self.client.login(username="analyst", password="test-pass-123")
        response = self.client.post(
            reverse("toggle_save", args=[self.post.slug]),
            {"next": "https://evil.example/phishing"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], self.post.get_absolute_url())
        self.assertTrue(SavedPost.objects.filter(user=self.user, post=self.post).exists())

    def test_toggle_save_allows_internal_next_redirect(self):
        self.client.login(username="analyst", password="test-pass-123")
        response = self.client.post(
            reverse("toggle_save", args=[self.post.slug]),
            {"next": reverse("saved_posts")},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("saved_posts"))

    def test_visible_comment_count_ignores_deleted_comments(self):
        Comment.objects.create(
            post=self.post,
            author=self.user,
            content="This visible comment should be counted.",
        )
        Comment.objects.create(
            post=self.post,
            author=self.user,
            content="This deleted comment should not be counted.",
            deleted=True,
        )

        self.assertEqual(self.post.visible_comment_count, 1)

    def test_post_detail_preserves_deleted_comment_placeholder(self):
        deleted_comment = Comment.objects.create(
            post=self.post,
            author=self.user,
            content="This deleted comment body should not render.",
            deleted=True,
            removed_reason=RemovalReason.SPAM,
        )

        response = self.client.get(self.post.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "[removed: Spam]")
        self.assertNotContains(response, deleted_comment.content)

    def test_migrations_restore_english_canonical_name_for_technology(self):
        technology = Category.objects.get(slug="technology")
        self.assertEqual(technology.name, "Technology")
        self.assertTrue(Category.objects.filter(parent=technology, slug="cybersecurity").exists())

    def test_migrations_restore_music_as_its_own_forum(self):
        music = Category.objects.get(slug="music")
        self.assertEqual(music.name, "Music")
        self.assertTrue(music.is_active)
        self.assertEqual(music.sort_order, 7)
        self.assertEqual(
            list(
                music.children.filter(is_active=True)
                .order_by("sort_order")
                .values_list("slug", flat=True)
            ),
            [
                "music-news",
                "artists-and-releases",
                "genres-and-scenes",
                "live-music",
                "production-and-technology",
                "music-history-and-preservation",
            ],
        )

    def test_migrations_restore_english_canonical_name_for_politics(self):
        politics = Category.objects.get(slug="politics")
        self.assertEqual(politics.name, "Politics")
        self.assertEqual(
            list(
                politics.children.filter(is_active=True)
                .order_by("sort_order")
                .values_list("slug", flat=True)
            ),
            [
                "global-politics",
                "europe--eu",
                "united-states",
                "asia-pacific",
                "middle-east-and-africa",
                "elections-and-parties",
                "law-and-regulation",
                "political-theory-and-ideologies",
            ],
        )

    def test_migrations_add_gaming_forum(self):
        gaming = Category.objects.get(slug="gaming")
        self.assertEqual(gaming.name, "Gaming")
        self.assertEqual(gaming.sort_order, 2)
        self.assertEqual(
            list(
                gaming.children.filter(is_active=True)
                .order_by("sort_order")
                .values_list("slug", flat=True)
            ),
            [
                "gaming-news",
                "minecraft",
                "roblox",
                "esports",
                "competitive-games",
                "game-development",
                "mods-and-modding",
                "servers-and-communities",
                "exploits-and-anti-cheat",
                "speedrunning",
                "strategy-and-guides",
                "hardware-and-performance",
                "pc-gaming",
                "console-gaming",
                "mobile-gaming",
                "indie-games",
                "streaming-and-creators",
                "retro-gaming",
                "vr-and-ar-gaming",
                "game-preservation",
            ],
        )
        self.assertTrue(gaming.children.get(slug="exploits-and-anti-cheat").is_active)

    def test_active_navigation_restores_politics_and_retires_anime(self):
        expected_categories = {
            "politics": 1,
            "gaming": 2,
            "movies-and-tv": 3,
            "internet": 4,
            "technology": 6,
            "music": 7,
            "18-plus": 8,
        }

        for slug, sort_order in expected_categories.items():
            category = Category.objects.get(slug=slug)
            self.assertTrue(category.is_active)
            self.assertEqual(category.sort_order, sort_order)

        for slug in ("anime", "business", "artificial-intelligence", "horror"):
            category = Category.objects.get(slug=slug)
            self.assertFalse(category.is_active)
            self.assertFalse(category.children.filter(is_active=True).exists())

        response = self.client.get(reverse("home"))
        navigation_categories = list(response.context["primary_categories"])
        navigation_names = [
            str(category.localized_name) for category in navigation_categories
        ]
        navigation_slugs = [category.slug for category in navigation_categories]
        self.assertEqual(
            navigation_names,
            sorted(navigation_names, key=str.casefold),
        )
        self.assertEqual(
            [slug for slug in navigation_slugs if slug in expected_categories],
            [
                "18-plus",
                "gaming",
                "internet",
                "movies-and-tv",
                "music",
                "politics",
                "technology",
            ],
        )
        self.assertTrue(set(expected_categories).issubset(set(navigation_slugs)))
        self.assertNotIn("business", navigation_slugs)
        self.assertNotIn("artificial-intelligence", navigation_slugs)

    def test_new_post_and_archive_filters_exclude_retired_categories(self):
        post_forum_slugs = set(
            PostForm().fields["category"].queryset.values_list("slug", flat=True)
        )
        archive_forum_slugs = set(
            ArchiveFilterForm().fields["category"].queryset.values_list(
                "slug",
                flat=True,
            )
        )

        for active_slug in (
            "politics",
            "gaming",
            "movies-and-tv",
            "internet",
            "technology",
            "music",
            "18-plus",
        ):
            self.assertIn(active_slug, post_forum_slugs)
            self.assertIn(active_slug, archive_forum_slugs)
        for retired_slug in ("anime", "business", "artificial-intelligence", "horror"):
            self.assertNotIn(retired_slug, post_forum_slugs)
            self.assertNotIn(retired_slug, archive_forum_slugs)

    def test_edit_form_keeps_a_retired_category_for_an_existing_post(self):
        business = Category.objects.get(slug="business")
        archived_post = Post.objects.create(
            title="A surviving business archive thread",
            content="This older discussion remains editable without losing its historical forum.",
            author=self.user,
            category=business,
        )

        edit_forum_slugs = set(
            PostForm(instance=archived_post)
            .fields["category"]
            .queryset.values_list("slug", flat=True)
        )

        self.assertIn("business", edit_forum_slugs)

    def test_retired_forum_remains_readable_as_an_archive_trace(self):
        business = Category.objects.get(slug="business")

        response = self.client.get(business.get_absolute_url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Archived forum")
        self.assertContains(response, "existing discussions remain available")
        self.assertNotContains(response, ">New blog</span>")


class LocalizationIntegrityTests(TestCase):
    def test_german_locale_has_no_mojibake_or_replacement_markers(self):
        locale_file = Path(__file__).resolve().parents[2] / "locale" / "de" / "LC_MESSAGES" / "django.po"
        content = locale_file.read_text(encoding="utf-8")

        self.assertNotRegex(content, r"[ÃÂ�]")
        self.assertNotRegex(content, r"\?[A-Za-zÄÖÜäöüß]|[A-Za-zÄÖÜäöüß]\?[A-Za-zÄÖÜäöüß]")


class SafetyFoundationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="safetyuser", password="test-pass-123")
        self.category = Category.objects.create(name="Politics", description="Global political discussion.")

    def test_public_pages_do_not_require_age_confirmation(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/age/").status_code, 404)

    def test_nsfw_posts_are_hidden_until_user_opts_in(self):
        nsfw_post = Post.objects.create(
            title="A marked adult discussion",
            content="This is a serious adult discussion with enough context to survive in the archive.",
            author=self.user,
            category=self.category,
            is_nsfw=True,
            nsfw_reason="Adult discussion",
        )
        response = self.client.get(reverse("home"))
        self.assertNotContains(response, nsfw_post.title)

        self.client.login(username="safetyuser", password="test-pass-123")
        signed_in_response = self.client.get(reverse("home"))
        self.assertNotContains(signed_in_response, nsfw_post.title)
        self.assertNotContains(
            signed_in_response,
            "NSFW posts are hidden. You can change this in Safety settings.",
        )

        safety_status = self.user.safety_status
        safety_status.show_nsfw = True
        safety_status.save(update_fields=["show_nsfw", "updated_at"])

        opted_in_response = self.client.get(reverse("home"))
        self.assertContains(opted_in_response, nsfw_post.title)
        self.assertContains(opted_in_response, "NSFW")

    def test_spam_filter_blocks_repetitive_posts(self):
        self.client.login(username="safetyuser", password="test-pass-123")
        response = self.client.post(
            reverse("create_post"),
            {
                "title": "Spam test",
                "post_type": Post.PostType.DISCUSSION,
                "category": self.category.pk,
                "content": "crypto " * 40,
                "tags_text": "politics",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This repeats the same text too often.")
        self.assertFalse(Post.objects.filter(title="Spam test").exists())

    def test_banned_user_is_blocked_from_site(self):
        safety_status = self.user.safety_status
        safety_status.is_banned = True
        safety_status.ban_reason = SafetyStatus.BanReason.SPAM
        safety_status.save(update_fields=["is_banned", "ban_reason", "updated_at"])
        self.client.login(username="safetyuser", password="test-pass-123")

        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "This account is banned", status_code=403)
        self.assertContains(response, "Spam", status_code=403)

    def test_staff_can_update_user_ban_status(self):
        staff_user = User.objects.create_user(username="staff", password="test-pass-123", is_staff=True)
        self.client.login(username="staff", password="test-pass-123")

        response = self.client.post(
            reverse("moderate_user", args=[self.user.username]),
            {
                "is_banned": "on",
                "ban_reason": SafetyStatus.BanReason.PLATFORM_RISK,
                "ban_note": "Repeated platform-risk behavior.",
                "banned_until": "",
            },
        )

        self.assertRedirects(response, reverse("moderate_user", args=[self.user.username]))
        self.user.safety_status.refresh_from_db()
        self.assertTrue(self.user.safety_status.is_banned)
        self.assertEqual(self.user.safety_status.banned_by, staff_user)
