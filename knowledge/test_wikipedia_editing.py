from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import Profile

from .content import page_content_html
from .models import Page, PageRevision
from .views import _apply_wikipedia_article
from .workflow import edit_token


@override_settings(
    ANBLOQ_REQUIRE_EMAIL_VERIFICATION=False,
    ANBLOQ_DATABASE_RATE_LIMITS=False,
    ANBLOQ_RATE_LIMITS={"knowledge_write": (0, 60), "moderation_write": (0, 60)},
)
class WikipediaEditingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.writer = User.objects.create_user(username="wikiwriter")
        cls.other = User.objects.create_user(username="otherwriter")
        cls.moderator = User.objects.create_user(username="wikireviewer")
        cls.moderator.profile.role = Profile.Role.MODERATOR
        cls.moderator.profile.save(update_fields=["role"])

    def setUp(self):
        cache.clear()
        self.page = Page.objects.create(
            title="A persistent community",
            topic="Internet",
            summary="Original imported summary.",
            wikipedia_title="A persistent community",
            wikipedia_language="en",
            wikipedia_import_version=0,
            source_url="https://en.wikipedia.org/wiki/A_persistent_community",
            sections=[
                {
                    "heading": "History & origins",
                    "body": "Original imported chapter. " * 10,
                },
                {"heading": "References", "body": "Original primary source records."},
            ],
            published=True,
        )
        self.client.force_login(self.writer)

    def submit(
        self,
        user=None,
        *,
        action="submit",
        title="Locally revised community history",
        token=None,
    ):
        user = user or self.writer
        self.client.force_login(user)
        latest = self.page.revisions.filter(author=user).first()
        response = self.client.post(
            reverse("edit_article", args=[self.page.pk]),
            {
                "title": title,
                "summary": "An Anbloq community contribution awaiting review.",
                "topic": "Internet",
                "language": "en",
                "edit_summary": "Added historical context.",
                "content_html": "<h2>Local additions</h2><p>"
                + "Documented community history. " * 10
                + "</p>",
                "revision_token": token or edit_token(self.page, latest),
                "action": action,
            },
            HTTP_ACCEPT="application/json" if action == "save" else "text/html",
        )
        return response, self.page.revisions.filter(author=user).first()

    def approve(self, revision):
        self.client.force_login(self.moderator)
        return self.client.post(
            reverse("review_article", args=[revision.pk]), {"decision": "approve"}
        )

    def test_edit_link_and_source_are_visible_and_guest_is_sent_to_login(self):
        self.client.logout()
        response = self.client.get(self.page.get_absolute_url())
        self.assertContains(response, reverse("edit_article", args=[self.page.pk]))
        self.assertContains(response, self.page.source_url)
        self.assertEqual(
            self.client.get(reverse("edit_article", args=[self.page.pk])).status_code,
            302,
        )

    def test_editor_prefills_imported_sections_and_language_without_writes(self):
        response = self.client.get(
            reverse("edit_article", args=[self.page.pk]) + "?lang=de"
        )
        form = response.context["form"]
        self.assertEqual(form.initial["title"], self.page.title)
        self.assertEqual(form.initial["language"], "en")
        self.assertIn("History &amp; origins", form.initial["content_html"])
        self.assertIn("Original primary source records.", form.initial["content_html"])
        self.assertTrue(form.fields["language"].disabled)
        self.assertFalse(self.page.revisions.exists())
        self.assertContains(response, self.page.source_url)

    def test_imported_plain_text_is_escaped_when_converted(self):
        self.page.sections = [
            {
                "heading": "<script>heading</script>",
                "body": '<img src="x" onerror="evil()">\nSecond line.',
            }
        ]
        html = page_content_html(self.page)
        self.assertNotIn("<script>", html)
        self.assertNotIn("<img", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("<br>", html)

    def test_saving_records_original_but_does_not_claim_or_publish_changes(self):
        timestamp = self.page.updated_at
        response, revision = self.submit(action="save")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(revision.status, PageRevision.Status.DRAFT)
        self.assertEqual(revision.number, 2)
        original = self.page.revisions.get(status=PageRevision.Status.IMPORTED)
        self.assertIsNone(original.author_id)
        self.assertEqual(original.summary, "Original imported summary.")
        self.assertIn("Original primary source records.", original.content_html)
        self.page.refresh_from_db()
        self.assertIsNone(self.page.author_id)
        self.assertIsNone(self.page.published_revision_id)
        self.assertEqual(self.page.updated_at, timestamp)
        self.assertEqual(self.page.title, "A persistent community")
        self.client.logout()
        self.assertNotContains(
            self.client.get(self.page.get_absolute_url()), "Local additions"
        )

    def test_parallel_contributors_have_independent_private_drafts(self):
        first_response, first = self.submit(action="save", title="Private proposal A")
        second_response, second = self.submit(
            self.other, action="save", title="Private proposal B"
        )
        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 200)
        self.assertNotEqual(first.pk, second.pk)
        self.assertNotEqual(first.number, second.number)
        self.assertEqual(
            self.client.get(reverse("article_revision", args=[first.pk])).status_code,
            403,
        )
        dashboard = self.client.get(reverse("my_articles"))
        self.assertContains(dashboard, "Private proposal B")
        self.assertNotContains(dashboard, "Private proposal A")
        self.assertEqual(
            self.client.post(
                reverse("withdraw_article", args=[self.page.pk])
            ).status_code,
            302,
        )
        first.refresh_from_db()
        self.assertEqual(first.status, PageRevision.Status.DRAFT)

    def test_only_contributor_can_read_or_withdraw_pending_proposal(self):
        response, revision = self.submit()
        self.assertEqual(response.status_code, 302)
        self.client.force_login(self.other)
        self.assertEqual(
            self.client.get(
                reverse("article_revision", args=[revision.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("withdraw_article", args=[self.page.pk])
            ).status_code,
            404,
        )
        self.client.force_login(self.writer)
        self.assertEqual(
            self.client.post(
                reverse("withdraw_article", args=[self.page.pk])
            ).status_code,
            302,
        )
        revision.refresh_from_db()
        self.assertEqual(revision.status, PageRevision.Status.WITHDRAWN)

    def test_approval_keeps_source_identity_and_public_original_history(self):
        _, revision = self.submit()
        self.assertEqual(self.approve(revision).status_code, 302)
        self.page.refresh_from_db()
        self.assertEqual(self.page.published_revision_id, revision.pk)
        self.assertEqual(self.page.wikipedia_title, "A persistent community")
        self.assertEqual(
            self.page.source_url, "https://en.wikipedia.org/wiki/A_persistent_community"
        )
        self.assertIsNone(self.page.author_id)
        self.client.logout()
        response = self.client.get(self.page.get_absolute_url())
        self.assertContains(response, "Local additions")
        self.assertContains(response, self.page.source_url)
        self.assertContains(response, "Edited on Anbloq")
        self.assertContains(response, "CC BY-SA")
        self.assertContains(response, "wikiwriter")
        self.assertNotContains(response, 'name="robots" content="noindex, follow"')
        original = self.client.get(
            reverse("article_history", args=[self.page.slug]) + "?revision=1"
        )
        self.assertContains(original, "Original Wikipedia import")
        self.assertContains(original, "Original imported summary.")
        self.assertContains(original, "Original primary source records.")
        self.assertNotContains(original, "Local additions")

    def test_stale_proposal_cannot_overwrite_newly_approved_work(self):
        _, first = self.submit(title="First approved revision")
        _, second = self.submit(self.other, title="Outdated second proposal")
        self.assertEqual(self.approve(first).status_code, 302)
        response = self.approve(second)
        self.assertEqual(response.status_code, 409)
        self.assertContains(response, "published article changed", status_code=409)
        self.page.refresh_from_db()
        self.assertEqual(self.page.title, "First approved revision")
        second.refresh_from_db()
        self.assertEqual(second.status, PageRevision.Status.PENDING)
        response = self.client.post(
            reverse("review_article", args=[second.pk]),
            {
                "decision": "return",
                "note": "Merge the newly approved material before resubmitting.",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.page.refresh_from_db()
        _, updated = self.submit(self.other, title="Updated proposal after review")
        self.assertEqual(self.approve(updated).status_code, 302)

    def test_stale_first_save_is_rejected_if_public_page_changed(self):
        original_token = edit_token(self.page, None)
        self.page.title = "Updated import"
        self.page.save()
        response, _ = self.submit(action="save", token=original_token)
        self.assertEqual(response.status_code, 409)
        self.assertFalse(self.page.revisions.exists())

    def test_editor_resumes_own_draft_without_loading_other_proposals(self):
        _, own = self.submit(action="save", title="Own saved draft")
        self.submit(self.other, action="save", title="Someone else's private draft")
        self.client.force_login(self.writer)
        response = self.client.get(reverse("edit_article", args=[self.page.pk]))
        self.assertEqual(response.context["form"].initial["title"], "Own saved draft")
        self.assertEqual(response.context["form"].initial["revision_token"], own.token)
        self.assertNotContains(response, "Someone else's private draft")

    def test_private_and_hidden_pages_cannot_be_opened_for_community_editing(self):
        self.page.published = False
        self.page.save()
        self.assertEqual(
            self.client.get(reverse("edit_article", args=[self.page.pk])).status_code,
            404,
        )
        private = Page.objects.create(
            title="Private article", author=self.other, published=False
        )
        self.assertEqual(
            self.client.get(reverse("edit_article", args=[private.pk])).status_code, 404
        )

    def test_import_refresh_cannot_overwrite_local_work_or_unhide_page(self):
        self.submit(action="save")
        self.page.published = False
        self.page.save()
        self.client.force_login(self.writer)
        with patch("knowledge.views.fetch_wikipedia_summary") as fetch:
            response = self.client.post(
                reverse("knowledge_article"), {"title": self.page.wikipedia_title}
            )
        self.assertEqual(response.status_code, 302)
        fetch.assert_not_called()
        result = _apply_wikipedia_article(self.page, {"title": "Unwanted refresh"})
        self.assertFalse(result.published)
        self.page.refresh_from_db()
        self.assertEqual(self.page.title, "A persistent community")

    def test_imported_language_is_not_changed_by_tampered_post(self):
        self.client.post(
            reverse("edit_article", args=[self.page.pk]),
            {
                "title": self.page.title,
                "summary": self.page.summary,
                "topic": "Internet",
                "content_html": page_content_html(self.page),
                "language": "de",
                "revision_token": edit_token(self.page, None),
                "action": "save",
            },
        )
        self.assertEqual(self.page.revisions.get(author=self.writer).language, "en")
