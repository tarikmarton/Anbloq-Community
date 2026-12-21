from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from knowledge.models import Page
from knowledge.views import IMPORT_RATE_LIMIT
from knowledge.wikipedia import IMPORT_VERSION


def wikipedia_payload(title="European Union", language="en"):
    wiki_path = title.replace(" ", "_")
    return {
        "title": title,
        "summary": "Political and economic union.",
        "extract": "The European Union is a political and economic union.",
        "sections": [
            {"heading": "Introduction", "body": "The European Union is a political and economic union."}
        ],
        "source_url": f"https://{language}.wikipedia.org/wiki/{wiki_path}",
        "image_url": "",
        "image_width": None,
        "image_height": None,
        "language": language,
        "import_version": IMPORT_VERSION,
    }


class WikipediaImportSecurityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(username="importer", password="test-pass-123")

    def test_anonymous_get_redirects_existing_page_without_fetch(self):
        page = Page.objects.create(
            title="European Union",
            wikipedia_title="European Union",
            wikipedia_language="en",
            wikipedia_import_version=IMPORT_VERSION,
            published=True,
        )

        with patch("knowledge.views.fetch_wikipedia_summary") as fetch_summary:
            response = self.client.get(
                reverse("knowledge_article"),
                {"title": "European Union"},
            )

        self.assertRedirects(response, page.get_absolute_url())
        fetch_summary.assert_not_called()

    def test_anonymous_get_does_not_create_missing_page(self):
        with patch("knowledge.views.fetch_wikipedia_summary") as fetch_summary:
            response = self.client.get(
                reverse("knowledge_article"),
                {"title": "European Union"},
            )

        fetch_summary.assert_not_called()
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)
        self.assertFalse(Page.objects.filter(wikipedia_title="European Union").exists())

    def test_authenticated_get_prompts_import_without_fetching(self):
        self.client.force_login(self.user)

        with patch("knowledge.views.fetch_wikipedia_summary") as fetch_summary:
            response = self.client.get(
                reverse("knowledge_article"),
                {"title": "European Union"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertContains(response, 'name="title"')
        self.assertContains(response, "European Union")
        fetch_summary.assert_not_called()
        self.assertFalse(Page.objects.filter(wikipedia_title="European Union").exists())

    def test_anonymous_post_does_not_import(self):
        with patch("knowledge.views.fetch_wikipedia_summary") as fetch_summary:
            response = self.client.post(
                reverse("knowledge_article"),
                {"title": "European Union"},
            )

        fetch_summary.assert_not_called()
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)
        self.assertFalse(Page.objects.filter(wikipedia_title="European Union").exists())

    def test_get_skips_wikipedia_for_outdated_existing_page(self):
        page = Page.objects.create(
            title="European Union",
            wikipedia_title="European Union",
            wikipedia_language="en",
            wikipedia_import_version=max(IMPORT_VERSION - 1, 0),
            published=True,
        )

        with patch("knowledge.views.fetch_wikipedia_summary") as fetch_summary:
            response = self.client.get(
                reverse("knowledge_article"),
                {"title": "European Union"},
            )

        self.assertRedirects(response, page.get_absolute_url())
        fetch_summary.assert_not_called()

    @patch("knowledge.views.fetch_wikipedia_summary")
    def test_authenticated_post_creates_published_page(self, fetch_summary):
        self.client.force_login(self.user)
        fetch_summary.return_value = wikipedia_payload()

        response = self.client.post(
            reverse("knowledge_article"),
            {"title": "European Union"},
        )

        page = Page.objects.get(wikipedia_title="European Union", wikipedia_language="en")
        self.assertRedirects(response, page.get_absolute_url())
        self.assertTrue(page.published)
        fetch_summary.assert_called_once_with("European Union", "en")

    @patch("knowledge.views.fetch_wikipedia_summary")
    def test_authenticated_post_reuses_current_page_without_fetch(self, fetch_summary):
        self.client.force_login(self.user)
        page = Page.objects.create(
            title="European Union",
            wikipedia_title="European Union",
            wikipedia_language="en",
            wikipedia_import_version=IMPORT_VERSION,
            published=True,
        )

        response = self.client.post(
            reverse("knowledge_article"),
            {"title": "European Union"},
        )

        self.assertRedirects(response, page.get_absolute_url())
        fetch_summary.assert_not_called()

    @patch("knowledge.views.fetch_wikipedia_summary")
    def test_import_is_rate_limited_per_user(self, fetch_summary):
        self.client.force_login(self.user)
        fetch_summary.side_effect = [
            wikipedia_payload("Alpha"),
            wikipedia_payload("Beta"),
        ]

        with patch("knowledge.views.IMPORT_RATE_LIMIT", 1):
            first = self.client.post(reverse("knowledge_article"), {"title": "Alpha"})
            second = self.client.post(reverse("knowledge_article"), {"title": "Beta"})

        self.assertTrue(Page.objects.filter(wikipedia_title="Alpha").exists())
        self.assertRedirects(
            first,
            Page.objects.get(wikipedia_title="Alpha").get_absolute_url(),
        )
        self.assertRedirects(second, reverse("knowledge"))
        self.assertFalse(Page.objects.filter(wikipedia_title="Beta").exists())
        fetch_summary.assert_called_once_with("Alpha", "en")
        self.assertEqual(IMPORT_RATE_LIMIT, 10)

    @patch("knowledge.views.fetch_wikipedia_summary")
    def test_knowledge_import_uses_interface_language(self, fetch_summary):
        self.client.force_login(self.user)
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "de"
        payload = wikipedia_payload(title="Europäische Union", language="de")
        payload["summary"] = "Politischer und wirtschaftlicher Staatenverbund."
        payload["extract"] = "Die Europäische Union ist ein Staatenverbund."
        payload["sections"] = []
        fetch_summary.return_value = payload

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
        self.client.force_login(self.user)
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
        self.assertNotContains(detail_response, 'name="robots" content="noindex, follow"')
        self.assertContains(detail_response, '"isBasedOn": "' + page.source_url + '"')
        self.assertContains(detail_response, 'rel="license noopener"')
        self.assertContains(self.client.get(reverse("page_sitemap")), page.get_absolute_url())
