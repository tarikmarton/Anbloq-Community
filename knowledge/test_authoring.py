from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from accounts.models import Profile

from .content import article_document, clean_article_html
from .models import Page, PageRevision
from .sitemaps import PageSitemap


class ArticleContentTests(SimpleTestCase):
    def test_allowlist_strips_executable_html_and_unsafe_urls(self):
        dirty = '<script>alert(1)</script><iframe src="https://evil.test"></iframe><svg onload="x()"></svg><p style="color:red" onclick="x()">Text</p><img src="javascript:x()" onerror="x()"><a href="data:text/html,x">unsafe</a>'
        clean = clean_article_html(dirty)
        for forbidden in [
            "script",
            "iframe",
            "svg",
            "onclick",
            "onerror",
            "style=",
            "javascript:",
            "data:",
        ]:
            self.assertNotIn(forbidden, clean)
        self.assertIn("Text", clean)

    def test_formats_tables_and_image_alt_survive(self):
        clean = clean_article_html(
            '<h2>Heading</h2><p><strong>Bold</strong><mark>Highlight</mark><sup>2</sup></p><table><tr><th>Year</th><td colspan="2">2026</td></tr></table><img src="https://example.test/a.png" alt="A map">'
        )
        for expected in [
            "<h2>",
            "<strong>",
            "<mark>",
            "<table>",
            'colspan="2"',
            'alt="A map"',
            'referrerpolicy="no-referrer"',
        ]:
            self.assertIn(expected, clean)

    def test_heading_ids_and_citations_are_server_generated(self):
        document = article_document(
            '<h2 id="content">Origins &amp; context</h2><p>Claim<cite data-source-url="https://example.test/source" data-source-title="A &amp; B">[1]</cite></p>'
        )
        self.assertEqual(document["headings"][0]["id"], "chapter-1")
        self.assertEqual(document["headings"][0]["heading"], "Origins & context")
        self.assertEqual(document["references"][0]["title"], "A & B")
        self.assertIn('href="#source-1"', document["html"])
        self.assertNotIn('id="content"', document["html"])

    def test_invalid_citation_and_tracking_attributes_cannot_be_rendered(self):
        document = article_document(
            '<p>Text<cite data-source-url="javascript:x()" data-source-title="bad">X</cite></p><a href="https://good.test" target="_opener">link</a>'
        )
        self.assertFalse(document["references"])
        self.assertNotIn("javascript", document["html"])
        self.assertNotIn("target=", document["html"])
        self.assertIn("noopener", document["html"])


@override_settings(
    ANBLOQ_REQUIRE_EMAIL_VERIFICATION=False,
    ANBLOQ_DATABASE_RATE_LIMITS=False,
    ANBLOQ_RATE_LIMITS={"knowledge_write": (0, 60), "moderation_write": (0, 60)},
)
class ArticleWorkflowTests(TestCase):
    def setUp(self):
        cache.clear()
        self.author = User.objects.create_user(
            username="writer", password="test-pass-123"
        )
        self.other = User.objects.create_user(
            username="reader", password="test-pass-123"
        )
        self.moderator = User.objects.create_user(
            username="moderator", password="test-pass-123"
        )
        self.moderator.profile.role = Profile.Role.MODERATOR
        self.moderator.profile.save(update_fields=["role"])
        self.client.force_login(self.author)

    def data(self, **overrides):
        data = {
            "title": "History of persistent communities",
            "topic": "Internet",
            "summary": "A sourced history of long-running communities.",
            "language": "en",
            "content_html": "<h2>Origins</h2><p>"
            + "Durable discussion preserves the history of a community. " * 4
            + "</p>",
            "edit_summary": "Initial article",
            "revision_token": "",
            "action": "save",
        }
        data.update(overrides)
        return data

    def create(self, submit=False):
        response = self.client.post(
            reverse("create_article"), self.data(action="submit" if submit else "save")
        )
        self.assertEqual(response.status_code, 302)
        return PageRevision.objects.latest("pk")

    def approve(self, revision):
        self.client.force_login(self.moderator)
        response = self.client.post(
            reverse("review_article", args=[revision.pk]),
            {"decision": "approve", "note": "Sources checked."},
        )
        self.assertRedirects(response, reverse("review_articles"))
        revision.refresh_from_db()
        return revision

    def test_guest_cannot_create_and_editor_is_discoverable(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("create_article")).status_code, 302)
        self.assertEqual(
            self.client.post(reverse("create_article"), self.data()).status_code, 302
        )
        response = self.client.get(reverse("knowledge"))
        self.assertContains(response, reverse("create_article"))
        self.assertFalse(PageRevision.objects.exists())

    def test_draft_is_private_on_every_public_surface(self):
        revision = self.create()
        page = revision.page
        self.assertFalse(page.published)
        for user in [None, self.other]:
            self.client.logout() if user is None else self.client.force_login(user)
            for url in [
                page.get_absolute_url(),
                reverse("article_history", args=[page.slug]),
            ]:
                self.assertEqual(self.client.get(url).status_code, 404)
            for url in [
                reverse("knowledge"),
                reverse("pages"),
                reverse("knowledge") + "?q=persistent",
            ]:
                self.assertNotContains(self.client.get(url), revision.title)
        self.assertNotIn(page, PageSitemap().items())
        self.assertFalse(Page.objects.public().filter(pk=page.pk).exists())

    def test_save_untitled_draft_returns_to_editor_and_lists_it(self):
        response = self.client.post(
            reverse("create_article"),
            self.data(title="", summary="", content_html="<p>First notes.</p>"),
        )
        revision = PageRevision.objects.get()
        edit_url = reverse("edit_article", args=[revision.page_id])
        self.assertRedirects(response, edit_url)
        self.assertEqual(revision.status, PageRevision.Status.DRAFT)
        self.assertEqual(revision.title, "")
        self.assertFalse(revision.page.published)
        editor = self.client.get(edit_url)
        self.assertContains(editor, "First notes.")
        self.assertContains(editor, 'form="article-editor-form" name="action" value="save" formnovalidate')
        self.assertContains(editor, "Draft saved.")
        dashboard = self.client.get(reverse("my_articles"))
        self.assertContains(dashboard, ">Draft</a>")
        self.assertContains(dashboard, edit_url)

    def test_untitled_draft_requires_title_before_submission(self):
        self.client.post(reverse("create_article"), self.data(title=""))
        revision = PageRevision.objects.get()
        edit_url = reverse("edit_article", args=[revision.page_id])
        response = self.client.post(
            edit_url, self.data(title="", action="submit", revision_token=revision.token)
        )
        self.assertIn("title", response.context["form"].errors)
        revision.refresh_from_db()
        self.assertEqual(revision.status, PageRevision.Status.DRAFT)

        response = self.client.post(
            edit_url, self.data(action="submit", revision_token=revision.token)
        )
        self.assertRedirects(response, reverse("article_revision", args=[revision.pk]))
        revision = self.approve(revision)
        self.assertEqual(revision.page.slug, "history-of-persistent-communities")

    def test_other_member_cannot_read_change_or_withdraw_draft(self):
        revision = self.create()
        self.client.force_login(self.other)
        self.assertEqual(
            self.client.get(
                reverse("article_revision", args=[revision.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                reverse("edit_article", args=[revision.page_id])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                reverse("edit_article", args=[revision.page_id]),
                self.data(revision_token=revision.token),
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                reverse("withdraw_article", args=[revision.page_id])
            ).status_code,
            404,
        )

    def test_autosave_returns_edit_url_and_detects_stale_tabs(self):
        response = self.client.post(
            reverse("create_article"), self.data(title=""), HTTP_ACCEPT="application/json"
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("revision_token", data)
        old_token = data["revision_token"]
        response = self.client.post(
            data["edit_url"],
            self.data(title="Saved correction", revision_token=old_token),
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.json()["revision_token"], old_token)
        conflict = self.client.post(
            data["edit_url"],
            self.data(title="Stale overwrite", revision_token=old_token),
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(PageRevision.objects.get().title, "Saved correction")
        self.assertEqual(PageRevision.objects.count(), 1)

    def test_submission_cannot_set_approval_and_is_frozen(self):
        response = self.client.post(
            reverse("create_article"),
            self.data(
                action="submit",
                published="true",
                status="approved",
                reviewer=self.author.pk,
            ),
        )
        revision = PageRevision.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(revision.status, PageRevision.Status.PENDING)
        self.assertIsNone(revision.reviewer)
        self.assertFalse(revision.page.published)
        response = self.client.post(
            reverse("edit_article", args=[revision.page_id]),
            self.data(revision_token=revision.token),
        )
        self.assertEqual(response.status_code, 409)
        revision.refresh_from_db()
        self.assertEqual(revision.title, self.data()["title"])

    def test_submission_requires_summary_and_substantive_body(self):
        response = self.client.post(
            reverse("create_article"),
            self.data(action="submit", summary="", content_html="<p>Short</p>"),
        )
        self.assertContains(response, "Add a summary")
        self.assertContains(response, "at least 80")
        self.assertFalse(PageRevision.objects.exists())

    def test_only_moderators_can_review_and_no_self_approval(self):
        revision = self.create(submit=True)
        for user in [self.author, self.other]:
            self.client.force_login(user)
            self.assertEqual(
                self.client.get(reverse("review_articles")).status_code, 403
            )
            self.assertEqual(
                self.client.post(
                    reverse("review_article", args=[revision.pk]),
                    {"decision": "approve"},
                ).status_code,
                403,
            )
        self.author.profile.role = Profile.Role.MODERATOR
        self.author.profile.save(update_fields=["role"])
        self.client.force_login(self.author)
        self.assertEqual(
            self.client.post(
                reverse("review_article", args=[revision.pk]), {"decision": "approve"}
            ).status_code,
            403,
        )
        self.assertFalse(Page.objects.public().filter(author=self.author).exists())

    def test_approval_publishes_exact_reviewed_snapshot(self):
        revision = self.approve(self.create(submit=True))
        page = Page.objects.get(pk=revision.page_id)
        self.assertEqual(page.published_revision_id, revision.pk)
        self.assertEqual(page.title, revision.title)
        self.assertEqual(page.content_html, revision.content_html)
        self.client.logout()
        self.assertContains(self.client.get(page.get_absolute_url()), "Origins")
        self.assertContains(self.client.get(reverse("knowledge")), revision.title)
        self.assertIn(page, PageSitemap().items())

    def test_published_article_stays_unchanged_until_next_approval(self):
        revision = self.approve(self.create(submit=True))
        original = revision.content_html
        self.client.force_login(self.author)
        response = self.client.post(
            reverse("edit_article", args=[revision.page_id]),
            self.data(
                revision_token=revision.token,
                action="submit",
                title="Updated title awaiting review",
                content_html="<p>Unreviewed private text. "
                + "New material. " * 20
                + "</p>",
            ),
        )
        self.assertEqual(response.status_code, 302)
        new_revision = PageRevision.objects.latest("pk")
        self.assertEqual(new_revision.number, 2)
        page = Page.objects.get(pk=revision.page_id)
        self.assertEqual(page.content_html, original)
        self.assertEqual(page.published_revision_id, revision.pk)
        self.client.logout()
        self.assertNotContains(
            self.client.get(page.get_absolute_url()), "Unreviewed private text"
        )
        self.assertNotContains(
            self.client.get(reverse("article_history", args=[page.slug])),
            "Updated title awaiting review",
        )
        self.assertEqual(
            self.client.get(
                reverse("article_history", args=[page.slug]) + "?revision=2"
            ).status_code,
            404,
        )
        self.approve(new_revision)
        self.assertEqual(
            Page.objects.get(pk=page.pk).title, "Updated title awaiting review"
        )
        self.client.logout()
        self.assertContains(
            self.client.get(
                reverse("article_history", args=[page.slug]) + "?revision=1"
            ),
            "Origins",
        )

    def test_return_requires_note_and_resubmission_keeps_old_revision(self):
        revision = self.create(submit=True)
        self.client.force_login(self.moderator)
        url = reverse("review_article", args=[revision.pk])
        self.assertContains(
            self.client.post(url, {"decision": "return", "note": ""}),
            "Explain what needs",
        )
        self.client.post(url, {"decision": "return", "note": "Add a primary source."})
        revision.refresh_from_db()
        self.assertEqual(revision.status, PageRevision.Status.CHANGES_REQUESTED)
        self.client.force_login(self.author)
        self.assertContains(
            self.client.get(reverse("edit_article", args=[revision.page_id])),
            "Add a primary source.",
        )
        self.client.post(
            reverse("edit_article", args=[revision.page_id]),
            self.data(revision_token=revision.token, action="submit"),
        )
        self.assertEqual(PageRevision.objects.count(), 2)
        revision.refresh_from_db()
        self.assertEqual(revision.review_note, "Add a primary source.")

    def test_withdrawal_blocks_stale_moderator_approval(self):
        revision = self.create(submit=True)
        self.client.post(reverse("withdraw_article", args=[revision.page_id]))
        self.client.force_login(self.moderator)
        response = self.client.post(
            reverse("review_article", args=[revision.pk]), {"decision": "approve"}
        )
        self.assertEqual(response.status_code, 409)
        self.assertFalse(Page.objects.get(pk=revision.page_id).published)

    def test_get_does_not_create_submit_or_approve(self):
        self.client.get(reverse("create_article"))
        self.assertFalse(Page.objects.filter(author=self.author).exists())
        revision = self.create(submit=True)
        self.assertEqual(
            self.client.get(
                reverse("withdraw_article", args=[revision.page_id])
            ).status_code,
            405,
        )
        self.client.force_login(self.moderator)
        self.client.get(reverse("review_article", args=[revision.pk]))
        revision.refresh_from_db()
        self.assertEqual(revision.status, PageRevision.Status.PENDING)

    def test_preview_is_sanitized_private_and_not_indexed(self):
        response = self.client.post(
            reverse("preview_article"),
            self.data(
                content_html='<p onclick="evil()">Preview</p><script>bad()</script>'
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Preview", response.json()["html"])
        self.assertNotIn("onclick", response.json()["html"])
        self.assertNotIn("script", response.json()["html"])
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn("noindex", response["X-Robots-Tag"])

    def test_editor_supports_fallback_and_private_pages_are_uncacheable(self):
        response = self.client.get(reverse("create_article"))
        for expected in [
            "data-article-source",
            "article-editor.js",
            "HTML source",
            "Cite source",
            "Submit for review",
        ]:
            self.assertContains(response, expected)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn("noindex", response["X-Robots-Tag"])

    def test_csrf_is_required_for_authoring_and_review(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.author)
        self.assertEqual(
            client.post(reverse("create_article"), self.data()).status_code, 403
        )
        revision = self.create(submit=True)
        client.force_login(self.moderator)
        self.assertEqual(
            client.post(
                reverse("review_article", args=[revision.pk]), {"decision": "approve"}
            ).status_code,
            403,
        )

    def test_unverified_account_cannot_save_or_submit(self):
        with override_settings(ANBLOQ_REQUIRE_EMAIL_VERIFICATION=True):
            response = self.client.post(reverse("create_article"), self.data())
            self.assertRedirects(response, reverse("verify_email_notice"))
            self.assertFalse(PageRevision.objects.exists())

    def test_sanitizer_is_applied_on_storage_not_only_render(self):
        self.client.post(
            reverse("create_article"),
            self.data(
                content_html='<p onmouseover="x()">Text</p><img src="javascript:evil()">'
            ),
        )
        revision = PageRevision.objects.get()
        self.assertNotIn("onmouseover", revision.content_html)
        self.assertNotIn("javascript", revision.content_html)

    def test_public_flag_alone_cannot_expose_an_unapproved_article(self):
        revision = self.create()
        Page.objects.filter(pk=revision.page_id).update(published=True)
        self.assertFalse(Page.objects.public().filter(pk=revision.page_id).exists())
        self.client.logout()
        self.assertEqual(
            self.client.get(revision.page.get_absolute_url()).status_code, 404
        )

    def test_community_language_filter_and_local_search(self):
        revision = self.approve(self.create(submit=True))
        self.client.logout()
        self.assertContains(
            self.client.get(reverse("knowledge") + "?lang=en&q=persistent"),
            revision.title,
        )
        self.assertNotContains(
            self.client.get(reverse("knowledge") + "?lang=de"), revision.title
        )

    def test_review_comparison_includes_changed_sources_and_metadata(self):
        revision = self.approve(self.create(submit=True))
        self.client.force_login(self.author)
        self.client.post(
            reverse("edit_article", args=[revision.page_id]),
            self.data(
                revision_token=revision.token,
                action="submit",
                title="A corrected history",
                content_html=self.data()["content_html"]
                + '<p><cite data-source-url="https://example.test/new-source" data-source-title="Primary source">[1]</cite></p>',
            ),
        )
        submitted = PageRevision.objects.latest("pk")
        self.client.force_login(self.moderator)
        response = self.client.get(reverse("review_article", args=[submitted.pk]))
        self.assertIn("https://example.test/new-source", response.context["changes"])
        self.assertIn("A corrected history", response.context["changes"])

    def test_malformed_history_revision_is_not_a_server_error(self):
        revision = self.approve(self.create(submit=True))
        self.client.logout()
        for value in ["bad", "-1", "\u00b2", ""]:
            self.assertEqual(
                self.client.get(
                    reverse("article_history", args=[revision.page.slug]),
                    {"revision": value},
                ).status_code,
                404,
            )
